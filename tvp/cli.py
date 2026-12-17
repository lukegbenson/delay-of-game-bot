"""Timeout or delay of game? Compare the two for one situation.

Describe a situation:
  python -m tvp.cli --qtr 3 --clock 7:00 --play-clock 1 --clock-running \\
    --down 3 --ydstogo 1 --yardline 50 --score-diff 3 \\
    --pos-to 3 --def-to 3 --home 1 --spread 3 --receive-2h-ko 0

Or use a real play (a timeout, a delay of game, or any snap):
  python -m tvp.cli --game-id 2025_01_KC_LAC --play-id 1234
"""

from __future__ import annotations

import argparse
import re

from tvp.decide import STATE_FIELDS, compare
from tvp.plays import LAST_SECOND_AFTER, find_moment

DOWNS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}

# CLI option -> state field, for options that only describe a manual situation.
MANUAL = {
    "qtr": "qtr",
    "clock": "quarter_seconds_remaining",
    "down": "down",
    "ydstogo": "ydstogo",
    "yardline": "yardline_100",
    "score_diff": "score_differential",
    "pos_to": "posteam_timeouts_remaining",
    "def_to": "defteam_timeouts_remaining",
    "home": "home",
    "spread": "spread_line",
    "receive_2h_ko": "receive_2h_ko",
}


def clock_seconds(text: str) -> int:
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d)", text)
    if not match:
        raise argparse.ArgumentTypeError(f"use M:SS, such as 7:00, not {text!r}")
    return int(match[1]) * 60 + int(match[2])


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    manual = parser.add_argument_group("describe a situation (offense's point of view)")
    manual.add_argument("--qtr", type=int)
    manual.add_argument("--clock", type=clock_seconds, help="time left in the quarter, M:SS")
    manual.add_argument("--down", type=int)
    manual.add_argument("--ydstogo", type=int)
    manual.add_argument("--yardline", type=int, help="yards from the opponent's end zone")
    manual.add_argument("--score-diff", type=int, help="offense's score minus defense's")
    manual.add_argument("--pos-to", type=int, help="offense's timeouts left")
    manual.add_argument("--def-to", type=int, help="defense's timeouts left")
    manual.add_argument("--home", type=int, choices=(0, 1), help="1 if the offense is at home")
    manual.add_argument("--spread", type=float, help="points the HOME team is favored by")
    manual.add_argument("--receive-2h-ko", type=int, choices=(0, 1),
                        help="1 if the offense gets the second half kickoff (0 after halftime)")  # fmt: skip

    real = parser.add_argument_group("or use a real play")
    real.add_argument("--game-id", help="such as 2025_01_KC_LAC")
    real.add_argument("--play-id", type=int)

    both = parser.add_argument_group("clock (for a real play, these override the data)")
    both.add_argument("--play-clock", type=int, help="seconds left on the play clock")
    both.add_argument("--clock-running", action=argparse.BooleanOptionalAction,
                      help="was the game clock running? (default for a situation: no)")  # fmt: skip
    both.add_argument("--ten-second-runoff", choices=("auto", "on", "off"), default="auto",
                      help="last 2:00 of a half; auto = if it helps the defense")  # fmt: skip

    args = parser.parse_args(argv)
    given = [f"--{name.replace('_', '-')}" for name in MANUAL if getattr(args, name) is not None]
    if args.game_id or args.play_id is not None:
        if not args.game_id or args.play_id is None:
            parser.error("--game-id and --play-id go together")
        if given:
            parser.error(f"can't be combined with --game-id: {', '.join(given)}")
    elif len(given) < len(MANUAL) or args.play_clock is None:
        needed = [*MANUAL, "play_clock"]
        absent = [f"--{n.replace('_', '-')}" for n in needed if getattr(args, n) is None]
        parser.error(f"missing: {', '.join(absent)} (or use --game-id and --play-id)")
    return args


def manual_state(args: argparse.Namespace) -> dict:
    state = {field: getattr(args, name) for name, field in MANUAL.items()}
    return {
        **state,
        "play_clock_left": args.play_clock,
        "clock_running": bool(args.clock_running),
        "ten_second_runoff": args.ten_second_runoff,
    }


def real_state(args: argparse.Namespace) -> tuple[dict, list[str]]:
    """The state for a play from the data, and lines describing the play."""
    moment = find_moment(args.game_id, args.play_id)
    state = {f: moment[f] for f in [*STATE_FIELDS, "season", "roof"]}
    state["ten_second_runoff"] = args.ten_second_runoff
    if state["spread_line"] is None:
        state["spread_line"] = 1.5  # what nflfastR assumes
    lines = [f"{moment['game_id']}, {moment['posteam']} ball: {moment['desc']}"]

    if args.clock_running is not None:
        state["clock_running"] = args.clock_running
        if state["play_clock_left"] is None:
            state["play_clock_left"] = 0
    if args.play_clock is not None:
        state["play_clock_left"] = args.play_clock
    if state["clock_running"] is None:
        raise ValueError(
            "the data doesn't show whether the game clock was running here. "
            "Add --clock-running or --no-clock-running."
        )

    overridden = args.clock_running is not None or args.play_clock is not None
    elapsed = moment["elapsed"]
    if moment["kind"] == "offense timeout" and not overridden:
        if elapsed is not None and elapsed < LAST_SECOND_AFTER:
            lines.append(
                f"Caution: called {elapsed:.0f} game seconds after the previous play, so we can't "
                "tell that the play clock was about to run out."
            )
            if not state["clock_running"]:
                lines.append(
                    "The clock is treated as stopped. If the timeout came right after a tackle, "
                    "use --clock-running and --play-clock."
                )
    return state, lines


def clock_text(quarter_seconds: int) -> str:
    return f"{quarter_seconds // 60}:{quarter_seconds % 60:02d}"


def spot_text(yardline_100: int) -> str:
    if yardline_100 == 50:
        return "the 50"
    return f"own {100 - yardline_100}" if yardline_100 > 50 else f"opp {yardline_100}"


def snap_text(s: dict) -> str:
    goal = s["ydstogo"] == s["yardline_100"]
    return (
        f"Q{s['qtr']} {clock_text(s['quarter_seconds_remaining'])}, "
        f"{DOWNS[s['down']]} & {'goal' if goal else s['ydstogo']} at {spot_text(s['yardline_100'])}, "
        f"{s['posteam_timeouts_remaining']} TO left"
    )


def situation_text(s: dict) -> str:
    score = s["score_differential"]
    lead = "tied" if score == 0 else f"up {score}" if score > 0 else f"down {-score}"
    favored = s["spread_line"] if s["home"] else -s["spread_line"]
    line = "pick'em" if favored == 0 else (
        f"favored by {favored:g}" if favored > 0 else f"underdog by {-favored:g}"
    )  # fmt: skip
    clock = f"running, {s['play_clock_left']} on play clock" if s["clock_running"] else "stopped"
    return f"{snap_text(s)}, {lead}, {'home' if s['home'] else 'away'}, {line}, game clock {clock}"


def report(state: dict, result: dict) -> str:
    def wp(value: float) -> str:
        return f"WP {value:.1%}"

    lines = [
        situation_text(state),
        "",
        f"TIMEOUT:  snap at {snap_text(result['timeout_snap'])} -> {wp(result['wp_timeout'])}",
    ]
    if result["penalty_snap"]:
        lines.append(
            f"PENALTY:  snap at {snap_text(result['penalty_snap'])} -> {wp(result['wp_penalty'])}"
        )
    elif result["wp_penalty"] is not None:
        ends = "game" if state["qtr"] == 4 else "half"
        lines.append(f"PENALTY:  the {ends} ends -> {wp(result['wp_penalty'])}")
    else:
        lines.append("PENALTY:  no next snap to score")
    if result["delta_pp"] is not None:
        lines.append(f"Difference: {result['delta_pp']:+.1f} pts -> {result['recommendation']}")
        lines.append(f"Yards enforced: {result['yards_enforced']}")
    else:
        lines.append(result["recommendation"])
    lines.append(f"Clock note: {result['clock_note']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        if args.game_id:
            state, lines = real_state(args)
            print("\n".join(lines))
        else:
            state = manual_state(args)
        print(report(state, compare(state)))
    except (ValueError, RuntimeError) as error:
        raise SystemExit(f"Error: {error}") from None


if __name__ == "__main__":
    main()
