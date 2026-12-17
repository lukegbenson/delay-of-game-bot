"""Game clock at the next snap if the offense calls a timeout or takes the penalty.

The rules and the evidence for them are in docs/assumptions.md.
"""

from __future__ import annotations

QUARTER = 900
TWO_MINUTES = 120

# Seconds between the flag and the next snap when the clock restarts on the referee's
# signal: the median on real penalties.
RUNOFF = 16

# Comes off after the penalty inside the last 2:00 of a half, if the defense wants it.
TEN_SECOND_RUNOFF = 10


def next_snap_clocks(
    qtr: int,
    quarter_seconds_remaining: int,
    play_clock_left: int,
    clock_running: bool,
    ten_second_runoff: bool = False,
) -> dict:
    """Return the clock at the next snap for both scenarios.

    Inputs describe the moment the timeout is called (or would be). play_clock_left is
    0 for an actual delay-of-game flag.

    ten_second_runoff: does the defense take the 10-second runoff? It only matters
    inside the last 2:00 of a half with the clock running. decide.py works out what the
    defense would prefer.

    Result:
        timeout, penalty: dicts with quarter_, half_ and game_seconds_remaining.
            penalty is None unless penalty_status is "ok".
        penalty_status:
            "ok"          there is a penalty and a next snap
            "no_penalty"  the two-minute warning or the end of the quarter comes
                          before the play clock runs out
            "half_over"   the 10-second runoff ends the half, so there is no next snap
        note: which rule applied.
    """
    if qtr not in (1, 2, 3, 4):
        raise ValueError(f"qtr must be 1-4, got {qtr}. Overtime is not supported.")
    if not 0 < quarter_seconds_remaining <= QUARTER:
        raise ValueError(f"quarter_seconds_remaining must be 1-900, got {quarter_seconds_remaining}")
    if play_clock_left < 0:
        raise ValueError(f"play_clock_left can't be negative, got {play_clock_left}")

    now = quarter_seconds_remaining
    snap, status, note = _penalty_snap(
        qtr, now, play_clock_left, clock_running, ten_second_runoff
    )
    return {
        "timeout": _clocks(qtr, now),
        "penalty": _clocks(qtr, snap) if status == "ok" else None,
        "penalty_status": status,
        "note": note,
    }


def _penalty_snap(
    qtr: int,
    now: int,
    play_clock_left: int,
    clock_running: bool,
    ten_second_runoff: bool,
) -> tuple[int | None, str, str]:
    """Quarter seconds at the next snap after the penalty, a status and a note."""
    if not clock_running:
        return now, "ok", "Clock was stopped: it starts on the next snap either way."

    flag = now - play_clock_left
    has_warning = qtr in (2, 4)  # quarters with a two-minute warning
    warning_ahead = has_warning and now > TWO_MINUTES

    if warning_ahead and flag < TWO_MINUTES:
        return None, "no_penalty", "The two-minute warning comes before the play clock runs out."
    if flag <= 0:
        return None, "no_penalty", "The quarter ends before the play clock runs out."

    if has_warning and not warning_ahead:
        if not ten_second_runoff:
            return flag, "ok", "Last 2:00 of the half, no 10-second runoff: starts on the snap."
        if flag <= TEN_SECOND_RUNOFF:
            return None, "half_over", "The 10-second runoff ends the half."
        return flag - TEN_SECOND_RUNOFF, "ok", "Last 2:00 of the half: 10-second runoff."

    if qtr == 4:
        return flag, "ok", "4th quarter: the clock starts on the snap after the penalty."

    snap = flag - RUNOFF
    if warning_ahead and snap < TWO_MINUTES:
        return TWO_MINUTES, "ok", "Clock restarts after the penalty, then the two-minute warning stops it."
    if snap <= 0:
        return 0, "ok", "Clock restarts after the penalty and the quarter ends before the snap."
    return snap, "ok", f"Clock restarts on the referee's signal: {RUNOFF} seconds before the snap."


def _clocks(qtr: int, quarter_seconds: int) -> dict:
    return {
        "quarter_seconds_remaining": quarter_seconds,
        "half_seconds_remaining": quarter_seconds + (QUARTER if qtr in (1, 3) else 0),
        "game_seconds_remaining": quarter_seconds + (4 - qtr) * QUARTER,
    }
