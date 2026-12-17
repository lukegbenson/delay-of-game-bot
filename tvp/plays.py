"""Turn nflverse play-by-play rows into the game states decide.py compares.

The rules come from docs/assumptions.md, and the column behavior from docs/data_notes.md.
"""

from __future__ import annotations

import nflreadpy as nfl
import polars as pl

from tvp.decide import STATE_FIELDS
from tvp.wp import add_receive_2h_ko

# On real penalties the flag comes about this many game seconds after our estimate of
# when the previous play ended.
FLAG_AFTER = 42
# More game seconds than this since the previous play ended: the clock was running.
RUNNING_AFTER = 5
# A timeout at least this long after the previous play counts as a last-second one.
LAST_SECOND_AFTER = 35

# Typical length of a play in seconds (2023-2025 medians), for rows without an end time:
# all of 2020 and 2021, and some later ones. Tries are untimed.
TYPICAL_PLAY_SECS = {
    "run": 4, "pass": 5, "no_play": 5, "kickoff": 5, "punt": 9, "field_goal": 4,
    "extra_point": 0, "qb_kneel": 1, "qb_spike": 1,
}  # fmt: skip

is_timeout_row = pl.col("play_type_nfl") == "TIMEOUT"


def _seconds(col: str) -> pl.Expr:
    """Parse a UTC timestamp such as 2024-09-08T17:03:06.833Z, to the second."""
    return pl.col(col).str.slice(0, 19).str.to_datetime("%Y-%m-%dT%H:%M:%S", strict=False)


def load_moments(season: int) -> pl.DataFrame:
    """Every play, penalty and timeout as a decision moment, with the STATE_FIELDS.

    Also adds `kind` ("offense timeout", "defense timeout", "delay of game", "play")
    and `elapsed`, the game seconds since the previous play ended. elapsed_estimated is
    true if that play has no end time and its length was filled in with a typical one.
    next_desc describes the next snap.
    """
    # Keep file order: play_id is not chronological around timeouts. Rows without a
    # play_type are markers such as END QUARTER.
    df = nfl.load_pbp([season]).filter(pl.col("play_type").is_not_null())

    # Timeout rows have no offense or down. Take them from the next snap.
    situation = [
        "posteam", "down", "ydstogo", "yardline_100", "score_differential",
        "posteam_score", "defteam_score",
    ]  # fmt: skip
    df = df.with_columns(
        pl.when(is_timeout_row).then(None).otherwise(pl.col(c)).alias(c) for c in situation
    ).with_columns(
        snap_row=pl.when(~is_timeout_row).then(pl.int_range(pl.len()))
        .fill_null(strategy="backward").over("game_id"),
        next_desc=pl.when(~is_timeout_row).then(pl.col("desc")).shift(-1)
        .fill_null(strategy="backward").over("game_id"),
    )  # fmt: skip
    snaps = df.filter(~is_timeout_row).select(
        "game_id", "snap_row", snap_qtr="qtr", **{f"snap_{c}": c for c in situation}
    )
    df = df.join(snaps, on=["game_id", "snap_row"], how="left", maintain_order="left")
    same_quarter = pl.col("snap_qtr") == pl.col("qtr")
    df = df.with_columns(
        pl.when(is_timeout_row & same_quarter).then(pl.col(f"snap_{c}"))
        .when(~is_timeout_row).then(pl.col(c)).alias(c)
        for c in situation
    )  # fmt: skip

    home = pl.col("posteam") == pl.col("home_team")
    offense_called = pl.col("timeout_team") == pl.col("posteam")
    home_to, away_to = pl.col("home_timeouts_remaining"), pl.col("away_timeouts_remaining")
    df = add_receive_2h_ko(df).with_columns(
        home=home.cast(pl.Int64),
        kind=pl.when(is_timeout_row & offense_called).then(pl.lit("offense timeout"))
        .when(is_timeout_row).then(pl.lit("defense timeout"))
        .when((pl.col("penalty_type") == "Delay of Game") & (pl.col("play_type") == "no_play")
              & (pl.col("penalty_team") == pl.col("posteam"))).then(pl.lit("delay of game"))
        .otherwise(pl.lit("play")),
        posteam_timeouts_remaining=pl.when(home).then(home_to).otherwise(away_to),
        defteam_timeouts_remaining=pl.when(home).then(away_to).otherwise(home_to),
    )  # fmt: skip
    # Counts are after the timeout. Give the offense back the one it just used.
    df = df.with_columns(
        posteam_timeouts_remaining=pl.when(pl.col("kind") == "offense timeout")
        .then((pl.col("posteam_timeouts_remaining") + 1).clip(upper_bound=3))
        .otherwise(pl.col("posteam_timeouts_remaining"))
    )

    return _add_clock(df).with_columns(
        pl.col(c).cast(pl.Int64) for c in STATE_FIELDS if c not in ("clock_running", "spread_line")
    )


def _add_clock(df: pl.DataFrame) -> pl.DataFrame:
    """Add elapsed, clock_running and play_clock_left."""
    timed = (_seconds("end_clock_time") - _seconds("time_of_day")).dt.total_seconds()
    typical = pl.col("play_type").replace_strict(
        TYPICAL_PLAY_SECS, default=5, return_dtype=pl.Int64
    )
    play_secs = pl.coalesce(timed, typical)

    def prev(expr: pl.Expr) -> pl.Expr:
        return expr.shift(1).over("game_id")

    play_end = prev(pl.col("game_seconds_remaining") - play_secs)
    df = df.with_columns(
        elapsed=play_end - pl.col("game_seconds_remaining"),
        elapsed_estimated=prev(timed.is_null()),
        prev_qtr=prev(pl.col("qtr")),
        prev_half_secs=prev(pl.col("half_seconds_remaining")),
        prev_is_timeout=prev(is_timeout_row),
    )
    # The two-minute warning has no row of its own.
    after_warning = (
        pl.col("qtr").is_in([2.0, 4.0])
        & (pl.col("half_seconds_remaining") == 120)
        & (pl.col("prev_half_secs") > 120)
    )
    new_quarter = pl.col("prev_qtr") != pl.col("qtr")
    df = df.with_columns(
        clock_running=pl.when(after_warning | new_quarter | pl.col("prev_is_timeout"))
        .then(False)
        .otherwise(pl.col("elapsed") > RUNNING_AFTER)
    )
    return df.with_columns(
        # It doesn't matter when the clock is stopped, so 0 will do there.
        play_clock_left=pl.when((pl.col("kind") == "delay of game") | ~pl.col("clock_running"))
        .then(0)
        .otherwise((FLAG_AFTER - pl.col("elapsed")).clip(lower_bound=0))
    )


def find_moment(game_id: str, play_id: int) -> dict:
    """One row of load_moments(), looked up by its ids."""
    season = game_id.split("_")[0]
    if not season.isdigit():
        raise ValueError(f"game_id should look like 2025_01_KC_LAC, got {game_id!r}")
    game = load_moments(int(season)).filter(pl.col("game_id") == game_id)
    if game.height == 0:
        raise ValueError(f"game {game_id} was not found")
    rows = game.filter(pl.col("play_id") == play_id)
    if rows.height != 1:
        raise ValueError(f"play {play_id} was not found in {game_id}")
    moment = rows.row(0, named=True)
    if moment["kind"] == "defense timeout":
        raise ValueError("the defense called this timeout, so the offense had no decision")
    if moment["down"] is None:
        raise ValueError("there is no down here (a kickoff, a try, or the end of a quarter)")
    return moment
