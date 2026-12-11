# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Futures reference and cross-asset Massive fetchers (mocked HTTP)."""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from openbb_core.provider.standard_models.futures_info import FuturesInfoData
from openbb_core.provider.standard_models.futures_instruments import FuturesInstrumentsData

from openbq_massive import massive_provider
from openbq_massive.models.conversion import (
    MassiveCryptoLastTradeFetcher,
    MassiveCurrencyConversionFetcher,
    MassiveForexLastQuoteFetcher,
)
from openbq_massive.models.futures import (
    MassiveFuturesExchangesFetcher,
    MassiveFuturesInfoFetcher,
    MassiveFuturesInstrumentsFetcher,
    MassiveFuturesMarketStatusFetcher,
    MassiveFuturesQuotesFetcher,
    MassiveFuturesSchedulesFetcher,
    MassiveFuturesSnapshotFetcher,
    MassiveFuturesTradesFetcher,
)
from tests.conftest import run_async


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_instruments_from_products(mock_http, massive_credentials):
    calls = mock_http({"results": [{"product_code": "ES", "name": "E-mini S&P", "trading_venue": "XCME", "date": "2025-07-07", "last_updated": "2017-01-01T17:06:50-06:00"}]})
    (r,) = _run(MassiveFuturesInstrumentsFetcher, {"product_code": "ES"}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/products")
    assert calls[0]["params"]["product_code"] == "ES"
    assert isinstance(r, FuturesInstrumentsData) and r.product_code == "ES"
    assert r.last_updated.year == 2017  # live API sends a full timestamp


def test_info_symbol_from_ticker(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "ESZ6", "product_code": "ES", "trade_tick_size": 0.25, "active": True}]})
    (r,) = _run(MassiveFuturesInfoFetcher, {"symbol": "esz6"}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/contracts")
    assert calls[0]["params"]["ticker"] == "ESZ6"
    assert isinstance(r, FuturesInfoData) and r.symbol == "ESZ6" and r.trade_tick_size == 0.25


def test_schedules_and_status_and_exchanges(mock_http, massive_credentials):
    calls = mock_http({"results": [{"product_code": "ES", "event": "trading_open", "timestamp": "2025-01-01T23:00:00Z"}]})
    (r,) = _run(MassiveFuturesSchedulesFetcher, {"product_code": "ES"}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/schedules") and r.event == "trading_open"
    calls = mock_http({"results": [{"product_code": "ES", "market_event": "open"}]})
    (r,) = _run(MassiveFuturesMarketStatusFetcher, {}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/market-status") and r.market_event == "open"
    calls = mock_http({"results": [{"acronym": "CME", "mic": "XCME"}]})
    (r,) = _run(MassiveFuturesExchangesFetcher, {}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/exchanges") and r.acronym == "CME"


def test_snapshot(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "CBN5", "product_code": "CB", "session": {"close": 240.0}, "last_trade": {"price": 240.0, "size": 5}}]})
    (r,) = _run(MassiveFuturesSnapshotFetcher, {"symbol": "CBN5"}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/snapshot") and calls[0]["params"]["ticker"] == "CBN5"
    assert r.symbol == "CBN5" and r.session["close"] == 240.0


def test_trades_and_quotes(mock_http, massive_credentials):
    ns = 1746045242858242600
    calls = mock_http({"results": [{"ticker": "GCJ5", "price": 3000.5, "size": 2, "timestamp": ns}]})
    (r,) = _run(MassiveFuturesTradesFetcher, {"symbol": "GCJ5", "limit": 5}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/trades/GCJ5")
    assert "ticker" not in calls[0]["params"] and calls[0]["params"]["limit"] == 5
    assert r.price == 3000.5 and r.timestamp == datetime.fromtimestamp(ns / 1e9, tz=timezone.utc)
    calls = mock_http({"results": [{"ticker": "GCJ5", "bid_price": 1.0, "ask_price": 2.0, "timestamp": ns}]})
    (r,) = _run(MassiveFuturesQuotesFetcher, {"symbol": "GCJ5"}, massive_credentials)
    assert calls[0]["url"].endswith("/futures/v1/quotes/GCJ5") and r.ask_price == 2.0


def test_conversion(mock_http, massive_credentials):
    calls = mock_http({"converted": 73.14, "from": "AUD", "to": "USD", "initialAmount": 100, "symbol": "AUD/USD",
                       "last": {"ask": 1.36, "bid": 1.35, "exchange": 48, "timestamp": 1605555313000}})
    (r,) = _run(MassiveCurrencyConversionFetcher, {"from_currency": "AUD", "to_currency": "USD", "amount": 100}, massive_credentials)
    assert calls[0]["url"].endswith("/v1/conversion/AUD/USD") and calls[0]["params"] == {"amount": 100}
    assert (r.converted, r.initial_amount, r.bid, r.ask) == (73.14, 100, 1.35, 1.36)


def test_crypto_last_trade_and_forex_last_quote(mock_http, massive_credentials):
    calls = mock_http({"symbol": "BTC-USD", "last": {"price": 16835.42, "size": 0.0069, "exchange": 4, "conditions": [1], "timestamp": 1605560885027}})
    (r,) = _run(MassiveCryptoLastTradeFetcher, {"from_currency": "BTC", "to_currency": "USD"}, massive_credentials)
    assert calls[0]["url"].endswith("/v1/last/crypto/BTC/USD") and r.price == 16835.42
    calls = mock_http({"symbol": "AUD/USD", "last": {"ask": 0.731, "bid": 0.7312, "exchange": 48, "timestamp": 1605557756000}})
    (r,) = _run(MassiveForexLastQuoteFetcher, {"from_currency": "AUD", "to_currency": "USD"}, massive_credentials)
    assert calls[0]["url"].endswith("/v1/last_quote/currencies/AUD/USD") and r.ask == 0.731


def test_last_quote_403_is_unauthorized(mock_http, massive_credentials):
    from openbb_core.provider.utils.errors import UnauthorizedError

    mock_http((403, {"error": "not entitled"}))
    with pytest.raises(UnauthorizedError):
        _run(MassiveForexLastQuoteFetcher, {"from_currency": "AUD", "to_currency": "USD"}, massive_credentials)


FETCHERS = {
    "FuturesInstruments": MassiveFuturesInstrumentsFetcher,
    "FuturesInfo": MassiveFuturesInfoFetcher,
    "MassiveFuturesSchedules": MassiveFuturesSchedulesFetcher,
    "MassiveFuturesSnapshot": MassiveFuturesSnapshotFetcher,
    "MassiveFuturesTrades": MassiveFuturesTradesFetcher,
    "MassiveFuturesQuotes": MassiveFuturesQuotesFetcher,
    "MassiveFuturesMarketStatus": MassiveFuturesMarketStatusFetcher,
    "MassiveFuturesExchanges": MassiveFuturesExchangesFetcher,
    "MassiveCurrencyConversion": MassiveCurrencyConversionFetcher,
    "MassiveCryptoLastTrade": MassiveCryptoLastTradeFetcher,
    "MassiveForexLastQuote": MassiveForexLastQuoteFetcher,
}


def test_registered_and_doc_endpoints_in_fixture():
    known = set((Path(__file__).parent / "fixtures" / "massive_docs_endpoints.txt").read_text().split())
    for key, f in FETCHERS.items():
        assert massive_provider.fetcher_dict[key] is f
        assert f.doc_endpoints and set(f.doc_endpoints) <= known
    covered = {p for f in FETCHERS.values() for p in f.doc_endpoints}
    assert {"rest/futures/products", "rest/futures/contracts", "rest/futures/schedules",
            "rest/futures/snapshots/contracts-snapshot", "rest/futures/trades-quotes/trades",
            "rest/futures/trades-quotes/quotes", "rest/futures/market-operations/market-status",
            "rest/futures/market-operations/exchanges", "rest/forex/currency-conversion",
            "rest/crypto/trades/last-trade", "rest/forex/quotes/last-quote"} <= covered
