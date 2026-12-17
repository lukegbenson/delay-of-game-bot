import pytest

from tvp.clock import RUNOFF, next_snap_clocks


def snaps(result):
    """Quarter seconds at the next snap: (timeout, penalty)."""
    penalty = result["penalty"]
    return (
        result["timeout"]["quarter_seconds_remaining"],
        penalty and penalty["quarter_seconds_remaining"],
    )


@pytest.mark.parametrize("qtr, now", [(1, 600), (2, 90), (3, 5), (4, 400), (4, 30)])
def test_clock_stopped_is_the_same_for_both(qtr, now):
    result = next_snap_clocks(qtr, now, play_clock_left=3, clock_running=False)
    assert snaps(result) == (now, now)
    assert result["timeout"] == result["penalty"]


def test_running_in_q1_loses_play_clock_and_runoff():
    result = next_snap_clocks(1, 600, play_clock_left=3, clock_running=True)
    assert snaps(result) == (600, 600 - 3 - RUNOFF)


def test_actual_flag_has_no_play_clock_left():
    result = next_snap_clocks(3, 600, play_clock_left=0, clock_running=True)
    assert snaps(result) == (600, 600 - RUNOFF)


@pytest.mark.parametrize("now", [210, 840])  # 3:30, and before 5:00
def test_running_in_q4_starts_on_the_snap(now):
    result = next_snap_clocks(4, now, play_clock_left=3, clock_running=True)
    assert snaps(result) == (now, now - 3)


def test_half_and_game_seconds():
    clocks = [next_snap_clocks(q, 600, 0, False)["timeout"] for q in (1, 2, 3, 4)]
    assert [c["half_seconds_remaining"] for c in clocks] == [1500, 600, 1500, 600]
    assert [c["game_seconds_remaining"] for c in clocks] == [3300, 2400, 1500, 600]


def test_q2_two_minute_warning_after_the_flag_stops_the_clock():
    result = next_snap_clocks(2, 130, play_clock_left=3, clock_running=True)
    assert snaps(result) == (130, 120)
    assert "two-minute warning" in result["note"]


@pytest.mark.parametrize("qtr", [2, 4])
def test_two_minute_warning_before_the_flag_means_no_penalty(qtr):
    result = next_snap_clocks(qtr, 122, play_clock_left=5, clock_running=True)
    assert snaps(result) == (122, None)
    assert result["penalty_status"] == "no_penalty"


@pytest.mark.parametrize("qtr", [1, 2, 3, 4])
def test_quarter_ending_before_the_flag_means_no_penalty(qtr):
    result = next_snap_clocks(qtr, 4, play_clock_left=5, clock_running=True)
    assert snaps(result) == (4, None)
    assert result["penalty_status"] == "no_penalty"


def test_q2_ten_second_runoff_ends_the_half():
    result = next_snap_clocks(2, 12, play_clock_left=3, clock_running=True, ten_second_runoff=True)
    assert snaps(result) == (12, None)
    assert result["penalty_status"] == "half_over"


def test_q1_ends_during_the_runoff():
    result = next_snap_clocks(1, 10, play_clock_left=0, clock_running=True)
    assert snaps(result) == (10, 0)
    assert result["penalty"]["game_seconds_remaining"] == 2700


@pytest.mark.parametrize("qtr", [2, 4])
@pytest.mark.parametrize("runoff, penalty", [(True, 50 - 2 - 10), (False, 50 - 2)])
def test_ten_second_runoff(qtr, runoff, penalty):
    result = next_snap_clocks(qtr, 50, 2, True, ten_second_runoff=runoff)
    assert snaps(result) == (50, penalty)


@pytest.mark.parametrize(
    "kwargs, message",
    [
        (dict(qtr=5), "Overtime"),
        (dict(quarter_seconds_remaining=901), "1-900"),
        (dict(play_clock_left=-1), "negative"),
    ],
)
def test_bad_input(kwargs, message):
    inputs = dict(qtr=1, quarter_seconds_remaining=600, play_clock_left=3, clock_running=True)
    with pytest.raises(ValueError, match=message):
        next_snap_clocks(**{**inputs, **kwargs})
