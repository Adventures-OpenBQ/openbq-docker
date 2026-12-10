# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the reference, search, index and market-operations family (mocked HTTP)."""

from datetime import date

import pytest

from openbq_massive import massive_provider
from openbq_massive.models.crypto_search import MassiveCryptoSearchFetcher
from openbq_massive.models.currency import (
    MassiveCurrencyPairsFetcher,
    MassiveCurrencySnapshotsFetcher,
)
from openbq_massive.models.index import (
    MassiveAvailableIndicesFetcher,
    MassiveIndexSearchFetcher,
    MassiveIndexSnapshotsFetcher,
)
from openbq_massive.models.market_operations import (
    MassiveConditionCodesFetcher,
    MassiveExchangesFetcher,
    MassiveMarketHolidaysFetcher,
    MassiveMarketStatusFetcher,
)
from openbq_massive.models.reference import (
    MassiveEquityInfoFetcher,
    MassiveEquityPeersFetcher,
    MassiveEquitySearchFetcher,
    MassiveTickerEventsFetcher,
    MassiveTickerTypesFetcher,
)
from tests.conftest import run_async


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_equity_info_fills_symbol_and_name(mock_http, massive_credentials):
    calls = mock_http({"results": {
        "ticker": "AAPL", "name": "Apple Inc.", "cik": "0000320193", "sic_code": "3571",
        "primary_exchange": "XNAS", "homepage_url": "https://www.apple.com",
        "total_employees": 154000, "phone_number": "(408) 996-1010",
        "list_date": "1980-12-12", "description": "Apple designs.",
        "address": {"address1": "One Apple Park Way", "city": "Cupertino",
                    "postal_code": "95014", "state": "CA"},
    }})  # fmt: skip
    r = _run(MassiveEquityInfoFetcher, {"symbol": "aapl"}, massive_credentials)
    assert calls[0]["url"].endswith("/v3/reference/tickers/AAPL")
    assert (r.symbol, r.name, r.cik, r.sic, r.employees) == ("AAPL", "Apple Inc.", "0000320193", 3571, 154000)
    assert (r.hq_address_city, r.hq_state, r.stock_exchange) == ("Cupertino", "CA", "XNAS")


def test_equity_search_by_name_and_symbol(mock_http, massive_credentials):
    rows = {"results": [{"ticker": "AAPL", "name": "Apple Inc."}]}
    calls = mock_http(rows)
    (r,) = _run(MassiveEquitySearchFetcher, {"query": "apple"}, massive_credentials)
    assert (r.symbol, r.name) == ("AAPL", "Apple Inc.")
    assert calls[0]["params"]["search"] == "apple" and calls[0]["params"]["market"] == "stocks"
    calls = mock_http(rows)
    _run(MassiveEquitySearchFetcher, {"query": "aapl", "is_symbol": True}, massive_credentials)
    assert calls[0]["params"]["ticker"] == "AAPL" and "search" not in calls[0]["params"]


def test_equity_peers(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "MSFT"}, {"ticker": "GOOGL"}], "ticker": "AAPL"})
    out = _run(MassiveEquityPeersFetcher, {"symbol": "aapl"}, massive_credentials)
    assert [p.symbol for p in out] == ["MSFT", "GOOGL"]
    assert calls[0]["url"].endswith("/v1/related-companies/AAPL")


def test_currency_pairs_crypto_indices_lists(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "C:EURUSD", "name": "Euro - United States Dollar"}]})
    (p,) = _run(MassiveCurrencyPairsFetcher, {"query": "eur"}, massive_credentials)
    assert (p.symbol, p.name) == ("EURUSD", "Euro - United States Dollar")
    assert calls[0]["params"]["market"] == "fx" and calls[0]["params"]["search"] == "eur"

    calls = mock_http({"results": [{"ticker": "X:BTCUSD", "name": "Bitcoin - United States Dollar"}]})
    (c,) = _run(MassiveCryptoSearchFetcher, {}, massive_credentials)
    assert c.symbol == "BTC-USD" and calls[0]["params"]["market"] == "crypto"

    calls = mock_http({"results": [{"ticker": "I:GSPC", "name": "S&P 500", "primary_exchange": "XNAS",
                                    "currency_name": "usd"}]})  # fmt: skip
    (i,) = _run(MassiveAvailableIndicesFetcher, {}, massive_credentials)
    assert (i.symbol, i.name, i.exchange, i.currency) == ("^GSPC", "S&P 500", "XNAS", "usd")
    assert calls[0]["params"]["market"] == "indices"


def test_index_search_same_endpoint(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "I:SPX", "name": "S&P 500 Index"}]})
    (i,) = _run(MassiveIndexSearchFetcher, {"query": "spx", "is_symbol": True}, massive_credentials)
    assert (i.symbol, i.name) == ("^SPX", "S&P 500 Index")
    assert calls[0]["params"]["market"] == "indices" and calls[0]["params"]["ticker"] == "I:SPX"


FX = {"tickers": [
    {"ticker": "C:USDJPY", "day": {"o": 150.0, "h": 152.0, "l": 149.0, "c": 151.0, "v": 10},
     "prevDay": {"c": 150.5}, "lastQuote": {"a": 151.2, "b": 151.0}},
    {"ticker": "C:EURUSD", "day": {"o": 1.0, "h": 1.25, "l": 0.8, "c": 1.25, "v": 5},
     "prevDay": {"c": 1.0}, "lastQuote": {"a": 1.3, "b": 1.2}},
    {"ticker": "C:EURGBP", "day": {"c": 0.85}},
]}  # fmt: skip


def test_currency_snapshots_split_pair_and_invert(mock_http, massive_credentials):
    mock_http(FX)
    out = _run(MassiveCurrencySnapshotsFetcher, {"base": "usd"}, massive_credentials)
    by = {r.counter_currency: r for r in out}
    assert set(by) == {"JPY", "EUR"}  # EURGBP does not involve USD
    assert by["JPY"].base_currency == "USD" and by["JPY"].last_rate == pytest.approx(151.1)
    assert by["EUR"].last_rate == pytest.approx(1 / 1.25)  # EURUSD inverted to USD->EUR
    assert by["EUR"].high == pytest.approx(1 / 0.8) and by["EUR"].volume == 5

    mock_http(FX)
    out = _run(MassiveCurrencySnapshotsFetcher,
               {"base": "usd", "quote_type": "direct", "counter_currencies": "eur"},
               massive_credentials)  # fmt: skip
    assert [r.counter_currency for r in out] == ["EUR"]
    assert out[0].last_rate == pytest.approx(1.25)


def test_index_snapshots_skips_errors(mock_http, massive_credentials):
    calls = mock_http({"results": [
        {"ticker": "I:DJI", "name": "Dow Jones", "value": 3822.39,
         "session": {"change": -50.0, "change_percent": -1.45, "close": 3822.39, "high": 3834.41,
                     "low": 3800.0, "open": 3827.38, "previous_close": 3812.19}},
        {"ticker": "I:NOPE", "error": "NOT_FOUND", "message": "Ticker not found"},
    ]})  # fmt: skip
    (i,) = _run(MassiveIndexSnapshotsFetcher, {}, massive_credentials)
    assert calls[0]["url"].endswith("/v3/snapshot/indices")
    assert (i.symbol, i.price, i.prev_close, i.change) == ("^DJI", 3822.39, 3812.19, -50.0)
    assert i.change_percent == pytest.approx(-0.0145)


def test_ticker_types_and_events(mock_http, massive_credentials):
    calls = mock_http({"results": [{"asset_class": "stocks", "code": "CS",
                                    "description": "Common Stock", "locale": "us"}]})  # fmt: skip
    (t,) = _run(MassiveTickerTypesFetcher, {"asset_class": "stocks"}, massive_credentials)
    assert (t.code, t.asset_class) == ("CS", "stocks") and calls[0]["params"]["asset_class"] == "stocks"

    calls = mock_http({"results": {"name": "Meta Platforms", "events": [
        {"date": "2022-06-09", "type": "ticker_change", "ticker_change": {"ticker": "META"}}]}})  # fmt: skip
    (e,) = _run(MassiveTickerEventsFetcher, {"symbol": "meta"}, massive_credentials)
    assert (e.date, e.type, e.ticker, e.name) == (date(2022, 6, 9), "ticker_change", "META", "Meta Platforms")
    assert "/vX/reference/tickers/META/events" in calls[0]["url"]


def test_market_status_holidays(mock_http, massive_credentials):
    mock_http({"afterHours": True, "earlyHours": False, "market": "extended-hours",
               "serverTime": "2020-11-10T17:37:37-05:00", "currencies": {"crypto": "open", "fx": "open"},
               "exchanges": {"nasdaq": "extended-hours", "nyse": "extended-hours", "otc": "closed"}})  # fmt: skip
    (s,) = _run(MassiveMarketStatusFetcher, {}, massive_credentials)
    assert (s.market, s.after_hours, s.nasdaq, s.crypto, s.fx) == ("extended-hours", True, "extended-hours", "open", "open")
    assert s.server_time.year == 2020

    mock_http([{"date": "2020-11-26", "exchange": "NYSE", "name": "Thanksgiving", "status": "closed"},
               {"date": "2020-11-27", "exchange": "NYSE", "name": "Thanksgiving", "status": "early-close",
                "open": "2020-11-27T14:30:00.000Z", "close": "2020-11-27T18:00:00.000Z"}])  # fmt: skip
    out = _run(MassiveMarketHolidaysFetcher, {}, massive_credentials)
    assert [h.status for h in out] == ["closed", "early-close"] and out[1].close.hour == 18


def test_exchanges_and_conditions(mock_http, massive_credentials):
    calls = mock_http({"results": [{"id": 1, "name": "NYSE American", "mic": "XASE", "type": "exchange",
                                    "asset_class": "stocks", "locale": "us"}]})  # fmt: skip
    (x,) = _run(MassiveExchangesFetcher, {"asset_class": "stocks"}, massive_credentials)
    assert (x.id, x.mic) == (1, "XASE") and calls[0]["params"]["asset_class"] == "stocks"

    calls = mock_http({"results": [{"id": 0, "name": "Regular Sale", "type": "sale_condition",
                                    "asset_class": "stocks", "data_types": ["trade"], "legacy": False}]})  # fmt: skip
    (c,) = _run(MassiveConditionCodesFetcher, {"asset_class": "stocks"}, massive_credentials)
    assert (c.id, c.name, c.data_types) == (0, "Regular Sale", ["trade"])
    assert calls[0]["url"].endswith("/v3/reference/conditions")


def test_registered_and_doc_endpoints():
    from pathlib import Path

    known = set(Path(__file__).parent.joinpath("fixtures/massive_docs_endpoints.txt").read_text().split())
    keys = massive_provider.fetcher_dict
    for k in ("EquityInfo", "EquitySearch", "EquityPeers", "CurrencyPairs", "CurrencySnapshots",
              "CryptoSearch", "AvailableIndices", "IndexSearch", "IndexSnapshots", "MassiveTickerTypes",
              "MassiveTickerEvents", "MassiveMarketStatus", "MassiveMarketHolidays",
              "MassiveExchanges", "MassiveConditionCodes"):  # fmt: skip
        assert k in keys and keys[k].doc_endpoints, k
        assert set(keys[k].doc_endpoints) <= known, k


def test_equity_search_pagination(mock_http, massive_credentials):
    page = lambda t, nxt: {"results": [{"ticker": t, "name": t}], **({"next_url": nxt} if nxt else {})}  # noqa: E731
    calls = mock_http(page("AAA", "https://api.massive.com/v3/reference/tickers?cursor=x"), page("AAB", None))
    out = _run(MassiveEquitySearchFetcher, {"query": "aa"}, massive_credentials)
    assert [r.symbol for r in out] == ["AAA", "AAB"] and len(calls) == 2  # query: all pages
    calls = mock_http(page("AAA", "https://api.massive.com/v3/reference/tickers?cursor=x"), page("AAB", None))
    _run(MassiveEquitySearchFetcher, {}, massive_credentials)
    assert len(calls) == 2  # fewer than 1000 rows so the cap is not hit


def test_index_search_name_fallback(mock_http, massive_credentials):
    mock_http({"results": [{"ticker": "I:GSPC"}]})
    (i,) = _run(MassiveIndexSearchFetcher, {"query": "gspc"}, massive_credentials)
    assert (i.symbol, i.name) == ("^GSPC", "^GSPC")
