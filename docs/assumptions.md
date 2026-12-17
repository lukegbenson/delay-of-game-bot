# Assumptions

How we build the scenario that didn't happen. The numbers come from the 2024 and 2025
seasons unless noted, and the rules from the
[2026 NFL rulebook](https://operations.nfl.com/the-rules/nfl-rulebook/).

## Which plays we compare

1. **Last-second timeouts only.** The comparison only makes sense if the play
   clock was about to run out. Otherwise the offense could simply have snapped the ball.
   With the clock running, that means a timeout called at least 35 seconds after the
   previous play ended: 582 offensive timeouts in 2024-2025.
2. **Timeouts with the game clock stopped are left out for now.** We have no tested way to
   tell whether the play clock was about to expire.
3. The defense always accepts the 5 yards.
4. Penalties taken with no timeouts left are skipped, since a timeout wasn't possible.

## Game clock

**Step 1. Estimate when the previous play ended.**

    play_end = game clock at the previous snap
               - (time of day the play ended - time of day it began)

The data has no end times for 2020 and 2021, and a few are missing later. There we use a
typical play length instead (run 4 seconds, pass 5, punt 9, and so on). On 2023-2025
plays this agrees with the real timing about 99% of the time on which timeouts are
last-second. These rows are flagged `timing_estimated` in the backtest.

**Step 2. Was the clock running?**

Check these in order:

1. **Two-minute warning or new quarter: stopped.** The warning has no row of its own in
   the data, so we detect it: the timeout or flag is at exactly 2:00 in Q2 or Q4, and the
   previous snap was before 2:00. For a new quarter, the previous snap was in the quarter
   before.
2. **More than 5 game-clock seconds since `play_end`: running.** The 5 seconds allows for
   error in our estimate of `play_end`.
3. **Otherwise: stopped.**

This works for real penalties and for the last-second timeouts we compare (35 seconds or
more). It would not work for a timeout called right after a tackle, which shows about 0
seconds even though the clock was running. We don't compare those.

**Step 3. When would the flag have come?**

- Clock stopped: at the same game time as the timeout.
- Clock running: at `play_end - 42`, and never earlier in the game than the timeout itself.
- We use **42 seconds, not 40**. On real penalties after ordinary plays, the
  flag comes a median of 42 seconds after our estimate of `play_end`.

**Step 4. How much more comes off before the next snap?** Only if the clock was running:

| When the flag comes | Extra time off |
|---|---|
| Q1, Q3, and Q2 before 2:00 | 16 seconds |
| Q4 before 2:00 | 0 |
| Last 2:00 of Q2 or Q4 | 10-second runoff, or 0 if it is declined |

- The 16 seconds is the median on real penalties (middle half: 10 to 19).
- In Q2, the 16 seconds can't take the clock below 2:00, because the two-minute warning
  stops it.
- If the clock would have reached 2:00 (Q2 or Q4) or the end of the quarter before the
  flag, there would have been no penalty, so we skip the play.
- Rule 4-3-2 covers when the clock restarts. These rules hold from 2020 on. Before that,
  the clock also restarted early in Q4.

**The 10-second runoff: the defense chooses.** We score the penalty with and without it, and
the defense takes whichever leaves the offense with the lower win probability.

- It can be forced on or off with `--ten-second-runoff`.
- If the offense leads, the defense nearly always declines. That fits 2024-2025, when the
  offense was leading on 10 of the 11 real cases and no time came off in any of those 10.
- That a runoff applies at all is our reading of Rule 4-7-1, plus one play.
- If 10 seconds or fewer remain, the runoff ends the half. In Q4 the score then decides the
  game (a tie counts as 50%). In Q2 we score the start of the second half, with the
  receiving team at its own 30.
- We ignore the offense's option to spend a timeout to avoid the runoff.

**Timeout scenario.** The clock stops when the timeout is called and starts on the next
snap, so no time comes off. If the offense really took the penalty, we put the timeout at
the game time of the flag.

## Down, distance and field position

- **Timeout:** nothing changes except one fewer offensive timeout.
- **Penalty:** same down, 5 yards back, 5 more to go. Near the offense's own goal it is
  half the distance, rounded down: `min(5, yards to own goal // 2)`.
- The source data shows timeouts remaining *after* a timeout, so we add one back for the
  penalty scenario.

## Data quirks

- `play_clock` is always `"0"`, so we estimate it from the game clock.
- `end_clock_time` is the time of day (UTC), not the game clock.
- Timeout rows have no `posteam`, `down` or `yardline_100`. We take them from the next snap.
- `play_id` is not in time order around timeouts, so we keep the file order.
- Delay-of-game rows show the down and distance before the penalty is enforced.

## What the model doesn't see

- Any benefit of a timeout beyond the clock, such as rest or a better play call.
- The differences may be small enough that some are model noise.
- **It gives timeouts little value early.** In one-score games in 2024-2025, one timeout was
  worth this many WP points on average:

  | | One timeout | 5 yards |
  |---|---|---|
  | Q1 | 0.02 | 1.31 |
  | Q2 before 2:00 | 0.13 | 1.46 |
  | Q2 last 2:00 | 0.50 | 1.47 |
  | Q3 | 0.03 | 1.78 |
  | Q4 before 5:00 | 0.14 | 2.04 |
  | Q4 5:00 to 2:00 | 0.42 | 2.55 |
  | Q4 last 2:00 | 0.94 | 3.65 |

- **It treats every yard to go about the same.** Going from 3rd & 1 to 3rd & 6 costs about as
  much as going from 3rd & 15 to 3rd & 20, so it probably understates the penalty in short
  yardage.
- **Outside check.** On Brian Burke's 2014 example (3rd & 1 at midfield, 3rd quarter, up 3),
  he put the penalty at about 2 points and the timeout at about 3. This model says 1.9 and
  about 0, so it calls the timeout where he would take the penalty.

## Backtest

- **Seasons:** 2020-2025, playoffs included. The 4th quarter clock rule changed in 2020.
- **`likely_clock_management`:** any timeout or penalty inside the last 2:00 of either half.
  The team may have wanted to stop the clock, not avoid the penalty.
- **Penalties are scored with the same clock rules as timeouts**, not with the clock at the
  snap that really followed.
- We can't tell when a team took the penalty on purpose, such as before a punt.
