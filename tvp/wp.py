"""Win probability from nflfastR's spread model (the `vegas_wp` column).

The model lives in the R package nflfastR (7.0.0 or newer), so vegas_wp() hands the
states to R and reads the answers back. Every call starts R, which takes about as long
for one row as for thousands: put all the states in one table and call it once.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import polars as pl

R_SCRIPT = Path(__file__).with_name("wp.R")

REQUIRED_COLUMNS = [
    "receive_2h_ko",
    "home_team",
    "posteam",
    "score_differential",
    "half_seconds_remaining",
    "game_seconds_remaining",
    "spread_line",  # points the HOME team is favored by
    "down",
    "ydstogo",
    "yardline_100",
    "posteam_timeouts_remaining",
    "defteam_timeouts_remaining",
]

# Used by the model when present: kickoff rules and field goal odds depend on them.
OPTIONAL_COLUMNS = ["season", "roof"]

# Used when spread_line is missing, as nflfastR does (home team favored by 1.5).
DEFAULT_SPREAD = 1.5


def add_receive_2h_ko(pbp: pl.DataFrame) -> pl.DataFrame:
    """Add `receive_2h_ko` to nflverse play-by-play rows.

    It is 1 in the first half for the team that will receive the second half kickoff,
    i.e. the team that kicked off to open the game.
    """
    home = (pl.col("posteam") == pl.col("home_team")).cast(pl.Int64)
    kicked_off_first = home != pl.col("home_opening_kickoff")
    return pbp.with_columns(
        receive_2h_ko=((pl.col("qtr") <= 2) & kicked_off_first).cast(pl.Int64)
    )


def vegas_wp(df: pl.DataFrame) -> np.ndarray:
    """Win probability for the possession team, one value per row of df.

    df needs REQUIRED_COLUMNS and can have OPTIONAL_COLUMNS. Regulation only.
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"missing columns: {missing}")
    if "qtr" in df.columns and (df["qtr"] > 4).any():
        raise ValueError("overtime states (qtr > 4) are not supported")
    if df.height == 0:
        return np.array([], dtype=float)
    if shutil.which("Rscript") is None:
        raise RuntimeError("Rscript was not found on PATH. Install R to compute win probability.")

    columns = REQUIRED_COLUMNS + [c for c in OPTIONAL_COLUMNS if c in df.columns]
    states = df.select(columns).with_columns(pl.col("spread_line").fill_null(DEFAULT_SPREAD))

    with tempfile.TemporaryDirectory() as tmp:
        states_path, result_path = Path(tmp, "states.csv"), Path(tmp, "result.csv")
        states.write_csv(states_path, null_value="NA")
        run = subprocess.run(
            ["Rscript", str(R_SCRIPT), str(states_path), str(result_path)],
            capture_output=True,
            text=True,
        )
        if run.returncode != 0:
            raise RuntimeError(f"nflfastR failed:\n{run.stderr.strip()}")
        result = pl.read_csv(
            result_path, null_values="NA", schema_overrides={"vegas_wp": pl.Float64}
        )
    return result["vegas_wp"].to_numpy()
