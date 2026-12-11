# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the ETF Global family (mocked HTTP)."""

import pathlib
from datetime import date

import pytest

from openbq_massive import massive_provider
from openbq_massive.models.etf import MassiveEtfHoldingsFetcher, MassiveEtfInfoFetcher, MassiveEtfSearchFetcher
from openbq_massive.models.etf_global import (
    MassiveEtfAnalyticsFetcher,
    MassiveEtfFundFlowsFetcher,
    MassiveEtfTaxonomiesFetcher,
)
from tests.conftest import run_async

FETCHERS = [
    MassiveEtfHoldingsFetcher,
    MassiveEtfInfoFetcher,
    MassiveEtfSearchFetcher,
    MassiveEtfFundFlowsFetcher,
    MassiveEtfAnalyticsFetcher,
    MassiveEtfTaxonomiesFetcher,
]
LATEST = {"results": [{"composite_ticker": "SPY", "effective_date": "2025-09-18"}]}
PROFILE = {"composite_ticker": "SPY", "description": "SPDR S&P 500 ETF Trust", "issuer": "State Street",
           "inception_date": "1993-01-22", "effective_date": "2025-09-18", "aum": 6.0e11}  # fmt: skip


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_holdings_resolves_latest_date(mock_http, massive_credentials):
    calls = mock_http(LATEST, {"results": [{
        "composite_ticker": "SPY", "constituent_ticker": "CZR", "constituent_name": "CAESARS",
        "weight": 0.0000958, "shares_held": 2398054, "market_value": 63308625.6, "effective_date": "2025-09-18",
    }]})  # fmt: skip
    (r,) = _run(MassiveEtfHoldingsFetcher, {"symbol": "spy"}, massive_credentials)
    assert (r.symbol, r.name, r.weight) == ("CZR", "CAESARS", 0.0000958)
    assert calls[0]["url"].endswith("/etf-global/v1/constituents")
    assert calls[0]["params"]["composite_ticker"] == "SPY" and calls[0]["params"]["limit"] == 1
    assert calls[0]["params"]["sort"] == "processed_date.desc"  # effective_date is not sortable live
    assert calls[1]["params"]["effective_date"] == "2025-09-18"
    assert "PLACEHOLDER" not in str(calls[1]["params"])


def test_holdings_explicit_date_skips_lookup(mock_http, massive_credentials):
    calls = mock_http({"results": [{"constituent_ticker": "CZR", "weight": 0.1}]})
    _run(MassiveEtfHoldingsFetcher, {"symbol": "SPY", "date": "2025-09-18"}, massive_credentials)
    assert len(calls) == 1 and calls[0]["params"]["effective_date"] == "2025-09-18"


def test_info(mock_http, massive_credentials):
    calls = mock_http(LATEST, {"results": [PROFILE]})
    (r,) = _run(MassiveEtfInfoFetcher, {"symbol": "SPY"}, massive_credentials)
    assert r.symbol == "SPY" and r.name == "SPDR S&P 500 ETF Trust"
    assert r.inception_date == date(1993, 1, 22) and r.issuer == "State Street"
    assert calls[1]["url"].endswith("/etf-global/v1/profiles")


def test_search_filters_latest_snapshot(mock_http, massive_credentials):
    other = {**PROFILE, "composite_ticker": "QQQ", "description": "Invesco QQQ Trust"}
    calls = mock_http(LATEST, {"results": [PROFILE, other]})
    rows = _run(MassiveEtfSearchFetcher, {"query": "invesco"}, massive_credentials)
    assert [r.symbol for r in rows] == ["QQQ"]
    assert calls[1]["params"]["effective_date"] == "2025-09-18"


def test_fund_flows(mock_http, massive_credentials):
    calls = mock_http({"results": [{"composite_ticker": "SPY", "effective_date": "2025-09-18",
                                    "fund_flow": -1.5e9, "nav": 660.1, "shares_outstanding": 9.1e8}]})  # fmt: skip
    (r,) = _run(MassiveEtfFundFlowsFetcher, {"symbol": "spy", "date": "2025-09-18"}, massive_credentials)
    assert (r.symbol, r.date, r.fund_flow) == ("SPY", date(2025, 9, 18), -1.5e9)
    assert calls[0]["url"].endswith("/etf-global/v1/fund-flows")
    assert calls[0]["params"]["composite_ticker"] == "SPY"


def test_analytics_documented_shape(mock_http, massive_credentials):
    mock_http({"results": [{"composite_ticker": "SPY", "effective_date": "2025-09-18",
                            "risk_total_score": 45.2, "quant_grade": "B"}]})  # fmt: skip
    (r,) = _run(MassiveEtfAnalyticsFetcher, {"symbol": "SPY"}, massive_credentials)
    assert (r.symbol, r.risk_total_score, r.quant_grade) == ("SPY", 45.2, "B")


def test_taxonomies(mock_http, massive_credentials):
    mock_http({"results": [{"composite_ticker": "SPY", "effective_date": "2025-09-18",
                            "asset_class": "Equity", "levered_amount": 1.0}]})  # fmt: skip
    (r,) = _run(MassiveEtfTaxonomiesFetcher, {"symbol": "SPY"}, massive_credentials)
    assert (r.symbol, r.asset_class, r.levered_amount) == ("SPY", "Equity", 1.0)


def test_registered():
    d = massive_provider.fetcher_dict
    assert d["EtfHoldings"] is MassiveEtfHoldingsFetcher
    assert d["EtfInfo"] is MassiveEtfInfoFetcher and d["EtfSearch"] is MassiveEtfSearchFetcher
    assert d["MassiveEtfFundFlows"] is MassiveEtfFundFlowsFetcher
    assert d["MassiveEtfAnalytics"] is MassiveEtfAnalyticsFetcher
    assert d["MassiveEtfTaxonomies"] is MassiveEtfTaxonomiesFetcher


@pytest.mark.parametrize("fetcher", FETCHERS)
def test_doc_endpoints_in_fixture(fetcher):
    known = set(pathlib.Path("tests/fixtures/massive_docs_endpoints.txt").read_text().split())
    assert fetcher.doc_endpoints and set(fetcher.doc_endpoints) <= known
