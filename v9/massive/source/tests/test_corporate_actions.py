# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the dividends, splits and IPO calendar fetchers (mocked HTTP)."""

from datetime import date
from pathlib import Path


from openbq_massive import massive_provider
from openbq_massive.models.calendar import (
    MassiveCalendarDividendFetcher,
    MassiveCalendarIpoFetcher,
    MassiveCalendarSplitsFetcher,
)
from openbq_massive.models.corporate_actions import (
    MassiveHistoricalDividendsFetcher,
    MassiveHistoricalSplitsFetcher,
    MassiveReferenceDividendsFetcher,
    MassiveReferenceSplitsFetcher,
)
from tests.conftest import run_async

FETCHERS = {
    "HistoricalDividends": MassiveHistoricalDividendsFetcher,
    "CalendarDividend": MassiveCalendarDividendFetcher,
    "HistoricalSplits": MassiveHistoricalSplitsFetcher,
    "CalendarSplits": MassiveCalendarSplitsFetcher,
    "CalendarIpo": MassiveCalendarIpoFetcher,
    "MassiveReferenceDividends": MassiveReferenceDividendsFetcher,
    "MassiveReferenceSplits": MassiveReferenceSplitsFetcher,
}
DIV = {"ticker": "AAPL", "ex_dividend_date": "2025-02-10", "cash_amount": 0.25,
       "pay_date": "2025-02-13", "record_date": "2025-02-10",
       "declaration_date": "2025-01-30", "currency": "USD", "frequency": 4,
       "id": "x", "dividend_type": "CD", "distribution_type": "recurring",
       "split_adjusted_cash_amount": 0.25, "historical_adjustment_factor": 0.99}  # fmt: skip
SPLIT = {"ticker": "AAPL", "execution_date": "2020-08-31", "split_from": 1,
         "split_to": 4, "id": "y", "adjustment_type": "forward_split",
         "historical_adjustment_factor": 0.25}  # fmt: skip


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_historical_dividends(mock_http, massive_credentials):
    calls = mock_http({"results": [DIV]})
    (r,) = _run(MassiveHistoricalDividendsFetcher, {"symbol": "aapl", "start_date": date(2025, 1, 1)}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/v1/dividends")
    assert calls[0]["params"]["ticker"] == "AAPL"
    assert calls[0]["params"]["ex_dividend_date.gte"] == "2025-01-01"
    assert (r.symbol, r.ex_dividend_date, r.amount) == ("AAPL", date(2025, 2, 10), 0.25)


def test_calendar_dividend_defaults_to_upcoming(mock_http, massive_credentials):
    calls = mock_http({"results": [DIV]})
    (r,) = _run(MassiveCalendarDividendFetcher, {}, massive_credentials)
    assert calls[0]["params"]["ex_dividend_date.gte"] == date.today().isoformat()
    assert "ticker" not in calls[0]["params"]
    assert (r.symbol, r.amount, r.payment_date, r.declaration_date, r.record_date) == (
        "AAPL", 0.25, date(2025, 2, 13), date(2025, 1, 30), date(2025, 2, 10))


def test_historical_splits(mock_http, massive_credentials):
    calls = mock_http({"results": [SPLIT]})
    (r,) = _run(MassiveHistoricalSplitsFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/v1/splits")
    assert (r.date, r.numerator, r.denominator, r.split_ratio) == (date(2020, 8, 31), 4, 1, "4:1")


def test_calendar_splits(mock_http, massive_credentials):
    calls = mock_http({"results": [SPLIT]})
    (r,) = _run(MassiveCalendarSplitsFetcher, {"end_date": date(2030, 1, 1)}, massive_credentials)
    assert calls[0]["params"]["execution_date.gte"] == date.today().isoformat()
    assert calls[0]["params"]["execution_date.lte"] == "2030-01-01"
    assert (r.symbol, r.date, r.numerator, r.denominator) == ("AAPL", date(2020, 8, 31), 4, 1)


def test_calendar_ipo(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "NEWCO", "listing_date": "2026-03-01", "ipo_status": "pending"}]})
    (r,) = _run(MassiveCalendarIpoFetcher, {"symbol": "newco", "start_date": date(2026, 1, 1)}, massive_credentials)
    assert calls[0]["url"].endswith("/vX/reference/ipos")
    assert calls[0]["params"]["ticker"] == "NEWCO"
    assert calls[0]["params"]["listing_date.gte"] == "2026-01-01"
    assert (r.symbol, r.ipo_date) == ("NEWCO", date(2026, 3, 1))


def test_reference_dividends_keep_dividend_type(mock_http, massive_credentials):
    calls = mock_http({"results": [DIV]})
    (r,) = _run(MassiveReferenceDividendsFetcher, {"symbol": "AAPL", "dividend_type": "CD"}, massive_credentials)
    assert calls[0]["url"].endswith("/v3/reference/dividends")
    assert calls[0]["params"]["dividend_type"] == "CD"
    assert (r.ex_dividend_date, r.amount, r.dividend_type, r.frequency) == (date(2025, 2, 10), 0.25, "CD", 4)


def test_reference_splits(mock_http, massive_credentials):
    calls = mock_http({"results": [SPLIT]})
    (r,) = _run(MassiveReferenceSplitsFetcher, {"symbol": "AAPL", "reverse_split": False}, massive_credentials)
    assert calls[0]["url"].endswith("/v3/reference/splits")
    assert calls[0]["params"]["reverse_split"] == "false"
    assert (r.date, r.split_ratio) == (date(2020, 8, 31), "4:1")


def test_registered_and_doc_endpoints_in_fixture():
    known = set((Path(__file__).parent / "fixtures" / "massive_docs_endpoints.txt").read_text().split())
    for key, f in FETCHERS.items():
        assert massive_provider.fetcher_dict[key] is f
        assert f.doc_endpoints and set(f.doc_endpoints) <= known
    covered = {p for f in FETCHERS.values() for p in f.doc_endpoints}
    assert {f"rest/stocks/corporate-actions/{n}" for n in
            ("dividends", "splits", "ipos", "reference-dividends", "reference-splits")} <= covered


def test_calendar_ipo_defaults_to_today(mock_http, massive_credentials):
    calls = mock_http({"results": [{"ticker": "NEWCO", "listing_date": "2026-03-01"}]})
    _run(MassiveCalendarIpoFetcher, {}, massive_credentials)
    assert calls[0]["params"]["listing_date.gte"] == date.today().isoformat()
