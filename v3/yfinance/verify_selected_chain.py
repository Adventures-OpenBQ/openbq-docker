# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Retain whole-chain coverage on the explicitly selected Danglewood route."""
import asyncio
from collections import namedtuple
from datetime import datetime, timedelta
from importlib import metadata
from zoneinfo import ZoneInfo

import pandas as pd
import yfinance as yf
from fastapi.testclient import TestClient
from openbb_core.api.rest_api import app
from openbb_yfinance.models.options_chains import YFinanceOptionsChainsFetcher

today = datetime.now(ZoneInfo("America/New_York")).date()
expirations = tuple((today + timedelta(days=n)).isoformat() for n in (15, 50))
seen = []
ChainResult = namedtuple("ChainResult", "calls puts underlying")


class WholeChain:
    options = expirations

    def option_chain(self, expiration, tz=None):
        seen.append(expiration)

        def frame(kind):
            return pd.DataFrame([{
                "contractSymbol": kind + expiration, "strike": 100.,
                "lastTradeDate": pd.Timestamp("2025-01-02", tz="UTC"),
                "lastPrice": 2.5, "bid": 2.4, "ask": 2.6, "change": .1,
                "percentChange": 5., "volume": 10, "openInterest": 20,
                "impliedVolatility": .25, "inTheMoney": False,
                "contractSize": "REGULAR", "currency": "USD",
            }])

        return ChainResult(frame("C"), frame("P"), {
            "regularMarketPrice": 101., "exchangeTimezoneName": "America/New_York",
        })


yf.Ticker = lambda symbol: WholeChain()
try:
    metadata.version("openbb-derivatives")
    prefix = "/api/v1"
except metadata.PackageNotFoundError:
    prefix = "/api/v1/yfinance"
# Independently retain the standard columnar fetcher's whole-chain contract.
result = asyncio.run(YFinanceOptionsChainsFetcher.fetch_data({"symbol": "AAPL"}, {}))
chains = {field: getattr(result.result, field) for field in (
    "strike", "expiration", "option_type", "dte", "underlying_price", "implied_volatility"
)}
# OptionsChainsData may serialize as rows: assert model fields directly.
chains["expiration"] = [str(value) for value in chains["expiration"]]
assert len(chains["strike"]) == 4, chains
assert set(chains["expiration"]) == set(expirations), chains
assert sorted(chains["option_type"]) == ["call", "call", "put", "put"], chains
assert set(chains["dte"]) == {15, 50}, chains
assert set(chains["underlying_price"]) == {101.}, chains
assert set(chains["implied_volatility"]) == {.25}, chains

# The standalone analytics route intentionally returns rows; the installed
# derivatives extension uses the standard model with its row serializer.
response = TestClient(app).get(prefix + "/derivatives/options/chains",
                                   params={"symbol": "AAPL", "provider": "yfinance"})
assert response.status_code == 200, response.text
actual = response.json()["results"]
assert isinstance(actual, list) and len(actual) == 4, actual
assert {datetime.fromisoformat(row["expiration"]).date().isoformat()
        for row in actual} == set(expirations), actual
assert sorted(row["option_type"] for row in actual) == ["call", "call", "put", "put"], actual
assert {row["dte"] for row in actual} == {15, 50}, actual
assert {row["underlying_price"] for row in actual} == {101.}, actual
assert {row["implied_volatility"] for row in actual} == {.25}, actual
assert set(seen) == set(expirations), seen
print("PASS: selected chains route covers both expirations/calls/puts, underlying and decimal IV; current-date DTE")
