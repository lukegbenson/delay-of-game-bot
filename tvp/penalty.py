"""Enforce an offensive delay of game on a game state."""

from __future__ import annotations


def apply_delay_of_game(state: dict) -> tuple[dict, int]:
    """Return (new state, yards enforced). The input state is not changed.

    5 yards, or half the distance to the offense's own goal if that is shorter. The
    down is replayed. With goal to go, ydstogo equals yardline_100 and both move
    together, so it needs no special case.
    """
    # Whole yards, rounded down, as nflverse usually records a fractional half
    # distance: own 9 -> 4 yards, own 1 -> 0.
    yards_to_own_goal = 100 - state["yardline_100"]
    yards = int(min(5, yards_to_own_goal // 2))
    new_state = {
        **state,
        "yardline_100": state["yardline_100"] + yards,
        "ydstogo": state["ydstogo"] + yards,
    }
    return new_state, yards
