import polars as pl
import pytest

from tvp.backtest import (
    OUTPUT_COLUMNS, add_results, avoidable_delays, describe, last_second_timeouts, load_all,
)  # fmt: skip
from tvp.plays import load_moments


@pytest.fixture(scope="module")
def moments():
    return load_all([2025])


def test_last_second_timeouts(moments):
    df = last_second_timeouts(moments)
    assert df.height > 200  # about 300 a season
    assert (df["elapsed"] >= 35).all()
    assert df["clock_running"].all()
    assert df["play_clock_left"].is_between(0, 7).all()
    assert (df["posteam_timeouts_remaining"] >= 1).all()
    assert (df["qtr"] <= 4).all()


def test_avoidable_delays(moments):
    df = avoidable_delays(moments)
    assert df.height > 100  # about 150 a season
    assert (df["posteam_timeouts_remaining"] >= 1).all()
    assert (df["play_clock_left"] == 0).all()
    assert df["desc"].str.contains("Delay of Game").all()


def test_results_have_every_output_column(moments):
    df = add_results(last_second_timeouts(moments).head(20))
    out = df.select(OUTPUT_COLUMNS)
    assert out.height == 20
    scored = out.drop_nulls("delta_pp")
    gap = (scored["wp_timeout"] - scored["wp_penalty"]) * 100 - scored["delta_pp"]
    assert gap.abs().max() < 1e-9
    assert (out["posteam"] != out["defteam"]).all()
    assert "WP timeout" in describe(scored.row(0, named=True))


def test_clock_management_flag(moments):
    late = moments.filter(pl.col("likely_clock_management"))
    assert late["qtr"].is_in([2, 4]).all()
    assert (late["half_seconds_remaining"] <= 120).all()


def test_seasons_without_play_end_times_use_typical_lengths():
    df = load_moments(2020).filter(pl.col("kind") == "offense timeout")
    estimated = df.drop_nulls("elapsed")
    assert estimated.height > 900
    assert estimated["elapsed_estimated"].all()
