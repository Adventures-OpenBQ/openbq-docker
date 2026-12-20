# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Wilder's own worked examples, and how far the engine is from them.

J. Welles Wilder Jr., New Concepts in Technical Trading Systems (Trend Research,
1978) works RSI, the directional movement indicators, ADX, the average true
range and the Parabolic SAR by hand on daily work sheets. The figures below are
those work sheets': RSI from section VI (Fig. 6.2), directional movement from
section IV, the average true range from Table 3.4 and the Parabolic system from
section II.

Three things are checked:

* tests/wilder_reference.py, which starts each average the way the book does,
  reproduces the work sheets to the book's own hand-rounded precision;
* the engine, which starts each average from its first value instead, does NOT
  reproduce them on so few bars -- recorded as strict expected failures, so the
  difference is on file and a change to the engine's start cannot slip in
  unnoticed;
* the engine and the reference are the same numbers once the start has faded.

Wilder's start is test reference only. It is not part of the product: a study
that used it would have to be identified as following Wilder's text.
"""

import datetime as dt

import polars as pl
import pytest

from tests import wilder_reference as wilder
from openbq_ta.compute import compute
from openbq_ta.registry import col_suffix, get, resolve
from tests.ta_helpers import fixture_frame

# Section VI, Fig. 6.2: closes for days 1-38, RSI(14) for days 15-38.
RSI_CLOSE = [54.8, 56.8, 57.85, 59.85, 60.57, 61.1, 62.17, 60.6, 62.35, 62.15, 62.35, 61.45, 62.8, 61.37,
 62.5, 62.57, 60.8, 59.37, 60.35, 62.35, 62.17, 62.55, 64.55, 64.37, 65.3, 64.42, 62.9, 61.6,
 62.05, 60.05, 59.7, 60.9, 60.25, 58.27, 58.7, 57.72, 58.1, 58.2]
RSI_14 = [74.36, 74.55, 65.75, 59.68, 61.98, 66.44, 65.75, 67.0, 71.43, 70.5, 72.14, 67.95, 60.78, 55.56,
 56.71, 49.49, 48.19, 52.38, 50.0, 43.5, 45.36, 42.53, 44.13, 44.75]

# Table 3.4: open, high, low, close for eight days.
ATR_BARS = [(50.0, 51.2, 49.8, 50.9), (50.7, 51.8, 50.3, 51.5), (51.7, 52.9, 51.7, 52.8),
 (52.5, 53.7, 52.3, 53.5), (53.6, 54.8, 53.5, 54.7), (54.4, 54.4, 52.9, 53.0),
 (52.9, 53.2, 52.0, 52.0), (52.0, 52.7, 52.0, 52.2)]

# Section IV work sheet: high, low, close for days 1-42 ...
DM_BARS = [(274, 272, 272.75), (273.25, 270.25, 270.75), (272, 269.75, 270), (270.75, 268, 269.25),
 (270, 269, 269.75), (270.5, 268, 270), (268.5, 266.5, 266.5), (265.5, 263, 263.25),
 (262.5, 259, 260.25), (263.5, 260, 263), (269.5, 263, 266.5), (267.25, 265, 267),
 (267.5, 265.5, 265.75), (269.75, 266, 268.5), (268.25, 263.25, 264.25), (264, 261.5, 264),
 (268, 266.25, 266.5), (266, 264.25, 265.25), (274, 267, 273), (277.5, 273.5, 276.75),
 (277, 272.5, 273), (272, 269.5, 270.25), (267.75, 264, 266.75), (269.25, 263, 263),
 (266, 263.5, 265.5), (265, 262, 262.25), (264.75, 261.5, 262.75), (261, 255.5, 255.5),
 (257.5, 253, 253), (259, 254, 257.5), (259.75, 257.5, 257.5), (257.25, 250, 250),
 (250, 247, 249.75), (254.25, 252.75, 253.75), (254, 250.5, 251.25), (253.25, 250.25, 250.5),
 (253.25, 251, 253), (251.75, 250.5, 251.5), (253, 249.5, 250), (251.5, 245.25, 245.75),
 (246.25, 240, 242.75), (244.25, 241.25, 243.5)]
# ... its TR, +DM and -DM columns for days 2-42 ...
DM_TR = [3.0, 2.25, 2.75, 1.0, 2.5, 3.5, 3.5, 4.25, 3.5, 6.5, 2.25, 2.0, 4.0, 5.25, 2.75, 4.0, 2.25,
 8.75, 4.5, 4.5, 3.5, 6.25, 6.25, 3.0, 3.5, 3.25, 7.25, 4.5, 6.0, 2.25, 7.5, 3.0, 4.5, 3.5, 3.0,
 2.75, 2.5, 3.5, 6.25, 6.25, 3.0]
DM_PLUS = [0, 0, 0, 0, 0, 0, 0, 0, 1.0, 6.0, 0, 0.25, 2.25, 0, 0, 4.0, 0, 8.0, 3.5, 0, 0, 0, 1.5, 0, 0, 0,
 0, 0, 1.5, 0.75, 0, 0, 4.25, 0, 0, 0, 0, 1.25, 0, 0, 0]
DM_MINUS = [1.75, 0.5, 1.75, 0, 1.0, 1.5, 3.5, 4.0, 0, 0, 0, 0, 0, 2.75, 1.75, 0, 2.0, 0, 0, 1.0, 3.0, 5.5,
 0, 0, 1.5, 0.5, 6.0, 2.5, 0, 0, 7.5, 3.0, 0, 2.25, 0.25, 0, 0.5, 0, 4.25, 5.25, 0]
# ... +DI(14) and -DI(14) for days 15-42, and ADX(14) for days 28-42.
DI_PLUS = [20, 19, 26, 25, 37, 41, 37, 34, 30, 30, 28, 26, 25, 22, 20, 20, 21, 18, 17, 23, 22, 21, 20, 19,
 20, 18, 16, 15]
DI_MINUS = [36, 38, 35, 37, 31, 28, 27, 31, 38, 34, 32, 33, 32, 38, 39, 36, 34, 42, 45, 42, 43, 41, 39, 38,
 36, 39, 44, 42]
ADX_14 = [16, 17, 18, 18, 20, 22, 22, 23, 23, 24, 25, 25, 26, 27, 29]

# Section II work sheet: day, high, low, SAR for days 4-40.
SAR_ROWS = [(4, 52.35, 51.5, 50.0), (5, 52.1, 51.0, 50.05), (6, 51.8, 50.5, 50.1), (7, 52.1, 51.25, 50.15),
 (8, 52.5, 51.7, 50.19), (9, 52.8, 51.85, 50.28), (10, 52.5, 51.5, 50.43),
 (11, 53.5, 52.3, 50.57), (12, 53.5, 52.5, 50.8), (13, 53.8, 53.0, 51.02),
 (14, 54.2, 53.5, 51.3), (15, 53.4, 52.5, 51.67), (16, 53.5, 52.1, 51.96),
 (17, 54.4, 53.0, 52.1), (18, 55.2, 54.0, 52.1), (19, 55.7, 55.0, 52.6),
 (20, 57.0, 56.0, 53.16), (21, 57.5, 56.5, 53.93), (22, 58.0, 57.0, 54.64),
 (23, 57.7, 56.5, 55.31), (24, 58.0, 57.3, 55.85), (25, 57.5, 56.7, 56.28),
 (26, 57.0, 56.3, 58.0), (27, 56.7, 56.2, 57.97), (28, 57.5, 56.0, 57.9),
 (29, 56.7, 55.5, 57.79), (30, 56.0, 55.0, 57.61), (31, 56.2, 54.9, 57.35),
 (32, 54.8, 54.0, 57.06), (33, 55.5, 54.5, 56.63), (34, 54.7, 53.8, 56.26),
 (35, 54.0, 53.0, 55.87), (36, 52.5, 51.5, 55.35), (37, 51.0, 50.0, 54.58),
 (38, 51.5, 50.5, 53.66), (39, 51.7, 50.2, 52.93), (40, 53.0, 51.5, 52.34)]


def _frame(rows) -> pl.DataFrame:
    """Bars from (open, high, low, close) rows, typed the way the engine expects."""
    start = dt.date(1977, 6, 1)
    cols = [[float(v) for v in col] for col in zip(*rows)]
    return pl.DataFrame({
        "date": [start + dt.timedelta(days=i) for i in range(len(rows))],
        "open": cols[0], "high": cols[1], "low": cols[2], "close": cols[3],
        "adj_close": cols[3], "vwap": cols[3], "volume": [1000.0] * len(rows),
    })


def _run(frame: pl.DataFrame, name: str, **params) -> dict[str, list]:
    req = resolve(name, **params)
    out = compute(frame, [req])
    return {c: out[c + col_suffix(req)].to_list() for c in get(name).render}


DM_FRAME_ROWS = [(c, h, low, c) for h, low, c in DM_BARS]
RSI_FRAME_ROWS = [(c, c, c, c) for c in RSI_CLOSE]

# --- the reference reproduces the book --------------------------------------


def test_reference_rsi_matches_the_work_sheet():
    rsi = wilder.rsi(RSI_CLOSE, 14)
    # Fourteen changes need fifteen closes: nothing before day 15.
    assert rsi[:14] == [None] * 14
    # 0.6: the book carries its two averages at two decimals from day to day.
    assert rsi[14:] == pytest.approx(RSI_14, abs=0.6)


def test_reference_average_true_range_matches_table_3_4():
    atr = wilder.average_true_range([(h, low, c) for _, h, low, c in ATR_BARS], 7)
    assert atr[:6] == [None] * 6
    # The seven ranges sum to 10.00; the book prints 9.90 and so 1.41, then 1.31.
    assert atr[6] == pytest.approx(10.0 / 7)
    assert atr[6:] == pytest.approx([1.41, 1.31], abs=0.02)


def test_reference_directional_indicators_and_adx_match_the_work_sheet():
    out = wilder.directional(DM_BARS, 14)
    # The first DI is on day 15; the first ADX on day 28, the mean of the first
    # fourteen DX values.
    assert out["di_plus"][:14] == [None] * 14 and out["adx"][:27] == [None] * 27
    # The book rounds DI and DX to whole numbers and carries the rounded DX.
    assert out["di_plus"][14:] == pytest.approx(DI_PLUS, abs=0.6)
    assert out["di_minus"][14:] == pytest.approx(DI_MINUS, abs=0.6)
    assert out["adx"][27:] == pytest.approx(ADX_14, abs=0.75)


# --- what the engine shares with the book -----------------------------------


def test_true_range_and_directional_movement_match_the_work_sheet():
    out = _frame(DM_FRAME_ROWS).with_columns(
        get("adx").deps({"period": 14})[0].expr().alias("tr"),
    )
    assert out["tr"].to_list()[1:] == pytest.approx(DM_TR)
    assert wilder.true_ranges(DM_BARS)[1:] == pytest.approx(DM_TR)
    high, low = out["high"].to_list(), out["low"].to_list()
    for i in range(1, len(high)):
        up, down = high[i] - high[i - 1], low[i - 1] - low[i]
        assert (up if up > down and up > 0 else 0.0) == pytest.approx(DM_PLUS[i - 1])
        assert (down if down > up and down > 0 else 0.0) == pytest.approx(DM_MINUS[i - 1])


def test_parabolic_sar_matches_the_work_sheet_once_a_trade_is_reversed():
    sar = _run(_frame([(h, h, low, low) for _, h, low, _ in SAR_ROWS]), "sar",
               acceleration=0.02, maximum=0.2)["sar"]
    by_day = {day: (value, book) for (day, _, _, book), value in zip(SAR_ROWS, sar)}
    # The book enters long on day 4 from a short trade it does not tabulate, so
    # the first stops differ; a reversal resets stop, extreme and acceleration,
    # and from there the two are the same recurrence. Day 26 reverses to short
    # at the long trade's high; day 40 is stopped out again.
    for day in range(26, 40):
        value, book = by_day[day]
        assert value == pytest.approx(book, abs=0.015), day
    # The long trade converges on the book's stops before the reversal.
    for day in range(17, 26):
        value, book = by_day[day]
        assert value == pytest.approx(book, abs=0.2), day


# --- where the engine differs: the start of each average --------------------

STARTS_FROM_FIRST_VALUE = (
    "the engine starts Wilder's averages from the first value, not from the mean "
    "of the first period values; Wilder's start is test reference only"
)


@pytest.mark.xfail(strict=True, reason=STARTS_FROM_FIRST_VALUE)
def test_engine_rsi_matches_the_work_sheet():
    rsi = _run(_frame(RSI_FRAME_ROWS), "rsi", period=14)["rsi"]
    assert rsi[14:] == pytest.approx(RSI_14, abs=0.6)


@pytest.mark.xfail(strict=True, reason=STARTS_FROM_FIRST_VALUE)
def test_engine_directional_indicators_match_the_work_sheet():
    out = _run(_frame(DM_FRAME_ROWS), "adx", period=14)
    assert out["di_plus"][14:] == pytest.approx(DI_PLUS, abs=0.6)
    assert out["di_minus"][14:] == pytest.approx(DI_MINUS, abs=0.6)


@pytest.mark.xfail(strict=True, reason=STARTS_FROM_FIRST_VALUE)
def test_engine_adx_matches_the_work_sheet():
    adx = _run(_frame(DM_FRAME_ROWS), "adx", period=14)["adx"]
    assert adx[27:] == pytest.approx(ADX_14, abs=0.75)


# --- and where the difference has gone --------------------------------------

SETTLED = 250  # bars; (13/14)**250 is 9e-9 of the starting difference


def _raw_fixture() -> pl.DataFrame:
    """The 300-bar fixture with adjusted close set to close, so RSI and the
    raw-OHLC studies read the same prices as the reference."""
    return fixture_frame().with_columns(pl.col("close").alias("adj_close"))


def test_engine_rsi_is_wilders_once_the_start_has_faded():
    frame = _raw_fixture()
    ours = _run(frame, "rsi", period=14)["rsi"]
    book = wilder.rsi(frame["close"].to_list(), 14)
    assert ours[SETTLED:] == pytest.approx(book[SETTLED:], abs=1e-5)


def test_engine_atr_is_wilders_once_the_start_has_faded():
    frame = _raw_fixture()
    ours = _run(frame, "atr", period=14)["atr"]
    book = wilder.average_true_range(list(zip(*[frame[c].to_list() for c in ("high", "low", "close")])), 14)
    assert ours[SETTLED:] == pytest.approx(book[SETTLED:], abs=1e-6)


def test_engine_directional_indicators_and_adx_are_wilders_once_the_start_has_faded():
    frame = _raw_fixture()
    ours = _run(frame, "adx", period=14)
    book = wilder.directional(list(zip(*[frame[c].to_list() for c in ("high", "low", "close")])), 14)
    for column in ("di_plus", "di_minus", "adx"):
        assert ours[column][SETTLED:] == pytest.approx(book[column][SETTLED:], abs=1e-4), column
