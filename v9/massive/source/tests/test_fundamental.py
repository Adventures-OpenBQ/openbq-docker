# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the fundamentals family (mocked HTTP)."""

import pathlib
from datetime import date

import pytest

from openbq_massive import massive_provider
from openbq_massive.models.fundamental import (
    MassiveBalanceSheetFetcher,
    MassiveCashFlowStatementFetcher,
    MassiveIncomeStatementFetcher,
)
from openbq_massive.models.metrics import MassiveFinancialRatiosFetcher
from openbq_massive.models.ownership_stats import (
    MassiveShareStatisticsFetcher,
    MassiveShortInterestFetcher,
    MassiveShortVolumeFetcher,
)
from tests.conftest import run_async

FETCHERS = [
    MassiveIncomeStatementFetcher,
    MassiveBalanceSheetFetcher,
    MassiveCashFlowStatementFetcher,
    MassiveFinancialRatiosFetcher,
    MassiveShareStatisticsFetcher,
    MassiveShortInterestFetcher,
    MassiveShortVolumeFetcher,
]


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_income_statement(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "tickers": ["AAPL"], "period_end": "2024-09-28", "timeframe": "quarterly",
        "fiscal_year": 2024, "fiscal_quarter": 4, "revenue": 94930000000,
        "net_income_loss_attributable_common_shareholders": 14736000000,
        "diluted_earnings_per_share": 0.97, "filing_date": "2024-11-01",
    }]})  # fmt: skip
    (r,) = _run(MassiveIncomeStatementFetcher, {"symbol": "aapl", "period": "quarter"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/financials/v1/income-statements")
    assert calls[0]["params"]["tickers"] == "AAPL"
    assert calls[0]["params"]["timeframe"] == "quarterly"
    assert (r.period_ending, r.fiscal_period, r.fiscal_year) == (date(2024, 9, 28), "Q4", 2024)
    assert r.revenue == 94930000000


def test_income_statement_annual_and_ttm_periods(mock_http, massive_credentials):
    row = {"tickers": ["AAPL"], "period_end": "2024-09-28", "timeframe": "annual", "fiscal_year": 2024}
    calls = mock_http({"results": [row]})
    (r,) = _run(MassiveIncomeStatementFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["params"]["timeframe"] == "annual" and r.fiscal_period == "FY"
    calls = mock_http({"results": [{**row, "timeframe": "trailing_twelve_months"}]})
    (r,) = _run(MassiveIncomeStatementFetcher, {"symbol": "AAPL", "period": "ttm"}, massive_credentials)
    assert calls[0]["params"]["timeframe"] == "trailing_twelve_months" and r.fiscal_period == "TTM"


def test_balance_sheet_and_no_ttm(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "tickers": ["AAPL"], "period_end": "2024-09-28", "timeframe": "annual", "fiscal_year": 2024,
        "total_assets": 364980000000, "cash_and_equivalents": 29943000000,
    }]})  # fmt: skip
    (r,) = _run(MassiveBalanceSheetFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/financials/v1/balance-sheets")
    assert (r.period_ending, r.total_assets) == (date(2024, 9, 28), 364980000000)
    with pytest.raises(ValueError):  # Massive has no TTM balance sheet
        MassiveBalanceSheetFetcher.transform_query({"symbol": "AAPL", "period": "ttm"})


def test_cash_flow(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "tickers": ["AAPL"], "period_end": "2024-09-28", "timeframe": "annual", "fiscal_year": 2024,
        "net_cash_from_operating_activities": 118254000000,
    }]})  # fmt: skip
    (r,) = _run(MassiveCashFlowStatementFetcher, {"symbol": "AAPL", "limit": 1}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/financials/v1/cash-flow-statements")
    assert r.net_cash_from_operating_activities == 118254000000 and r.fiscal_period == "FY"


def test_ratios(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "ticker": "AAPL", "date": "2025-01-02", "price_to_earnings": 37.1, "return_on_equity": 1.5,
    }]})  # fmt: skip
    (r,) = _run(MassiveFinancialRatiosFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/financials/v1/ratios")
    assert calls[0]["params"]["ticker"] == "AAPL"
    assert (r.symbol, r.period_ending, r.price_to_earnings) == ("AAPL", date(2025, 1, 2), 37.1)


def test_share_statistics_float(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "ticker": "AAPL", "effective_date": "2025-01-02", "free_float": 14800000000, "free_float_percent": 99.5,
    }]})  # fmt: skip
    (r,) = _run(MassiveShareStatisticsFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/vX/float")
    assert (r.symbol, r.date, r.float_shares) == ("AAPL", date(2025, 1, 2), 14800000000)
    assert r.free_float == pytest.approx(0.995)  # standard field is a fraction (frontend multiplies by 100)
    assert r.outstanding_shares is None


def test_short_volume(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "ticker": "AAPL", "date": "2025-01-02", "short_volume": 100, "exempt_volume": 5,
        "total_volume": 400, "short_volume_ratio": 25.0,
    }, {"ticker": "AAPL", "date": "2025-01-03", "short_volume": 5853520.655614, "exempt_volume": 5.4,
        "total_volume": 9799293.70836}]})  # fmt: skip
    r, frac = _run(MassiveShortVolumeFetcher, {"symbol": "aapl"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/v1/short-volume")
    assert calls[0]["params"]["sort"] == "date.desc"
    assert (r.date, r.short_volume, r.short_exempt_volume, r.total_volume) == (date(2025, 1, 2), 100, 5, 400)
    # live API returns fractional share counts
    assert (frac.short_volume, frac.short_exempt_volume, frac.total_volume) == (5853521, 5, 9799294)


def test_short_interest_is_massive_specific(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "ticker": "AAPL", "settlement_date": "2025-01-15", "short_interest": 1000,
        "avg_daily_volume": 500, "days_to_cover": 2.0,
    }]})  # fmt: skip
    (r,) = _run(MassiveShortInterestFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/v1/short-interest")
    assert (r.symbol, r.settlement_date, r.short_interest, r.avg_daily_volume, r.days_to_cover) == (
        "AAPL", date(2025, 1, 15), 1000, 500, 2.0)
    d = massive_provider.fetcher_dict
    assert d["MassiveShortInterest"] is MassiveShortInterestFetcher
    # Deliberate divergence: standard EquityShortInterest needs five fields Massive cannot supply.
    assert "EquityShortInterest" not in d


def test_registration():
    d = massive_provider.fetcher_dict
    for key in ("IncomeStatement", "BalanceSheet", "CashFlowStatement", "FinancialRatios",
                "ShortVolume", "ShareStatistics"):  # fmt: skip
        assert key in d


def test_doc_endpoints_in_fixture():
    known = set(pathlib.Path("tests/fixtures/massive_docs_endpoints.txt").read_text().split())
    for f in FETCHERS:
        assert f.doc_endpoints and set(f.doc_endpoints) <= known, f
