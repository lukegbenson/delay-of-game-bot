"""Compare calling a timeout with taking a delay-of-game penalty."""

from __future__ import annotations

from collections.abc import Iterator

import polars as pl

from tvp.clock import next_snap_clocks
from tvp.penalty import apply_delay_of_game
from tvp.wp import vegas_wp

# Differences within this many percentage points are a toss-up.
TOSS_UP_PP = 0.5

STATE_FIELDS = [
    "qtr",
    "quarter_seconds_remaining",
    "play_clock_left",
    "clock_running",
    "score_differential",
    "down",
    "ydstogo",
    "yardline_100",
    "posteam_timeouts_remaining",
    "defteam_timeouts_remaining",
    "home",  # 1 if the offense is the home team
    "receive_2h_ko",
    "spread_line",  # points the HOME team is favored by
]

# Also used if present:
#   season, roof         by the model
#   ten_second_runoff    "auto" (default): the defense takes the runoff if that lowers the
#                        offense's win probability. "on" or "off" to force it.

# If the runoff ends the first half, the second half starts with the receiving team here.
HALFTIME_START = {
    "qtr": 3, "quarter_seconds_remaining": 900, "half_seconds_remaining": 1800,
    "game_seconds_remaining": 1800, "down": 1, "ydstogo": 10, "yardline_100": 70,
    "posteam_timeouts_remaining": 3, "defteam_timeouts_remaining": 3, "receive_2h_ko": 0,
}  # fmt: skip


def compare(state: dict) -> dict:
    """Compare both choices for one game state (STATE_FIELDS, offense's view)."""
    return compare_many([state])[0]


def compare_many(states: list[dict]) -> list[dict]:
    """Like compare(), for many states with a single call to R.

    Each result has wp_timeout, wp_penalty, delta_pp, recommendation, yards_enforced,
    clock_note, penalty_status, and the state at the next snap for each choice
    (timeout_snap, penalty_snap). penalty_snap is None if the half ends first. If there
    would be no penalty at all, wp_penalty and delta_pp are None too and the
    recommendation is "NO COMPARISON".
    """
    timeouts = [_timeout_snap(state) for state in states]
    penalties = [_penalty_options(state) for state in states]

    # Score everything in one call: each timeout, and each version of the penalty.
    to_score = timeouts + [p["scored_as"] for options in penalties for p in options if p["scored_as"]]
    wps = iter(_score(to_score))
    wp_timeouts = [next(wps) for _ in timeouts]
    for options in penalties:
        for option in options:
            option["wp"] = _option_wp(option, wps)

    return [
        _result(timeout, wp, options)
        for timeout, wp, options in zip(timeouts, wp_timeouts, penalties)
    ]


def _validate(state: dict) -> None:
    missing = [f for f in STATE_FIELDS if state.get(f) is None]
    if missing:
        raise ValueError(f"missing inputs: {missing}")
    if state["qtr"] > 4:
        raise ValueError("overtime is not supported (qtr must be 1-4)")
    if state["posteam_timeouts_remaining"] < 1:
        raise ValueError("the offense has no timeouts left, so there is nothing to compare")
    if state["down"] not in (1, 2, 3, 4):
        raise ValueError(f"down must be 1-4, got {state['down']}")
    if not 1 <= state["yardline_100"] <= 99:
        raise ValueError(f"yardline_100 must be 1-99, got {state['yardline_100']}")
    if not 1 <= state["ydstogo"] <= state["yardline_100"]:
        raise ValueError("ydstogo must be at least 1 and no more than yardline_100")
    if state["qtr"] > 2 and state["receive_2h_ko"]:
        raise ValueError("receive_2h_ko must be 0 in the second half")


def _clocks(state: dict, ten_second_runoff: bool) -> dict:
    return next_snap_clocks(
        state["qtr"],
        state["quarter_seconds_remaining"],
        state["play_clock_left"],
        state["clock_running"],
        ten_second_runoff,
    )


def _timeout_snap(state: dict) -> dict:
    _validate(state)
    return {
        **state,
        **_clocks(state, False)["timeout"],
        "posteam_timeouts_remaining": state["posteam_timeouts_remaining"] - 1,
    }


def _penalty_options(state: dict) -> list[dict]:
    """The penalty without and with the 10-second runoff, or just one if they're equal."""
    setting = state.get("ten_second_runoff", "auto")
    if setting not in ("auto", "on", "off"):
        raise ValueError(f"ten_second_runoff must be auto, on or off, got {setting!r}")
    if setting != "auto":
        return [_penalty_option(state, setting == "on")]
    without, with_runoff = _penalty_option(state, False), _penalty_option(state, True)
    return [without] if without["note"] == with_runoff["note"] else [without, with_runoff]


def _penalty_option(state: dict, ten_second_runoff: bool) -> dict:
    """One version of the penalty.

    snap is the state at the next snap, if there is one. scored_as is the state the
    model scores: the next snap, or the start of the second half if the first one ends.
    """
    clocks = _clocks(state, ten_second_runoff)
    status = clocks["penalty_status"]
    option = {
        "status": status, "note": clocks["note"], "snap": None, "yards": 0,
        "scored_as": None, "defense_has_ball": False,
        "score_differential": state["score_differential"],
    }  # fmt: skip
    if status == "ok":
        penalized, option["yards"] = apply_delay_of_game(state)
        option["snap"] = option["scored_as"] = {**penalized, **clocks["penalty"]}
    elif status == "half_over" and state["qtr"] == 2:
        second_half = {**state, **HALFTIME_START}
        if not state["receive_2h_ko"]:
            second_half["home"] = 1 - state["home"]
            second_half["score_differential"] = -state["score_differential"]
            option["defense_has_ball"] = True
        option["scored_as"] = second_half
    return option


def _option_wp(option: dict, wps: Iterator[float]) -> float | None:
    """The offense's win probability, taking the next value from wps if it was scored."""
    if option["scored_as"]:
        wp = next(wps)
        return 1 - wp if option["defense_has_ball"] else wp
    if option["status"] == "half_over":  # the game is over
        return _final_wp(option["score_differential"])
    return None  # there would be no penalty


def _result(timeout_snap: dict, wp_timeout: float, options: list[dict]) -> dict:
    """Let the defense pick its better version of the penalty, then compare."""
    chosen = min(options, key=lambda o: o["wp"]) if len(options) > 1 else options[0]
    note = chosen["note"]
    if len(options) > 1:
        took_it = chosen is options[1]
        note += " The defense takes it." if took_it else " The defense would decline it."
    delta = None if chosen["wp"] is None else (wp_timeout - chosen["wp"]) * 100
    return {
        "timeout_snap": timeout_snap,
        "penalty_snap": chosen["snap"],
        "wp_timeout": wp_timeout,
        "wp_penalty": chosen["wp"],
        "delta_pp": delta,
        "recommendation": _recommendation(delta),
        "penalty_status": chosen["status"],
        "yards_enforced": chosen["yards"],
        "clock_note": note,
    }


def _score(snaps: list[dict]) -> list[float]:
    """The offense's win probability at each snap."""
    if not snaps:
        return []
    df = pl.DataFrame(snaps, infer_schema_length=None)
    # The model only needs to know whether the offense is the home team.
    df = df.with_columns(
        posteam=pl.lit("OFF"),
        home_team=pl.when(pl.col("home") == 1).then(pl.lit("OFF")).otherwise(pl.lit("DEF")),
    )
    return vegas_wp(df).tolist()


def _final_wp(score_differential: float) -> float:
    """The game is over: won, lost, or a coin flip in overtime."""
    return 0.5 if score_differential == 0 else float(score_differential > 0)


def _recommendation(delta_pp: float | None) -> str:
    if delta_pp is None:
        return "NO COMPARISON"
    if delta_pp > TOSS_UP_PP:
        return "CALL TIMEOUT"
    if delta_pp < -TOSS_UP_PP:
        return "TAKE THE PENALTY"
    return "TOSS-UP"
