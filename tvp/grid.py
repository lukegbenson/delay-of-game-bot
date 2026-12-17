"""Search a large grid of made-up situations for the ones where the penalty wins.

The teams are even (spread 0, offense at home). The play clock is at 0, so the timeout
comes at the last possible moment and the penalty can't win just because a team called
its timeout too early. All scoring is done by decide.compare_many().

Usage:
    python -m tvp.grid
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from itertools import islice, product
from pathlib import Path

import polars as pl

from tvp.decide import TOSS_UP_PP, compare_many

OUTPUT = Path(__file__).resolve().parent.parent / "output"
BATCH_SIZE = 60_000
WORKERS = 5

# (quarter, seconds left in it)
CLOCKS = [
    (2, 400), (2, 110), (2, 60), (2, 30), (3, 800), (3, 400), (3, 60),
    (4, 880), (4, 780), (4, 660), (4, 540), (4, 420), (4, 330), (4, 270), (4, 210),
    (4, 150), (4, 115), (4, 90), (4, 70), (4, 50), (4, 35), (4, 20),
]  # fmt: skip
SCORES = [-14, -10, -8, -7, -6, -4, -3, -2, -1, 0, 1, 2, 3, 4, 6, 7, 8, 10, 14]
DOWNS_AND_DISTANCES = [
    (1, 10), (2, 5), (2, 10), (2, 20), (3, 1), (3, 5), (3, 10), (3, 20),
    (4, 1), (4, 3), (4, 5), (4, 10), (4, 15), (4, 20), (4, 25),
]  # fmt: skip
YARDLINES = [98, 95, 90, 80, 70, 60, 50, 45, 40, 35, 30, 25, 20, 15, 10, 5]
OFFENSE_TIMEOUTS = [1, 2, 3]
DEFENSE_TIMEOUTS = [0, 1, 3]

# The same in every grid situation.
FIXED = {"play_clock_left": 0, "home": 1, "receive_2h_ko": 0, "spread_line": 0.0}

RESULT_COLUMNS = ["wp_timeout", "wp_penalty", "delta_pp", "yards_enforced"]

# 4th and 20 at the own 30, tied, 4:30 left, last timeout.
EXAMPLE = {
    **FIXED, "qtr": 4, "quarter_seconds_remaining": 270, "clock_running": False,
    "score_differential": 0, "down": 4, "ydstogo": 20, "yardline_100": 70,
    "posteam_timeouts_remaining": 1, "defteam_timeouts_remaining": 2,
}  # fmt: skip


def grid_states() -> Iterator[dict]:
    """Every combination where the first down marker is on the field."""
    for (qtr, seconds), running, score, (down, togo), yardline, pos_to, def_to in product(
        CLOCKS, (True, False), SCORES, DOWNS_AND_DISTANCES, YARDLINES,
        OFFENSE_TIMEOUTS, DEFENSE_TIMEOUTS,
    ):  # fmt: skip
        if togo <= yardline:
            yield {
                **FIXED, "qtr": qtr, "quarter_seconds_remaining": seconds,
                "clock_running": running, "score_differential": score, "down": down,
                "ydstogo": togo, "yardline_100": yardline,
                "posteam_timeouts_remaining": pos_to, "defteam_timeouts_remaining": def_to,
            }  # fmt: skip


def score(states: list[dict]) -> pl.DataFrame:
    results = pl.DataFrame(compare_many(states), infer_schema_length=None)
    inputs = pl.DataFrame(states).drop("play_clock_left", "home", "receive_2h_ko", "spread_line")
    return pl.concat([inputs, results.select(RESULT_COLUMNS)], how="horizontal")


def run_grid() -> pl.DataFrame:
    states = grid_states()
    batches = iter(lambda: list(islice(states, BATCH_SIZE)), [])
    with ProcessPoolExecutor(WORKERS) as pool:
        return pl.concat(pool.map(score, batches))


def summarize(grid: pl.DataFrame) -> pl.DataFrame:
    """Close 4th quarter, last timeout: the results by field position and distance.

    Uses the rows with the clock stopped, so that the 10-second runoff plays no part.
    penalty_edge is in WP points. The shares count differences beyond the toss-up range.
    """
    yardline, togo, delta = pl.col("yardline_100"), pl.col("ydstogo"), pl.col("delta_pp")
    return (
        grid.filter(
            (pl.col("qtr") == 4)
            & pl.col("score_differential").is_between(-4, 4)
            & (pl.col("posteam_timeouts_remaining") == 1)
            & ~pl.col("clock_running")
        )
        .with_columns(
            ball_at=pl.when(yardline >= 95).then(pl.lit("1. own 2-5"))
            .when(yardline >= 60).then(pl.lit("2. own 10-40"))
            .when(yardline >= 45).then(pl.lit("3. midfield to opp 45"))
            .otherwise(pl.lit("4. opp 40 or closer")),
            to_go=pl.when(togo >= 20).then(pl.lit("20+")).otherwise(pl.lit("1-15")),
        )
        .group_by("ball_at", "to_go")
        .agg(
            situations=pl.len(),
            penalty_edge=-delta.mean(),
            penalty_wins=(delta < -TOSS_UP_PP).mean(),
            timeout_wins=(delta > TOSS_UP_PP).mean(),
        )
        .sort("ball_at", "to_go")
    )  # fmt: skip


def vary(state: dict, n: int = 400) -> list[dict]:
    """Random situations close to state, to check that a result isn't a fluke."""
    rng = random.Random(1)
    return [
        {
            **state,
            "quarter_seconds_remaining": state["quarter_seconds_remaining"] + rng.randint(-60, 60),
            "yardline_100": state["yardline_100"] + rng.randint(-4, 4),
            "ydstogo": state["ydstogo"] + rng.randint(-2, 2),
            "spread_line": rng.choice([-7, -4.5, -3, -1, 0, 1.5, 3, 6, 7.5]),
            "home": rng.randint(0, 1),
            "defteam_timeouts_remaining": rng.randint(0, 3),
        }
        for _ in range(n)
    ]


def print_example() -> None:
    print("\nExample: 4th & 20 at own 30, tied, 4:30 left")
    states = [{**EXAMPLE, "posteam_timeouts_remaining": n} for n in OFFENSE_TIMEOUTS]
    for state, r in zip(states, compare_many(states)):
        print(
            f"  {state['posteam_timeouts_remaining']} timeout(s) left: timeout "
            f"{r['wp_timeout']:.1%}, penalty {r['wp_penalty']:.1%} -> {r['recommendation']}"
        )
    deltas = pl.Series([r["delta_pp"] for r in compare_many(vary(EXAMPLE))])
    print(
        f"  With 1 left, the penalty wins in {(deltas < -TOSS_UP_PP).mean():.0%} of "
        f"{len(deltas)} similar situations."
    )


def main() -> None:
    grid = run_grid()
    wins = grid.filter(pl.col("delta_pp") < -TOSS_UP_PP).sort("delta_pp")
    last_timeout_q4 = (pl.col("qtr") == 4) & (pl.col("posteam_timeouts_remaining") == 1)
    summary = summarize(grid)

    # The whole grid would be a very large CSV, so save only the rows the penalty wins.
    OUTPUT.mkdir(exist_ok=True)
    wins.write_csv(OUTPUT / "grid_penalty_wins.csv", float_precision=4)
    summary.write_csv(OUTPUT / "grid_summary.csv", float_precision=4)

    print(f"Situations: {grid.height:,}")
    print(f"Penalty wins by more than {TOSS_UP_PP} points: {wins.height / grid.height:.1%}")
    print(f"  of those, 4th quarter with 1 timeout left: "
          f"{wins.filter(last_timeout_q4).height / wins.height:.0%}")  # fmt: skip
    print(f"Biggest penalty edge: {-wins['delta_pp'][0]:.1f} points")
    print("\n4th quarter, score within 4, last timeout (penalty_edge in WP points):")
    with pl.Config(tbl_hide_dataframe_shape=True, tbl_hide_column_data_types=True, float_precision=2):
        print(summary)
    print_example()
    print(f"\nSaved to {OUTPUT}")


if __name__ == "__main__":
    main()
