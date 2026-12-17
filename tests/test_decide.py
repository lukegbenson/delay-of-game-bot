import pytest

from tvp import decide
from tvp.decide import compare, compare_many

# Brian Burke's 2014 example: 3rd and 1 at midfield, 3rd quarter, up 3.
BURKE = {
    "qtr": 3,
    "quarter_seconds_remaining": 420,
    "play_clock_left": 1,
    "clock_running": True,
    "score_differential": 3,
    "down": 3,
    "ydstogo": 1,
    "yardline_100": 50,
    "posteam_timeouts_remaining": 3,
    "defteam_timeouts_remaining": 3,
    "home": 1,
    "receive_2h_ko": 0,
    "spread_line": 3.0,
}


def test_builds_both_states():
    result = compare(BURKE)
    timeout, penalty = result["timeout_snap"], result["penalty_snap"]
    assert (timeout["down"], timeout["ydstogo"], timeout["yardline_100"]) == (3, 1, 50)
    assert timeout["posteam_timeouts_remaining"] == 2
    assert timeout["game_seconds_remaining"] == 1320
    assert (penalty["down"], penalty["ydstogo"], penalty["yardline_100"]) == (3, 6, 55)
    assert penalty["posteam_timeouts_remaining"] == 3
    assert penalty["game_seconds_remaining"] == 1320 - 1 - 16
    assert result["yards_enforced"] == 5
    assert result["delta_pp"] == pytest.approx(100 * (result["wp_timeout"] - result["wp_penalty"]))


def test_sensible_directions():
    stopped = {**BURKE, "clock_running": False}
    cases = {
        "base": stopped,
        "own 4": {**stopped, "yardline_100": 96},
        "own 1": {**stopped, "yardline_100": 99},
        "bigger lead": {**stopped, "score_differential": 17},
        "underdog": {**stopped, "spread_line": -3.0},
        "away favorite": {**stopped, "home": 0, "spread_line": -3.0},
        "own 1, late, last timeout": {
            **stopped, "yardline_100": 99, "qtr": 4, "quarter_seconds_remaining": 100,
            "score_differential": -3, "posteam_timeouts_remaining": 1,
        },
    }  # fmt: skip
    r = dict(zip(cases, compare_many(list(cases.values()))))

    assert r["own 4"]["yards_enforced"] == 2
    assert r["own 1"]["yards_enforced"] == 0
    # With no yards lost and the same clock, the timeout can only hurt.
    assert r["own 1"]["delta_pp"] <= 0
    # Losing 5 yards hurts, and less so at the own 4, where it is only 2 yards.
    assert r["base"]["delta_pp"] > r["own 4"]["delta_pp"] > 0
    assert r["bigger lead"]["wp_timeout"] > r["base"]["wp_timeout"]
    assert r["underdog"]["wp_timeout"] < r["base"]["wp_timeout"]
    # Away and favored by 3 is still better than home and an underdog by 3.
    assert r["away favorite"]["wp_timeout"] > r["underdog"]["wp_timeout"]
    # At the own 1 the timeout is the only difference. It is worth more late and behind.
    assert r["own 1, late, last timeout"]["delta_pp"] < r["own 1"]["delta_pp"]


@pytest.mark.parametrize(
    "wp_timeout, wp_penalty, expected",
    [
        (0.60, 0.59, "CALL TIMEOUT"),
        (0.59, 0.60, "TAKE THE PENALTY"),
        (0.600, 0.597, "TOSS-UP"),
        (0.597, 0.600, "TOSS-UP"),
    ],
)
def test_recommendation(monkeypatch, wp_timeout, wp_penalty, expected):
    monkeypatch.setattr(decide, "_score", lambda snaps: [wp_timeout, wp_penalty])
    assert compare(BURKE)["recommendation"] == expected


def test_no_penalty_before_the_two_minute_warning(monkeypatch):
    monkeypatch.setattr(decide, "_score", lambda snaps: [0.6] * len(snaps))
    state = {**BURKE, "qtr": 4, "quarter_seconds_remaining": 122, "play_clock_left": 5}
    result = compare(state)
    assert result["penalty_status"] == "no_penalty"
    assert result["wp_penalty"] is None
    assert result["recommendation"] == "NO COMPARISON"


LATE = {**BURKE, "qtr": 4, "quarter_seconds_remaining": 60}


@pytest.mark.parametrize(
    "wp_without, wp_with, seconds, wp",
    [(0.5, 0.4, 60 - 1 - 10, 0.4), (0.4, 0.5, 60 - 1, 0.4)],
)
def test_defense_picks_the_runoff_only_if_it_helps(monkeypatch, wp_without, wp_with, seconds, wp):
    monkeypatch.setattr(decide, "_score", lambda snaps: [0.6, wp_without, wp_with])
    result = compare(LATE)
    assert result["wp_penalty"] == wp
    assert result["penalty_snap"]["quarter_seconds_remaining"] == seconds


def test_auto_matches_the_worse_forced_setting():
    states = [{**LATE, "score_differential": d, "yardline_100": 20} for d in (-4, -2, 0, 3)]
    forced = {k: compare_many([{**s, "ten_second_runoff": k} for s in states]) for k in ("on", "off")}
    for auto, on, off in zip(compare_many(states), forced["on"], forced["off"]):
        assert auto["wp_penalty"] == pytest.approx(min(on["wp_penalty"], off["wp_penalty"]))


@pytest.mark.parametrize("score, wp, status", [(-3, 0.0, "half_over"), (0, 0.3, "ok"), (3, 0.3, "ok")])
def test_runoff_that_would_end_the_game(monkeypatch, score, wp, status):
    """Ahead or tied, ending the game is no better for the defense than 0.3."""
    monkeypatch.setattr(decide, "_score", lambda snaps: [0.3] * len(snaps))
    result = compare({**LATE, "quarter_seconds_remaining": 8, "score_differential": score})
    assert (result["wp_penalty"], result["penalty_status"]) == (wp, status)


@pytest.mark.parametrize("receives, home, score, wp", [(1, 1, -3, 0.2), (0, 0, 3, 1 - 0.2)])
def test_runoff_that_ends_the_first_half(monkeypatch, receives, home, score, wp):
    """Scored as the start of the second half, for whichever team receives."""
    seen = []

    def score_snaps(snaps):
        seen.extend(snaps)
        return [0.6, 0.2]

    monkeypatch.setattr(decide, "_score", score_snaps)
    state = {**BURKE, "qtr": 2, "quarter_seconds_remaining": 8, "score_differential": -3,
             "receive_2h_ko": receives, "ten_second_runoff": "on"}  # fmt: skip
    result = compare(state)
    assert result["penalty_status"] == "half_over"
    assert result["wp_penalty"] == pytest.approx(wp)
    assert (seen[1]["qtr"], seen[1]["home"], seen[1]["score_differential"]) == (3, home, score)


def test_bad_runoff_setting():
    with pytest.raises(ValueError, match="auto, on or off"):
        compare({**BURKE, "ten_second_runoff": "maybe"})


@pytest.mark.parametrize(
    "change, message",
    [
        ({"qtr": 5}, "overtime"),
        ({"posteam_timeouts_remaining": 0}, "no timeouts"),
        ({"ydstogo": 60}, "ydstogo"),
        ({"spread_line": None}, "missing inputs"),
        ({"receive_2h_ko": 1}, "second half"),
    ],
)
def test_bad_input(change, message):
    with pytest.raises(ValueError, match=message):
        compare({**BURKE, **change})
