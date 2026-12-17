# timeout_vs_penalty

The play clock is about to run out. Should the offense call a timeout, or take the
5-yard delay-of-game penalty? This compares the two using win probability (WP) from
nflfastR's spread model, the one behind nflverse's `vegas_wp` column.

**The short answer:** usually call the timeout. But in a close 4th quarter, don't spend your
*last* timeout to avoid the penalty if you are backed up near your own goal line, or need
20+ yards on your own side of the field. [The numbers are below](#when-to-take-the-penalty).

It covers offensive delay of game in regulation only. How it works is in
[docs/assumptions.md](docs/assumptions.md).

## Setup

Needs Python 3.11+ and R.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
Rscript -e 'install.packages("nflfastR", repos = "https://cloud.r-project.org")'
```

nflfastR must be 7.0.0 or newer.

## Use

Describe a situation:

```bash
.venv/bin/python -m tvp.cli --qtr 3 --clock 7:00 --play-clock 1 --clock-running \
  --down 3 --ydstogo 1 --yardline 50 --score-diff 3 \
  --pos-to 3 --def-to 3 --home 1 --spread 3 --receive-2h-ko 0
```

`--yardline` is yards from the opponent's end zone. `--spread` is the points the HOME team
is favored by.

Or use a real play: a timeout, a delay of game, or any other snap.

```bash
.venv/bin/python -m tvp.cli --game-id 2025_09_CHI_CIN --play-id 2888
```

Run `--help` for every option. Run the tests with `.venv/bin/python -m pytest`.

Run the backtest on 2020-2025 (a few minutes the first time; it downloads the data):

```bash
.venv/bin/python -m tvp.backtest
```

It prints a summary and the 10 worst timeouts and delays of game, and saves four CSV files
in `output/`.

Search a grid of 1.66 million made-up situations for the ones where the penalty wins (a
minute or two):

```bash
.venv/bin/python -m tvp.grid
```

It saves `grid_summary.csv` and `grid_penalty_wins.csv` in `output/`.

## When to take the penalty

From the grid search, which varies time, score, down, distance, field position and both
teams' timeouts for two even teams. The timeout always comes as the play clock hits 0.

- The penalty is better by more than 0.5 WP points in only **4%** of situations.
- **86%** of those are in the 4th quarter with **one timeout left**.
- Its biggest edge is **3.9 points**.

**4th quarter, score within 4, last timeout:**

| Ball at | Yards to go | Average edge for the penalty (WP points) | Penalty better by 0.5+ |
|---|---|---|---|
| **Own 2 or 5** | 1-15 | **+1.6** | **92%** |
| **Own 2 or 5** | 20+ | **+2.0** | **94%** |
| **Own 10-40** | 20+ | **+1.2** | **85%** |
| Own 10-40 | 1-15 | 0.0 | 24% |
| Midfield to opponent's 45 | 1-15 | -1.8 | 0% |
| Midfield to opponent's 45 | 20+ | -0.4 | 7% |
| Opponent's 40 or closer | 1-15 | -2.0 | 1% |
| Opponent's 40 or closer | 20+ | -1.0 | 2% |

**Example: 4th & 20 at your own 30, tied, 4:30 left**

| Timeouts left | WP with timeout | WP with penalty | Better choice |
|---|---|---|---|
| 1 | 39.1% | 41.6% | **Penalty** by 2.5 |
| 2 | 42.9% | 41.8% | Timeout by 1.1 |
| 3 | 43.1% | 42.4% | Timeout by 0.8 |

With one timeout left, the penalty still wins in 96% of 400 similar situations.

**Why:** the yards are cheap there. You are probably punting anyway, and near your own goal
line the penalty is only half the distance. The last timeout is also worth far more than the
second or third.

**Keep in mind:**

- It is rare. None of the 1,772 last-second timeouts in 2020-2025 came in the three bold
  spots.
- These are one model's estimates. It gives timeouts little value early in games, and
  [other limits](docs/assumptions.md#what-the-model-doesnt-see) apply.
