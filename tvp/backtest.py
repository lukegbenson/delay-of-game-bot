"""Compare timeout and penalty on real plays, 2020-2025.

Dataset 1: last-second offensive timeouts. What if they had taken the penalty?
Dataset 2: offensive delay-of-game penalties with a timeout left. What if they had
called it?

All scoring is done by decide.compare_many(). The seasons start in 2020 because the
4th quarter clock rule changed then (docs/assumptions.md).

Usage:
    python -m tvp.backtest
    python -m tvp.backtest --seasons 2024 2025
"""

from __future__ import annotations

import argparse
from pathlib import Path

import polars as pl

from tvp.cli import DOWNS, clock_text, spot_text
from tvp.decide import STATE_FIELDS, TOSS_UP_PP, compare_many
from tvp.plays import LAST_SECOND_AFTER, load_moments

SEASONS = range(2020, 2026)
OUTPUT = Path(__file__).resolve().parent.parent / "output"

OUTPUT_COLUMNS = [
    "game_id", "play_id", "season", "week", "posteam", "defteam", "qtr", "clock",
    "score_differential", "down", "ydstogo", "yardline_100",
    "posteam_timeouts_before", "defteam_timeouts_before",
    "clock_running", "play_clock_left", "snap_clock_timeout", "snap_clock_penalty",
    "wp_timeout", "wp_penalty", "delta_pp", "recommendation",
    "likely_clock_management", "timing_estimated", "desc",
    # Not needed for the comparison, but they make a row readable.
    "game_date", "posteam_score", "defteam_score", "clock_note", "next_desc",
]  # fmt: skip

SCORE_BUCKETS = ["trailing 9+", "trailing 1-8", "tied", "leading 1-8", "leading 9+"]


# ---------------------------------------------------------------- data


def load_all(seasons: list[int]) -> pl.DataFrame:
    """Regulation decision moments for every season, ready to compare."""
    columns = [
        *STATE_FIELDS, "game_id", "play_id", "season", "week", "game_date", "roof",
        "posteam", "home_team", "away_team", "posteam_score", "defteam_score",
        "half_seconds_remaining", "kind", "elapsed", "elapsed_estimated", "desc", "next_desc",
    ]  # fmt: skip
    frames = [load_moments(s).filter(pl.col("qtr") <= 4).select(columns) for s in seasons]
    moments = pl.concat(frames, how="vertical_relaxed").filter(pl.col("down").is_not_null())
    score = pl.col("score_differential")
    return moments.with_columns(
        defteam=pl.when(pl.col("posteam") == pl.col("home_team"))
        .then(pl.col("away_team")).otherwise(pl.col("home_team")),
        # Inside the last 2:00 of a half, a timeout may have been called to stop the
        # clock (say, for a field goal) and not to avoid the penalty.
        likely_clock_management=pl.col("qtr").is_in([2, 4])
        & (pl.col("half_seconds_remaining") <= 120),
        timing_estimated=pl.col("elapsed_estimated"),
        score_bucket=pl.when(score <= -9).then(pl.lit("trailing 9+"))
        .when(score < 0).then(pl.lit("trailing 1-8"))
        .when(score == 0).then(pl.lit("tied"))
        .when(score <= 8).then(pl.lit("leading 1-8"))
        .otherwise(pl.lit("leading 9+")),
    )  # fmt: skip


def last_second_timeouts(moments: pl.DataFrame) -> pl.DataFrame:
    return moments.filter(
        (pl.col("kind") == "offense timeout")
        & (pl.col("elapsed") >= LAST_SECOND_AFTER)
        & pl.col("clock_running")
    )


def avoidable_delays(moments: pl.DataFrame) -> pl.DataFrame:
    return moments.filter(
        (pl.col("kind") == "delay of game") & (pl.col("posteam_timeouts_remaining") >= 1)
    )


def add_results(plays: pl.DataFrame) -> pl.DataFrame:
    """Score every play with decide.compare_many() and add the output columns."""
    results = compare_many(plays.select(*STATE_FIELDS, "season", "roof").to_dicts())

    def snap_clock(snap: dict | None) -> str | None:
        return clock_text(snap["quarter_seconds_remaining"]) if snap else None

    scored = pl.DataFrame(
        {
            "snap_clock_timeout": [snap_clock(r["timeout_snap"]) for r in results],
            "snap_clock_penalty": [snap_clock(r["penalty_snap"]) for r in results],
            "wp_timeout": [r["wp_timeout"] for r in results],
            "wp_penalty": [r["wp_penalty"] for r in results],
            "delta_pp": [r["delta_pp"] for r in results],
            "recommendation": [r["recommendation"] for r in results],
            "clock_note": [r["clock_note"] for r in results],
        },
        infer_schema_length=None,
    )
    return pl.concat([plays, scored], how="horizontal").with_columns(
        play_id=pl.col("play_id").cast(pl.Int64),
        clock=pl.col("quarter_seconds_remaining").map_elements(clock_text, return_dtype=pl.String),
        posteam_timeouts_before=pl.col("posteam_timeouts_remaining"),
        defteam_timeouts_before=pl.col("defteam_timeouts_remaining"),
    )


# ---------------------------------------------------------------- printing


def print_summary(title: str, df: pl.DataFrame) -> None:
    print(f"\n{title}\n{'-' * len(title)}")
    print(f"Rows: {df.height}")
    for name, n in df["recommendation"].value_counts(sort=True).iter_rows():
        print(f"  {name:<17} {n:>5}  {n / df.height:6.1%}")
    scored = df.filter(pl.col("delta_pp").is_not_null())
    delta = scored["delta_pp"]
    print(f"delta_pp (timeout minus penalty): mean {delta.mean():+.2f}, median {delta.median():+.2f}")

    quarters = [(f"Q{q}", scored.filter(pl.col("qtr") == q)) for q in (1, 2, 3, 4)]
    scores = [(b, scored.filter(pl.col("score_bucket") == b)) for b in SCORE_BUCKETS]
    print(f"  {'':<13} {'n':>5} {'mean':>7} {'median':>7}")
    for name, group in quarters + scores:
        if group.height:
            d = group["delta_pp"]
            print(f"  {name:<13} {group.height:>5} {d.mean():>+7.2f} {d.median():>+7.2f}")


def describe(row: dict) -> str:
    goal = row["ydstogo"] == row["yardline_100"]
    return (
        f"{row['game_date']}  {row['posteam']} (ball) vs {row['defteam']}, "
        f"Q{row['qtr']} {row['clock']}, "
        f"{row['posteam']} {row['posteam_score']:.0f}-{row['defteam_score']:.0f}, "
        f"{DOWNS[row['down']]} & {'goal' if goal else row['ydstogo']} at "
        f"{spot_text(row['yardline_100'])}, timeouts {row['posteam_timeouts_before']}-"
        f"{row['defteam_timeouts_before']}\n"
        f"      WP timeout {row['wp_timeout']:.1%}, penalty {row['wp_penalty']:.1%}, "
        f"difference {row['delta_pp']:+.1f} pts"
        f"{'  [last 2:00: maybe clock management]' if row['likely_clock_management'] else ''}\n"
        f"      {row['desc']}\n"
        f"      Next: {row['next_desc']}"
    )


def print_list(title: str, rows: pl.DataFrame) -> None:
    print(f"\n{title}\n{'=' * len(title)}")
    for i, row in enumerate(rows.iter_rows(named=True), 1):
        print(f"{i:>2}.  {describe(row)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--seasons", type=int, nargs="+", default=list(SEASONS))
    args = parser.parse_args()

    moments = load_all(args.seasons)
    timeouts = add_results(last_second_timeouts(moments))
    delays = add_results(avoidable_delays(moments))

    # A negative delta_pp means the timeout was the worse choice, a positive one that
    # the penalty was.
    worst_timeouts = timeouts.drop_nulls("delta_pp").sort("delta_pp").head(10)
    worst_delays = delays.drop_nulls("delta_pp").sort("delta_pp", descending=True).head(10)

    OUTPUT.mkdir(exist_ok=True)
    for name, df in [
        ("backtest_timeouts", timeouts),
        ("backtest_delay_penalties", delays),
        ("worst_timeouts", worst_timeouts),
        ("worst_delays", worst_delays),
    ]:
        df.select(OUTPUT_COLUMNS).write_csv(OUTPUT / f"{name}.csv")

    print(f"Seasons {min(args.seasons)}-{max(args.seasons)}, regulation, playoffs included.")
    print(f"TOSS-UP means within {TOSS_UP_PP} points.")
    print_summary("DATASET 1: last-second offensive timeouts", timeouts)
    print_summary(
        "DATASET 1 without likely clock management (last 2:00 of a half)",
        timeouts.filter(~pl.col("likely_clock_management")),
    )
    print_summary("DATASET 2: delay-of-game penalties with a timeout left", delays)
    print_list("10 WORST TIMEOUTS (the penalty would have been better)", worst_timeouts)
    print_list("10 WORST DELAYS OF GAME (a timeout would have been better)", worst_delays)
    print(f"\nSaved to {OUTPUT}")


if __name__ == "__main__":
    main()
