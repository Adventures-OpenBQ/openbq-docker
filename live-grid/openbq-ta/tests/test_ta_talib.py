# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""The engine against TA-Lib, the reference C library, on the committed fixture.

A second oracle beside the EODHD one (live-grid/tests/test_ta_parity.py): it
needs no network and no key, and TA-Lib does not round, so where two definitions
agree the tolerance is arithmetic noise, not four decimals. It runs wherever the
`dev` extra is installed and is skipped where TA-Lib is not.

Three kinds of agreement are asserted, and the difference is the point:

* EXACT -- the same definition, compared on every bar both sides have.
* SETTLED -- the same recurrence from a different first value. TA-Lib starts an
  EMA from a simple mean and Wilder's averages from the mean of the first period
  (his own start, see test_wilder_book.py); the engine starts both from the
  first value. They are compared once that start has faded.
* OFFSET -- OBV, where TA-Lib counts the first bar's volume and the engine
  starts at zero.
"""

import numpy as np
import polars as pl
import pytest

from openbq_ta.compute import compute
from openbq_ta.registry import col_suffix, get, resolve
from tests import wilder_reference as wilder
from tests.ta_helpers import fixture_frame

talib = pytest.importorskip("talib")

EXACT = 1e-9
SETTLED = 250  # bars; (13/14)**250 and (19/21)**250 are both below 1e-8


@pytest.fixture(scope="module")
def frame() -> pl.DataFrame:
    """The 300-bar fixture with adjusted close set to close: TA-Lib knows one
    price series, so both sides must read the same one."""
    return fixture_frame().with_columns(pl.col("close").alias("adj_close"))


@pytest.fixture(scope="module")
def ohlcv(frame) -> dict[str, np.ndarray]:
    return {c: frame[c].to_numpy().astype(float) for c in ("high", "low", "close", "volume")}


def _run(frame: pl.DataFrame, name: str, **params) -> dict[str, np.ndarray]:
    req = resolve(name, **params)
    out = compute(frame, [req])
    return {c: np.array(out[c + col_suffix(req)].to_list(), dtype=float)
            for c in get(name).render}


def _same(ours: np.ndarray, theirs: np.ndarray, tol: float, start: int = 0) -> None:
    """Equal wherever both have a value from `start` on, and that is most of it."""
    ours, theirs = ours[start:], np.asarray(theirs, dtype=float)[start:]
    both = ~np.isnan(ours) & ~np.isnan(theirs)
    assert both.sum() >= 0.8 * len(ours)
    assert np.abs(ours[both] - theirs[both]).max() <= tol


# --- EXACT -------------------------------------------------------------------


def test_moving_averages_and_deviation(frame, ohlcv):
    close = ohlcv["close"]
    _same(_run(frame, "sma", period=20)["sma"], talib.SMA(close, 20), EXACT)
    _same(_run(frame, "wma", period=20)["wma"], talib.WMA(close, 20), EXACT)
    _same(_run(frame, "stddev", period=20)["stddev"], talib.STDDEV(close, 20), EXACT)


def test_bollinger_bands_and_what_is_derived_from_them(frame, ohlcv):
    close = ohlcv["close"]
    up, mid, lo = talib.BBANDS(close, 20, 2, 2)
    ours = _run(frame, "bbands", period=20, k=2.0)
    _same(ours["bb_up"], up, EXACT)
    _same(ours["bb_mid"], mid, EXACT)
    _same(ours["bb_lo"], lo, EXACT)
    _same(_run(frame, "pct_b", period=20, k=2.0)["pct_b"], (close - lo) / (up - lo), EXACT)
    _same(_run(frame, "bandwidth", period=20, k=2.0)["bandwidth"], 100 * (up - lo) / mid, EXACT)


def test_channels_and_range_oscillators(frame, ohlcv):
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    donchian = _run(frame, "donchian", period=20)
    _same(donchian["dc_up"], talib.MAX(high, 20), EXACT)
    _same(donchian["dc_lo"], talib.MIN(low, 20), EXACT)
    _same(_run(frame, "willr", period=14)["willr"], talib.WILLR(high, low, close, 14), EXACT)
    _same(_run(frame, "roc", period=12)["roc"], talib.ROC(close, 12), EXACT)


def test_stochastics_fast_and_slow(frame, ohlcv):
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    k, d = talib.STOCHF(high, low, close, 14, 3, 0)
    fast = _run(frame, "stoch", k=14, smooth_k=1, d=3)
    _same(fast["stoch_k"], k, EXACT)
    _same(fast["stoch_d"], d, EXACT)
    k, d = talib.STOCH(high, low, close, 14, 3, 0, 3, 0)
    slow = _run(frame, "stoch", k=14, smooth_k=3, d=3)
    _same(slow["stoch_k"], k, EXACT)
    _same(slow["stoch_d"], d, EXACT)


@pytest.mark.xfail(strict=True, reason=(
    "the engine's mean deviation averages each bar's distance from its OWN mean; "
    "the standard takes the window's distances from the CURRENT mean. Up to 80 "
    "CCI points apart on this fixture. Engine fix pending a decision."))
def test_cci(frame, ohlcv):
    _same(_run(frame, "cci", period=20)["cci"],
          talib.CCI(ohlcv["high"], ohlcv["low"], ohlcv["close"], 20), EXACT)


# --- SETTLED: same recurrence, different first value -------------------------


def test_exponential_averages_once_the_start_has_faded(frame, ohlcv):
    close = ohlcv["close"]
    _same(_run(frame, "ema", period=20)["ema"], talib.EMA(close, 20), 1e-6, SETTLED)
    macd, signal, hist = talib.MACD(close, 12, 26, 9)
    ours = _run(frame, "macd", fast=12, slow=26, signal=9)
    _same(ours["macd"], macd, 1e-6, SETTLED)
    _same(ours["macd_signal"], signal, 1e-6, SETTLED)
    _same(ours["macd_hist"], hist, 1e-6, SETTLED)


def test_wilder_studies_once_the_start_has_faded(frame, ohlcv):
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    _same(_run(frame, "rsi", period=14)["rsi"], talib.RSI(close, 14), 1e-5, SETTLED)
    _same(_run(frame, "atr", period=14)["atr"], talib.ATR(high, low, close, 14), 1e-6, SETTLED)
    adx = _run(frame, "adx", period=14)
    _same(adx["adx"], talib.ADX(high, low, close, 14), 1e-4, SETTLED)
    _same(adx["di_plus"], talib.PLUS_DI(high, low, close, 14), 1e-4, SETTLED)
    _same(adx["di_minus"], talib.MINUS_DI(high, low, close, 14), 1e-4, SETTLED)
    fast_k, _ = talib.STOCHRSI(close, 14, 14, 1, 0)
    _same(_run(frame, "stochrsi", period=14, stoch_period=14)["stochrsi"], fast_k, 1e-3, SETTLED)
    keltner = _run(frame, "keltner", period=20, mult=2.0, atr_period=10)
    ema, atr = talib.EMA(close, 20), talib.ATR(high, low, close, 10)
    _same(keltner["kc_up"], ema + 2 * atr, 1e-6, SETTLED)
    _same(keltner["kc_lo"], ema - 2 * atr, 1e-6, SETTLED)


def test_parabolic_sar_once_both_have_reversed(frame, ohlcv):
    ours = _run(frame, "sar", acceleration=0.02, maximum=0.2)["sar"]
    _same(ours, talib.SAR(ohlcv["high"], ohlcv["low"], 0.02, 0.2), EXACT, SETTLED)


# --- OFFSET ------------------------------------------------------------------


def test_obv_differs_by_the_first_bars_volume(frame, ohlcv):
    ours = _run(frame, "obv")["obv"]
    theirs = talib.OBV(ohlcv["close"], ohlcv["volume"])
    assert (theirs - ours)[1:] == pytest.approx(ohlcv["volume"][0])


# --- TA-Lib follows Wilder's start -------------------------------------------


def test_talib_and_the_wilder_reference_agree_from_the_first_value(frame, ohlcv):
    """Two independent readings of the book -- TA-Lib's C and our plain loops --
    are the same numbers from the first bar, which is what makes the reference a
    fair judge of the engine's start."""
    high, low, close = ohlcv["high"], ohlcv["low"], ohlcv["close"]
    bars = list(zip(high.tolist(), low.tolist(), close.tolist()))

    def column(values):
        return np.array([np.nan if v is None else v for v in values])

    _same(column(wilder.rsi(close.tolist(), 14)), talib.RSI(close, 14), EXACT)
    book = wilder.directional(bars, 14)
    _same(column(book["di_plus"]), talib.PLUS_DI(high, low, close, 14), EXACT)
    _same(column(book["di_minus"]), talib.MINUS_DI(high, low, close, 14), EXACT)
    _same(column(book["adx"]), talib.ADX(high, low, close, 14), EXACT)
