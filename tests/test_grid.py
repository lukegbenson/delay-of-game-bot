from tvp.decide import compare_many
from tvp.grid import EXAMPLE, grid_states, score, summarize, vary


def some_states(**wanted):
    return [s for s in grid_states() if all(s[k] in v for k, v in wanted.items())]


# Close 4th quarter, last timeout, clock stopped, 4:30 left.
CLOSE = {
    "qtr": [4], "quarter_seconds_remaining": [270], "clock_running": [False],
    "posteam_timeouts_remaining": [1], "score_differential": [-3, 0, 3],
}  # fmt: skip


def test_grid_size_and_marker_on_the_field():
    n = 0
    for s in grid_states():
        n += 1
        assert s["ydstogo"] <= s["yardline_100"]
    assert n == 1_662_804


def test_summary_finds_where_the_penalty_wins():
    summary = summarize(score(some_states(**CLOSE)))
    rows = {(r["ball_at"][0], r["to_go"]): r for r in summary.iter_rows(named=True)}
    assert len(rows) == 8
    assert rows["1", "1-15"]["penalty_wins"] > 0.9  # backed up at the goal line
    assert rows["2", "20+"]["penalty_wins"] > 0.8  # long yardage, own side
    assert rows["4", "1-15"]["timeout_wins"] > 0.8  # scoring range
    assert rows["4", "1-15"]["penalty_edge"] < 0


def test_example_flips_with_a_second_timeout():
    one, two = compare_many([EXAMPLE, {**EXAMPLE, "posteam_timeouts_remaining": 2}])
    assert one["recommendation"] == "TAKE THE PENALTY"
    assert two["recommendation"] == "CALL TIMEOUT"


def test_vary_is_repeatable_and_valid():
    assert vary(EXAMPLE, 50) == vary(EXAMPLE, 50)
    assert all(r["delta_pp"] is not None for r in compare_many(vary(EXAMPLE, 50)))
