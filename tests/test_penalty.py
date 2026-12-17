import pytest

from tvp.penalty import apply_delay_of_game


@pytest.mark.parametrize(
    "down, ydstogo, yardline_100, yards",
    [
        pytest.param(3, 1, 50, 5, id="midfield 3rd and 1"),
        pytest.param(4, 2, 40, 5, id="4th and 2"),
        pytest.param(1, 3, 3, 5, id="goal to go at the 3"),
        pytest.param(1, 10, 90, 5, id="own 10, half the distance is exactly 5"),
        pytest.param(2, 8, 91, 4, id="own 9, 4.5 rounds down"),
        pytest.param(2, 8, 96, 2, id="own 4, half the distance"),
        pytest.param(1, 10, 99, 0, id="own 1, 0.5 rounds down to nothing"),
    ],
)
def test_enforcement(down, ydstogo, yardline_100, yards):
    state = {"down": down, "ydstogo": ydstogo, "yardline_100": yardline_100}
    new_state, enforced = apply_delay_of_game(state)
    assert enforced == yards
    assert new_state == {
        "down": down,
        "ydstogo": ydstogo + yards,
        "yardline_100": yardline_100 + yards,
    }


def test_returns_a_new_state_and_keeps_other_fields():
    state = {"down": 3, "ydstogo": 1, "yardline_100": 50, "posteam_timeouts_remaining": 2}
    original = dict(state)
    new_state, _ = apply_delay_of_game(state)
    assert state == original
    assert new_state is not state
    assert new_state["posteam_timeouts_remaining"] == 2
