# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the options family (mocked HTTP)."""

import pathlib
from datetime import date

import pytest
from openbb_core.provider.standard_models.options_chains import OptionsChainsData
from openbb_core.provider.standard_models.options_snapshots import OptionsSnapshotsData
from openbb_core.provider.standard_models.options_unusual import OptionsUnusualData

from openbq_massive import massive_provider
from openbq_massive.models.options import (
    MassiveOptionsChainsFetcher,
    MassiveOptionsSnapshotsFetcher,
    MassiveOptionsUnusualFetcher,
)
from tests.conftest import run_async

CHAIN = {"results": [
    {"break_even_price": 151.2, "day": {"change": 4.5, "change_percent": 6.76, "close": 120.73, "high": 120.81,
                                        "low": 118.9, "open": 119.32, "previous_close": 119.12, "volume": 868},
     "details": {"contract_type": "call", "expiration_date": "2022-01-21", "shares_per_contract": 100,
                 "strike_price": 150, "ticker": "O:AAPL220121C00150000"},
     "greeks": {"delta": 1, "gamma": 0, "theta": 0.00229, "vega": 0.1}, "implied_volatility": 5,
     "last_quote": {"ask": 120.3, "ask_size": 4, "bid": 120.28, "bid_size": 8, "midpoint": 120.29,
                    "last_updated": 1605195918507251700},
     "last_trade": {"price": 0.05, "size": 2, "sip_timestamp": 1675280958783136800},
     "open_interest": 1543, "underlying_asset": {"price": 147, "ticker": "AAPL"}},
    {"details": {"contract_type": "put", "expiration_date": "2022-01-21", "strike_price": 140,
                 "ticker": "O:AAPL220121P00140000"}, "open_interest": 7, "underlying_asset": {"ticker": "AAPL"}},
]}
UNUSUAL = {"results": [
    {"conditions": [227], "exchange": 316, "flags": ["block_premium"], "price": 15.25, "root": "SPY",
     "sequence_number": 1, "sip_timestamp": 1761751432123456800, "size": 120,
     "ticker": "O:SPY260123C00687000", "underlying_ticker": "SPY"},
    {"conditions": [219], "exchange": 304, "flags": ["iso"], "price": 1.0, "root": "SPYG", "sequence_number": 2,
     "sip_timestamp": 1761751432123456801, "size": 5, "ticker": "O:SPYG260123C00100000", "underlying_ticker": "SPYG"},
]}
CONTRACT = {"contract_type": "call", "expiration_date": "2021-11-19", "strike_price": 85,
            "ticker": "O:AAPL211119C00085000", "underlying_ticker": "AAPL", "shares_per_contract": 100}


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_chains_columnar_and_standard(mock_http, massive_credentials):
    calls = mock_http(CHAIN)
    r = _run(MassiveOptionsChainsFetcher, {"symbol": "aapl"}, massive_credentials)
    assert isinstance(r, OptionsChainsData)
    assert calls[0]["url"].endswith("/v3/snapshot/options/AAPL") and calls[0]["params"]["limit"] == 250
    assert r.contract_symbol == ["O:AAPL220121C00150000", "O:AAPL220121P00140000"]
    assert r.expiration == [date(2022, 1, 21)] * 2
    assert r.strike == [150, 140] and r.option_type == ["call", "put"]
    assert r.underlying_price == [147, None] and r.volume == [868, None]
    assert r.change_percent == [pytest.approx(0.0676), None]
    assert r.bid == [120.28, None] and r.delta == [1, None] and r.open_interest == [1543, 7]
    assert r.last_trade_time[0].year == 2023 and r.bid_time[0].year == 2020
    assert len(r.model_dump()) == 2  # serialises to row records


def test_unusual_fills_contract_symbol_and_filters_underlying(mock_http, massive_credentials):
    calls = mock_http(UNUSUAL)
    rows = _run(MassiveOptionsUnusualFetcher, {"symbol": "spy"}, massive_credentials)
    assert calls[0]["url"].endswith("/options/v1/unusual-trades")
    assert calls[0]["params"]["ticker.gte"] == "O:SPY" and calls[0]["params"]["ticker.lt"] == "O:SPZ"
    assert [type(x).__mro__[1] for x in rows] == [OptionsUnusualData]
    assert rows[0].contract_symbol == "O:SPY260123C00687000" and rows[0].underlying_symbol == "SPY"
    assert rows[0].size == 120 and rows[0].flags == ["block_premium"] and rows[0].timestamp.year == 2025


def test_unusual_no_symbol_returns_all(mock_http, massive_credentials):
    calls = mock_http(UNUSUAL)
    assert len(_run(MassiveOptionsUnusualFetcher, {}, massive_credentials)) == 2
    assert "ticker.gte" not in calls[0]["params"]


def test_snapshots_list_fills_required_with_null_prices(mock_http, massive_credentials):
    calls = mock_http({"results": [CONTRACT]})
    r = _run(MassiveOptionsSnapshotsFetcher, {"underlying_symbol": "AAPL"}, massive_credentials)
    assert isinstance(r, OptionsSnapshotsData)
    assert calls[0]["url"].endswith("/v3/reference/options/contracts")
    assert calls[0]["params"]["underlying_ticker"] == "AAPL"
    assert (r.underlying_symbol, r.contract_symbol, r.strike, r.option_type) == (
        ["AAPL"], ["O:AAPL211119C00085000"], [85], ["call"])
    assert r.expiration == [date(2021, 11, 19)] and r.dte[0] < 0
    assert r.last_price == [None] and r.volume == [None] and r.close == [None]


def test_snapshots_overview_path(mock_http, massive_credentials):
    calls = mock_http({"results": CONTRACT})
    r = _run(MassiveOptionsSnapshotsFetcher, {"options_ticker": "o:aapl211119c00085000"}, massive_credentials)
    assert calls[0]["url"].endswith("/v3/reference/options/contracts/O:AAPL211119C00085000")
    assert r.contract_symbol == ["O:AAPL211119C00085000"]


@pytest.mark.parametrize("fetcher", [MassiveOptionsChainsFetcher, MassiveOptionsUnusualFetcher,
                                     MassiveOptionsSnapshotsFetcher])
def test_doc_endpoints_and_registration(fetcher):
    known = set(pathlib.Path("tests/fixtures/massive_docs_endpoints.txt").read_text().split())
    assert fetcher.doc_endpoints and set(fetcher.doc_endpoints) <= known
    assert fetcher in massive_provider.fetcher_dict.values()


def test_registered_keys():
    d = massive_provider.fetcher_dict
    assert (d["OptionsChains"], d["OptionsUnusual"], d["OptionsSnapshots"]) == (
        MassiveOptionsChainsFetcher, MassiveOptionsUnusualFetcher, MassiveOptionsSnapshotsFetcher)
