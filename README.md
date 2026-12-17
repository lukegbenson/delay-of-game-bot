# timeout_vs_penalty

The play clock is about to run out. Should the offense call a timeout, or take the
5-yard delay-of-game penalty? This compares the two using win probability (WP) from
nflfastR's spread model, the one behind nflverse's `vegas_wp` column.

Regulation only, and offensive delay of game only.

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

## Sanity check: 3rd and 1 at midfield

The first command above is Brian Burke's 2014 example: 3rd quarter, up 3.

```
TIMEOUT:  snap at Q3 7:00, 3rd & 1 at the 50, 2 TO left -> WP 70.3%
PENALTY:  snap at Q3 6:43, 3rd & 6 at own 45, 3 TO left -> WP 68.5%
Difference: +1.9 pts -> CALL TIMEOUT
```

| WP points | Burke | This model |
|---|---|---|
| Cost of the penalty | about 2 | 1.9 |
| Value of the timeout | about 3 | about 0 |
| Better choice | Take the penalty | Call the timeout |

We agree on the penalty and disagree on the timeout, and that reverses the answer.

## How far to trust the answers

The model leans toward calling the timeout, for two reasons:

- **It gives timeouts little value.** In one-score games in 2024-2025, one timeout was
  worth this much on average:

  | | One timeout | 5 yards |
  |---|---|---|
  | Q1 | 0.02 | 1.31 |
  | Q2 before 2:00 | 0.13 | 1.46 |
  | Q2 last 2:00 | 0.50 | 1.47 |
  | Q3 | 0.03 | 1.78 |
  | Q4 before 5:00 | 0.14 | 2.04 |
  | Q4 5:00 to 2:00 | 0.42 | 2.55 |
  | Q4 last 2:00 | 0.94 | 3.65 |

- **It treats every yard to go about the same.** In the example above, each extra yard
  costs about 0.2 points on any down. So going from 3rd & 1 to 3rd & 6 costs the same as
  going from 3rd & 15 to 3rd & 20, although the first hurts the chance of converting much
  more. It probably understates the penalty in short yardage.

## More detail

- [docs/assumptions.md](docs/assumptions.md): how the scenario that didn't happen is built.
- [docs/data_notes.md](docs/data_notes.md): what the play-by-play data does and doesn't show.
