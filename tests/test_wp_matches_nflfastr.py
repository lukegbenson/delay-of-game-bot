"""Check that vegas_wp() reproduces nflfastR's stored `vegas_wp` column.

Run with output:    python -m pytest tests/test_wp_matches_nflfastr.py -s
Another season:     python -m tests.test_wp_matches_nflfastr 2022
"""

import sys

import nflreadpy as nfl
import numpy as np
import polars as pl

from tvp.wp import add_receive_2h_ko, vegas_wp

SEASON = 2025


def compare(season: int) -> pl.DataFrame:
    """Scrimmage plays with our WP, the stored WP and the absolute difference."""
    pbp = nfl.load_pbp([season]).filter(
        (pl.col("qtr") <= 4)
        & pl.col("down").is_not_null()
        & pl.col("vegas_wp").is_not_null()
        & pl.col("play_type").is_in(["run", "pass"])
    )
    pbp = add_receive_2h_ko(pbp).with_columns(
        home=(pl.col("posteam") == pl.col("home_team")).cast(pl.Int64)
    )
    pbp = pbp.with_columns(our_wp=pl.Series(vegas_wp(pbp), dtype=pl.Float64))
    return pbp.with_columns(abs_diff=(pl.col("our_wp") - pl.col("vegas_wp")).abs())


def report(df: pl.DataFrame, season: int) -> None:
    diff = df["abs_diff"].to_numpy()
    print(f"\nSeason {season}: {len(diff)} run/pass plays")
    print(f"  median abs diff  {np.median(diff):.2e}")
    print(f"  mean abs diff    {diff.mean():.2e}")
    print(f"  99th percentile  {np.quantile(diff, 0.99):.2e}")
    print(f"  max              {diff.max():.2e}")
    for limit in (0.001, 0.005):
        print(f"  within {limit}     {np.mean(diff < limit):.4%}")
    cols = [
        "game_id", "play_id", "qtr", "time", "posteam", "home", "receive_2h_ko",
        "spread_line", "score_differential", "down", "ydstogo", "yardline_100",
        "posteam_timeouts_remaining", "defteam_timeouts_remaining",
        "vegas_wp", "our_wp", "abs_diff",
    ]  # fmt: skip
    print("10 worst rows:")
    with pl.Config(tbl_cols=-1, tbl_rows=10, tbl_width_chars=250, tbl_hide_dataframe_shape=True):
        print(df.sort("abs_diff", descending=True).select(cols).head(10))


def test_matches_nflfastr():
    df = compare(SEASON)
    report(df, SEASON)
    assert df.height > 30_000  # a full season
    assert df["abs_diff"].null_count() == 0
    diff = df["abs_diff"].to_numpy()
    assert np.median(diff) < 0.001
    assert np.mean(diff < 0.005) >= 0.99


if __name__ == "__main__":
    for arg in sys.argv[1:] or [str(SEASON)]:
        report(compare(int(arg)), int(arg))
