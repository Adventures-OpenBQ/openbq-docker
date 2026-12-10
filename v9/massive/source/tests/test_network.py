# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Live Massive suite: every own fetcher returns data or a 403-class entitlement error.

Skipped unless MASSIVE_API_KEY is set (e.g. under ``op run``). The key is read only from
the environment, passed only as a fetcher credential, and scrubbed from any failure text.
"""

import asyncio
import os
import time
import warnings
from datetime import date, timedelta

import pytest

if not os.environ.get("MASSIVE_API_KEY"):
    pytest.skip("MASSIVE_API_KEY not set; live Massive suite skipped", allow_module_level=True)

from openbb_core.provider.utils.errors import UnauthorizedError  # noqa: E402

from openbq_massive import massive_provider  # noqa: E402

pytestmark = pytest.mark.network

_KEY = os.environ["MASSIVE_API_KEY"]
CREDENTIALS = {"massive_api_key": _KEY}
PAUSE_SECONDS = 0.25

_D = massive_provider.fetcher_dict
# Own fetchers only: skip the `Massive<Std>` aliases of standard keys.
OWN_KEYS = [k for k, v in _D.items() if not (k.startswith("Massive") and _D.get(k[7:]) is v)]

# Routes this key is known not to be entitled to (Global Constraints, ruling R14): the entitlement
# error is expected, but data is also accepted (the plan may have changed) and flagged loudly.
KNOWN_403 = {
    "MassiveEtfAnalytics",
    "OptionsChains",
    "IndexHistorical",
    "IndexSnapshots",
    "MassiveCryptoTrades",
    "MassiveForexLastQuote",
}


def _last_weekday(before: date) -> date:
    d = before - timedelta(days=1)
    while d.weekday() > 4:
        d -= timedelta(days=1)
    return d


_TODAY = date.today()
_DAY = _last_weekday(_TODAY).isoformat()
_END = (_TODAY - timedelta(days=1)).isoformat()
_START = (_TODAY - timedelta(days=12)).isoformat()
_YEAR_AGO = (_TODAY - timedelta(days=365)).isoformat()
_QUARTER_AGO = (_TODAY - timedelta(days=90)).isoformat()
_WIN = {"start_date": _START, "end_date": _END}
_TECH = {"symbol": "AAPL", "limit": 5}
_FILING = {"symbol": "AAPL", "limit": 3}

PARAMS: dict[str, dict] = {
    "EquityHistorical": {"symbol": "AAPL", **_WIN, "interval": "1d"},
    "EtfHistorical": {"symbol": "SPY", **_WIN, "interval": "1d"},
    "CryptoHistorical": {"symbol": "BTC-USD", **_WIN, "interval": "1d"},
    "CurrencyHistorical": {"symbol": "EURUSD", **_WIN, "interval": "1d"},
    "IndexHistorical": {"symbol": "I:SPX", **_WIN, "interval": "1d"},
    "FuturesHistorical": {"symbol": "ESZ6", **_WIN, "interval": "1d"},
    "MassivePreviousDayBar": {"symbol": "AAPL"},
    "MassiveDailyMarketSummary": {"date": _DAY},
    "MassiveDailyTickerSummary": {"symbol": "AAPL", "date": _DAY},
    "EquityQuote": {"symbol": "AAPL"},
    "MarketSnapshots": {"symbol": "AAPL,MSFT"},
    "MarketMovers": {},
    "EquityNBBO": {"symbol": "AAPL", "date": _DAY, "limit": 3},
    "MassiveTrades": {"symbol": "AAPL", "date": _DAY, "limit": 3},
    "MassiveLastTrade": {"symbol": "AAPL"},
    "MassiveCryptoSnapshot": {"symbol": "BTC-USD"},
    "EquityInfo": {"symbol": "AAPL"},
    "EquitySearch": {"query": "apple"},
    "EquityPeers": {"symbol": "AAPL"},
    "CurrencyPairs": {"query": "EUR"},
    "CurrencySnapshots": {},
    "CryptoSearch": {"query": "BTC"},
    "AvailableIndices": {},
    "IndexSearch": {"query": "S&P"},
    "IndexSnapshots": {"region": "us"},
    "MassiveTickerTypes": {},
    "MassiveTickerEvents": {"symbol": "AAPL"},
    "MassiveMarketStatus": {},
    "MassiveMarketHolidays": {},
    "MassiveExchanges": {},
    "MassiveConditionCodes": {},
    "IncomeStatement": {"symbol": "AAPL", "limit": 3, "period": "annual"},
    "BalanceSheet": {"symbol": "AAPL", "limit": 3, "period": "annual"},
    "CashFlowStatement": {"symbol": "AAPL", "limit": 3, "period": "annual"},
    "FinancialRatios": {"symbol": "AAPL", "limit": 3},
    "ShortVolume": {"symbol": "AAPL", "limit": 3},
    "ShareStatistics": {"symbol": "AAPL"},
    "MassiveShortInterest": {"symbol": "AAPL", "limit": 3},
    "HistoricalDividends": {"symbol": "AAPL", "start_date": _YEAR_AGO, "end_date": _END},
    "CalendarDividend": {"start_date": _START, "end_date": _END},
    "HistoricalSplits": {"symbol": "AAPL"},
    "CalendarSplits": {"start_date": _YEAR_AGO, "end_date": _END},
    "CalendarIpo": {"start_date": _QUARTER_AGO, "end_date": _END, "limit": 3},
    "MassiveReferenceDividends": {"symbol": "AAPL", "start_date": _YEAR_AGO, "end_date": _END},
    "MassiveReferenceSplits": {"symbol": "AAPL"},
    "CompanyNews": {"symbol": "AAPL", "limit": 3},
    "CompanyFilings": {"symbol": "AAPL"},
    "InsiderTrading": {"symbol": "AAPL", "limit": 3},
    "Form13FHR": {"symbol": "0001067983", "limit": 3},  # manager CIK (Berkshire)
    "MassiveTenKSections": _FILING,
    "MassiveEightKText": _FILING,
    "MassiveEightKDisclosures": _FILING,
    "MassiveRiskFactors": _FILING,
    "MassiveRiskCategories": {"limit": 3},
    "MassiveDisclosureCategories": {"limit": 3},
    "MassiveForm3": _FILING,
    "MassiveInsiderHoldings": _FILING,
    "MassiveInsiderActivity": _FILING,
    "EtfHoldings": {"symbol": "SPY"},
    "EtfInfo": {"symbol": "SPY"},
    "EtfSearch": {"query": "SPY"},
    "MassiveEtfFundFlows": {"symbol": "SPY", "limit": 3},
    "MassiveEtfAnalytics": {"symbol": "SPY", "limit": 3},
    "MassiveEtfTaxonomies": {"symbol": "SPY", "limit": 3},
    "OptionsChains": {"symbol": "SPY"},
    "OptionsUnusual": {"symbol": "AAPL", "limit": 5},
    "OptionsSnapshots": {"underlying_symbol": "AAPL", "limit": 5},
    "FuturesInstruments": {"product_code": "ES", "limit": 3},
    "FuturesInfo": {"product_code": "ES", "limit": 3},
    "MassiveFuturesSchedules": {"product_code": "ES", "limit": 3},
    "MassiveFuturesSnapshot": {"product_code": "ES", "limit": 3},
    "MassiveFuturesTrades": {"symbol": "ESZ6", "session_end_date": _DAY, "limit": 3},
    "MassiveFuturesQuotes": {"symbol": "ESZ6", "session_end_date": _DAY, "limit": 3},
    "MassiveFuturesMarketStatus": {"product_code": "ES", "limit": 3},
    "MassiveFuturesExchanges": {"limit": 3},
    "MassiveCurrencyConversion": {"from_currency": "USD", "to_currency": "EUR", "amount": 100},
    "MassiveCryptoLastTrade": {"from_currency": "BTC", "to_currency": "USD"},
    "MassiveForexLastQuote": {"from_currency": "EUR", "to_currency": "USD"},
    "MassiveSma": _TECH,
    "MassiveEma": _TECH,
    "MassiveRsi": _TECH,
    "MassiveMacd": _TECH,
    "MassiveUnifiedSnapshot": {"symbol": "AAPL", "limit": 3},
    "MassiveCryptoTrades": {"symbol": "BTC-USD", "limit": 3},
}

# key -> (outcome, rows, note); filled by the tests, printed once at module teardown.
OUTCOMES: dict[str, tuple[str, int, str]] = {}


@pytest.fixture(autouse=True)
def _pace(request):
    yield
    futures = "Futures" in request.node.name  # futures endpoints 429 at the default pace
    time.sleep(
        13.0 if futures else PAUSE_SECONDS
    )  # stay under Massive's rate limit; no retry loops


@pytest.fixture(scope="module", autouse=True)
def _summary(request):
    yield
    # Handed to pytest_terminal_summary (tests/conftest.py) so it shows without -s.
    lines = []
    unexpected = [k for k in OWN_KEYS if OUTCOMES.get(k, ("",))[0] == "entitlement-UNEXPECTED"]
    known_data = [
        k for k in OWN_KEYS if OUTCOMES.get(k, ("",))[0] == "data-UNEXPECTED-for-known-403"
    ]
    if unexpected:
        lines.append(f"UNEXPECTED entitlement errors ({len(unexpected)}): {', '.join(unexpected)}")
    if known_data:
        lines.append(f"KNOWN-403 routes returned DATA ({len(known_data)}): {', '.join(known_data)}")
    lines.append("key | outcome | rows | note")
    for key in OWN_KEYS:
        outcome, rows, note = OUTCOMES.get(key, ("NOT-RUN", 0, ""))
        lines.append(f"ROUTE {key} | {outcome} | {rows} | {note[:160]}")
    request.config.live_summary = lines


def _scrub(text: str) -> str:
    return text.replace(_KEY, "***")


def _rows(result) -> int:
    result = getattr(result, "result", result)  # AnnotatedResult wraps the rows
    return len(result) if isinstance(result, list) else 1


def _call(key: str, credentials: dict[str, str], record: bool = True):
    """Run the fetcher; return ('data', rows) or ('entitlement', message)."""
    try:
        result = asyncio.run(_D[key].fetch_data(PARAMS[key], credentials))
    except UnauthorizedError as exc:
        return "entitlement", _scrub(str(exc))
    except Exception as exc:  # noqa: BLE001 - re-raised as a scrubbed failure
        msg = f"{type(exc).__name__}: {_scrub(str(exc))}"
        if record:
            OUTCOMES[key] = ("FAILED", 0, msg.replace("\n", " "))
        pytest.fail(f"{key}: {msg}", pytrace=False)
    return "data", _rows(result)


def test_params_table_covers_every_own_key():
    assert len(OWN_KEYS) == 84
    assert set(PARAMS) == set(OWN_KEYS)


@pytest.mark.parametrize("key", OWN_KEYS)
def test_route(key):
    kind, detail = _call(key, CREDENTIALS)
    if kind == "entitlement":
        expected = key in KNOWN_403
        OUTCOMES[key] = (
            "entitlement-expected" if expected else "entitlement-UNEXPECTED",
            0,
            detail,
        )
        assert detail, f"{key}: UnauthorizedError carried no message"
        return
    if key in KNOWN_403:  # accepted, but loud: the entitlement may have changed
        warnings.warn(f"{key}: known-403 route returned {detail} rows of data", stacklevel=1)
    OUTCOMES[key] = ("data-UNEXPECTED-for-known-403" if key in KNOWN_403 else "data", detail, "")
    assert detail > 0, f"{key}: no rows"


def test_bad_key_is_unauthorized():
    kind, detail = _call("MassivePreviousDayBar", {"massive_api_key": "PLACEHOLDER"}, record=False)
    assert kind == "entitlement" and detail
