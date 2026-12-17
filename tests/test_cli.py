import pytest

from tvp.cli import main
from tvp.plays import find_moment

BURKE = (
    "--qtr 3 --clock 7:00 --play-clock 1 --clock-running --down 3 --ydstogo 1 --yardline 50 "
    "--score-diff 3 --pos-to 3 --def-to 3 --home 1 --spread 3 --receive-2h-ko 0"
).split()


def pick(moment, *fields):
    return tuple(moment[f] for f in fields)


def test_prints_both_choices(capsys):
    main(BURKE)
    out = capsys.readouterr().out
    assert "TIMEOUT:  snap at Q3 7:00, 3rd & 1 at the 50, 2 TO left" in out
    assert "PENALTY:  snap at Q3 6:43, 3rd & 6 at own 45, 3 TO left" in out
    assert "Clock note:" in out


@pytest.mark.parametrize(
    "argv, message",
    [
        (BURKE[2:], "missing: --qtr"),
        (["--game-id", "2025_09_CHI_CIN"], "go together"),
        (["--game-id", "2025_09_CHI_CIN", "--play-id", "1", "--down", "3"], "can't be combined"),
    ],
)
def test_bad_arguments(argv, message, capsys):
    with pytest.raises(SystemExit):
        main(argv)
    assert message in capsys.readouterr().err


def test_offense_timeout_gets_its_timeout_back():
    # Timeout #1 by HOU at 00:27, then 1st and 10 at the JAX 34 with 2 left.
    m = find_moment("2024_04_JAX_HOU", 1905)
    assert pick(m, "kind", "posteam", "qtr", "quarter_seconds_remaining") == (
        "offense timeout", "HOU", 2, 27)  # fmt: skip
    assert pick(m, "down", "ydstogo", "yardline_100") == (1, 10, 34)
    assert pick(m, "posteam_timeouts_remaining", "defteam_timeouts_remaining") == (3, 3)


def test_delay_of_game_with_the_clock_running():
    m = find_moment("2025_09_CHI_CIN", 2888)
    assert pick(m, "kind", "qtr", "quarter_seconds_remaining") == ("delay of game", 3, 516)
    assert pick(m, "down", "ydstogo", "yardline_100") == (3, 1, 1)
    assert pick(m, "clock_running", "play_clock_left") == (True, 0)


def test_delay_of_game_after_timeouts_has_the_clock_stopped():
    m = find_moment("2025_05_KC_JAX", 4166)
    assert pick(m, "kind", "posteam", "quarter_seconds_remaining") == ("delay of game", "KC", 3)
    assert pick(m, "posteam_timeouts_remaining", "defteam_timeouts_remaining") == (1, 0)
    assert m["clock_running"] is False


def test_defense_timeout_is_refused():
    with pytest.raises(ValueError, match="defense called this timeout"):
        find_moment("2025_12_PIT_CHI", 4362)
