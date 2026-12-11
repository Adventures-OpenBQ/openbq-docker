# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the bars family (historical OHLCV + Massive-specific aggregates)."""

from datetime import date, datetime, timezone

import pytest
from openbb_core.app.model.abstract.error import OpenBBError

from openbq_massive.models._bars import (
    interval_to_mult_timespan,
    qualify_crypto,
    qualify_equity,
    qualify_forex,
    qualify_index,
    strip_prefix,
)
from openbq_massive.models.aggregates_extra import (
    MassiveDailyMarketSummaryFetcher,
    MassiveDailyTickerSummaryFetcher,
    MassivePreviousDayBarFetcher,
)
from openbq_massive.models.crypto_historical import MassiveCryptoHistoricalFetcher
from openbq_massive.models.currency_historical import MassiveCurrencyHistoricalFetcher
from openbq_massive.models.equity_historical import MassiveEquityHistoricalFetcher
from openbq_massive.models.futures_historical import MassiveFuturesHistoricalFetcher
from openbq_massive.models.index_historical import MassiveIndexHistoricalFetcher
from tests.conftest import run_async


def _ms(*args):
    return int(datetime(*args, tzinfo=timezone.utc).timestamp() * 1000)


def _payload(*ts):
    return {
        "results": [
            {"t": t, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 100, "vw": 1.2, "n": 7}
            for t in ts
        ]
    }


def _run(fetcher, creds, **params):
    q = fetcher.transform_query(params)
    raw = run_async(fetcher.aextract_data, q, creds)
    return fetcher.transform_data(q, raw)


def test_equity_daily_bar_stamped_session_date(mock_http, massive_credentials):
    # Both stamps Massive has used for a daily bar: midnight New York (05:00 UTC), and
    # 02:00 UTC of the session date (seen live from 2026-12-07), which is the evening before in New York.
    mock_http(_payload(_ms(2024, 1, 2, 5), _ms(2024, 1, 3, 2)))
    rows = _run(MassiveEquityHistoricalFetcher, massive_credentials, symbol="AAPL", interval="1d")
    assert rows[0].date.isoformat() == "2024-01-02"
    assert rows[1].date.isoformat() == "2024-01-03"
    assert (rows[0].open, rows[0].high, rows[0].low, rows[0].close) == (1.0, 2.0, 0.5, 1.5)
    assert rows[0].volume == 100 and rows[0].vwap == 1.2


def test_equity_requests_adjusted_asc_bearer(mock_http, massive_credentials):
    calls = mock_http(_payload(_ms(2024, 1, 3, 21)))
    _run(
        MassiveEquityHistoricalFetcher,
        massive_credentials,
        symbol="AAPL",
        interval="5m",
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
    )
    url = calls[0]["url"]
    assert url.endswith("/v2/aggs/ticker/AAPL/range/5/minute/2024-01-01/2024-01-31")
    assert calls[0]["params"]["adjusted"] == "true"
    assert calls[0]["params"]["sort"] == "asc"
    assert "PLACEHOLDER" not in str(calls[0]["params"])


def test_intraday_bar_is_tz_aware_utc(mock_http, massive_credentials):
    mock_http(_payload(_ms(2024, 1, 2, 14, 30)))
    rows = _run(MassiveEquityHistoricalFetcher, massive_credentials, symbol="AAPL", interval="1m")
    assert rows[0].date == datetime(2024, 1, 2, 14, 30, tzinfo=timezone.utc)


def test_caret_symbol_prefixed_index_on_equity_route(mock_http, massive_credentials):
    calls = mock_http(_payload(_ms(2024, 1, 3, 21)))
    _run(MassiveEquityHistoricalFetcher, massive_credentials, symbol="^GSPC")
    assert "/ticker/I:GSPC/range/" in calls[0]["url"]


def test_crypto_and_forex_prefixes(mock_http, massive_credentials):
    calls = mock_http(_payload(_ms(2024, 1, 3, 21)))
    _run(MassiveCryptoHistoricalFetcher, massive_credentials, symbol="BTC-USD")
    _run(MassiveCurrencyHistoricalFetcher, massive_credentials, symbol="EURUSD")
    _run(MassiveIndexHistoricalFetcher, massive_credentials, symbol="^GSPC")
    assert "/ticker/X:BTCUSD/range/" in calls[0]["url"]
    assert "/ticker/C:EURUSD/range/" in calls[1]["url"]
    assert "/ticker/I:GSPC/range/" in calls[2]["url"]


def test_crypto_daily_bar_uses_utc_date(mock_http, massive_credentials):
    mock_http(_payload(_ms(2024, 1, 3, 2)))
    rows = _run(MassiveCryptoHistoricalFetcher, massive_credentials, symbol="BTC-USD")
    assert rows[0].date.isoformat() == "2024-01-03"


def test_forex_and_index_daily_bars_use_utc_date(mock_http, massive_credentials):
    mock_http(_payload(_ms(2024, 1, 3, 2)))
    fx = _run(MassiveCurrencyHistoricalFetcher, massive_credentials, symbol="EURUSD")
    idx = _run(MassiveIndexHistoricalFetcher, massive_credentials, symbol="^GSPC")
    assert fx[0].date.isoformat() == "2024-01-03"
    assert idx[0].date.isoformat() == "2024-01-03"


def test_futures_uses_flat_aggs_path(mock_http, massive_credentials):
    calls = mock_http(
        {
            "results": [
                {
                    "ticker": "ESZ4",
                    "window_start": _ms(2024, 12, 1, 23) * 1_000_000,
                    "session_end_date": "2024-12-02",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 10,
                },
            ]
        }
    )
    rows = _run(MassiveFuturesHistoricalFetcher, massive_credentials, symbol="ESZ4")
    assert calls[0]["url"].endswith("/futures/v1/aggs/ESZ4")
    assert calls[0]["params"]["resolution"] == "1session"
    assert rows[0].date.isoformat() == "2024-12-02"
    assert rows[0].close == 1.5


def test_futures_intraday_uses_window_start_utc(mock_http, massive_credentials):
    mock_http(
        {
            "results": [
                {
                    "window_start": _ms(2024, 12, 2, 14, 30) * 1_000_000,
                    "session_end_date": "2024-12-02",
                    "open": 1,
                    "high": 2,
                    "low": 0.5,
                    "close": 1.5,
                    "volume": 10,
                }
            ]
        }
    )
    rows = _run(MassiveFuturesHistoricalFetcher, massive_credentials, symbol="ESZ4", interval="1m")
    assert rows[0].date == datetime(2024, 12, 2, 14, 30, tzinfo=timezone.utc)


def test_futures_rejects_expiration(massive_credentials):
    q = MassiveFuturesHistoricalFetcher.transform_query({"symbol": "ESZ4", "expiration": "2024-12"})
    with pytest.raises(OpenBBError):
        run_async(MassiveFuturesHistoricalFetcher.aextract_data, q, massive_credentials)


def test_equity_query_accepts_arts_charts_widths():
    from openbq_massive.models.equity_historical import MassiveEquityHistoricalQueryParams

    for width in ("2m", "15m", "30m", "90m"):
        assert MassiveEquityHistoricalQueryParams(symbol="AAPL", interval=width).interval == width
        assert interval_to_mult_timespan(width) == (int(width[:-1]), "minute")


def test_interval_mapping():
    assert interval_to_mult_timespan("5m") == (5, "minute")
    assert interval_to_mult_timespan("1W") == (1, "week")
    assert interval_to_mult_timespan("1M") == (1, "month")
    with pytest.raises(OpenBBError):
        interval_to_mult_timespan("2d")


def test_qualify_and_strip_helpers():
    assert qualify_equity("^GSPC") == "I:GSPC" and qualify_equity("aapl") == "AAPL"
    assert qualify_index("^GSPC") == "I:GSPC" and qualify_index("I:SPX") == "I:SPX"
    assert qualify_crypto("BTC-USD") == "X:BTCUSD" and qualify_crypto("X:ETHUSD") == "X:ETHUSD"
    assert qualify_forex("eur-usd") == "C:EURUSD"
    assert strip_prefix("X:BTCUSD") == "BTC-USD"
    assert strip_prefix("X:ETHBTC") == "ETHBTC"
    assert strip_prefix("I:GSPC") == "^GSPC"
    assert strip_prefix("C:EURUSD") == "EURUSD"
    assert strip_prefix("AAPL") == "AAPL"


def test_previous_day_bar_path(mock_http, massive_credentials):
    calls = mock_http(
        {
            "results": [
                {
                    "T": "AAPL",
                    "t": _ms(2024, 1, 3, 21),
                    "o": 1,
                    "h": 2,
                    "l": 0.5,
                    "c": 1.5,
                    "v": 9,
                    "vw": 1.1,
                    "n": 3,
                }
            ]
        }
    )
    rows = _run(MassivePreviousDayBarFetcher, massive_credentials, symbol="AAPL")
    assert calls[0]["url"].endswith("/v2/aggs/ticker/AAPL/prev")
    assert rows[0].close == 1.5 and rows[0].date.isoformat() == "2024-01-03"


def test_previous_day_bar_rejects_futures():
    q = MassivePreviousDayBarFetcher.transform_query({"symbol": "ESZ4", "market": "futures"})
    with pytest.raises(OpenBBError):
        run_async(MassivePreviousDayBarFetcher.aextract_data, q, {"massive_api_key": "PLACEHOLDER"})


def test_daily_market_summary_paths_and_rejection(mock_http, massive_credentials):
    calls = mock_http(
        {"results": [{"T": "X:BTCUSD", "t": 1, "o": 1, "h": 2, "l": 0.5, "c": 1.5, "v": 9}]}
    )
    for market, frag in (
        ("stocks", "locale/us/market/stocks/2024-01-02"),
        ("fx", "locale/global/market/fx/2024-01-02"),
        ("crypto", "locale/global/market/crypto/2024-01-02"),
    ):
        rows = _run(
            MassiveDailyMarketSummaryFetcher, massive_credentials, market=market, date="2024-01-02"
        )
        assert calls[-1]["url"].endswith("/v2/aggs/grouped/" + frag)
        assert rows[0].date.isoformat() == "2024-01-02" and rows[0].symbol == "X:BTCUSD"
    for market in ("indices", "options", "futures"):
        q = MassiveDailyMarketSummaryFetcher.transform_query(
            {"market": market, "date": "2024-01-02"}
        )
        with pytest.raises(OpenBBError):
            run_async(MassiveDailyMarketSummaryFetcher.aextract_data, q, massive_credentials)


def test_daily_ticker_summary_paths(mock_http, massive_credentials):
    calls = mock_http(
        {
            "symbol": "AAPL",
            "from": "2024-01-02",
            "open": 1,
            "high": 2,
            "low": 0.5,
            "close": 1.5,
            "volume": 9,
            "preMarket": 1.1,
            "afterHours": 1.6,
        }
    )
    rows = _run(
        MassiveDailyTickerSummaryFetcher,
        massive_credentials,
        symbol="AAPL",
        market="stocks",
        date="2024-01-02",
    )
    assert calls[0]["url"].endswith("/v1/open-close/AAPL/2024-01-02")
    assert rows[0].pre_market == 1.1 and rows[0].after_hours == 1.6 and rows[0].symbol == "AAPL"
    _run(
        MassiveDailyTickerSummaryFetcher,
        massive_credentials,
        symbol="BTC-USD",
        market="crypto",
        date="2024-01-02",
    )
    assert calls[1]["url"].endswith("/v1/open-close/crypto/BTC/USD/2024-01-02")
    _run(
        MassiveDailyTickerSummaryFetcher,
        massive_credentials,
        symbol="^GSPC",
        market="indices",
        date="2024-01-02",
    )
    assert calls[2]["url"].endswith("/v1/open-close/I:GSPC/2024-01-02")


def test_daily_ticker_summary_rejects_forex():
    q = MassiveDailyTickerSummaryFetcher.transform_query(
        {"symbol": "EURUSD", "market": "fx", "date": "2024-01-02"}
    )
    with pytest.raises(OpenBBError):
        run_async(MassiveDailyTickerSummaryFetcher.aextract_data, q, {"massive_api_key": "PLACEHOLDER"})


def test_doc_endpoints_are_valid_paths():
    import pathlib

    valid = set(pathlib.Path("tests/fixtures/massive_docs_endpoints.txt").read_text().split())
    for f in (
        MassiveEquityHistoricalFetcher,
        MassiveCryptoHistoricalFetcher,
        MassiveCurrencyHistoricalFetcher,
        MassiveIndexHistoricalFetcher,
        MassiveFuturesHistoricalFetcher,
        MassivePreviousDayBarFetcher,
        MassiveDailyMarketSummaryFetcher,
        MassiveDailyTickerSummaryFetcher,
    ):
        assert f.doc_endpoints and set(f.doc_endpoints) <= valid, f
