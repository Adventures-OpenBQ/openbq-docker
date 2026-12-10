# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for the news, filings, 13-F, insider and SEC-text fetchers (mocked HTTP)."""

from datetime import date
from pathlib import Path

import pytest
from openbb_core.app.model.abstract.error import OpenBBError

from openbq_massive import massive_provider
from openbq_massive.models.filings import MassiveCompanyFilingsFetcher, MassiveForm13FHRFetcher
from openbq_massive.models.filings_text import (
    MassiveDisclosureCategoriesFetcher,
    MassiveEightKDisclosuresFetcher,
    MassiveEightKTextFetcher,
    MassiveForm3Fetcher,
    MassiveInsiderActivityFetcher,
    MassiveInsiderHoldingsFetcher,
    MassiveRiskCategoriesFetcher,
    MassiveRiskFactorsFetcher,
    MassiveTenKSectionsFetcher,
)
from openbq_massive.models.insider import MassiveInsiderTradingFetcher
from openbq_massive.models.news import MassiveCompanyNewsFetcher
from tests.conftest import run_async

FETCHERS = {
    "CompanyNews": MassiveCompanyNewsFetcher,
    "CompanyFilings": MassiveCompanyFilingsFetcher,
    "InsiderTrading": MassiveInsiderTradingFetcher,
    "Form13FHR": MassiveForm13FHRFetcher,
    "MassiveTenKSections": MassiveTenKSectionsFetcher,
    "MassiveEightKText": MassiveEightKTextFetcher,
    "MassiveEightKDisclosures": MassiveEightKDisclosuresFetcher,
    "MassiveRiskFactors": MassiveRiskFactorsFetcher,
    "MassiveRiskCategories": MassiveRiskCategoriesFetcher,
    "MassiveDisclosureCategories": MassiveDisclosureCategoriesFetcher,
    "MassiveForm3": MassiveForm3Fetcher,
    "MassiveInsiderHoldings": MassiveInsiderHoldingsFetcher,
    "MassiveInsiderActivity": MassiveInsiderActivityFetcher,
}


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


def test_company_news(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "id": "a1", "title": "T", "article_url": "https://x/a", "author": "Me", "description": "D",
        "image_url": "https://x/i.png", "tickers": ["AAPL", "MSFT"], "published_utc": "2025-03-01T12:00:00Z",
        "publisher": {"name": "P"}, "keywords": ["k"], "insights": [{"ticker": "AAPL", "sentiment": "positive"}]}]})  # fmt: skip
    (r,) = _run(MassiveCompanyNewsFetcher, {"symbol": "aapl", "start_date": date(2025, 1, 1), "limit": 5}, massive_credentials)
    assert calls[0]["url"].endswith("/v2/reference/news")
    assert calls[0]["params"]["ticker"] == "AAPL" and calls[0]["params"]["published_utc.gte"] == "2025-01-01"
    assert (r.date.year, r.title, r.url, r.excerpt, r.symbols) == (2025, "T", "https://x/a", "D", "AAPL,MSFT")
    assert r.publisher == {"name": "P"}


def test_company_filings(mock_http, massive_credentials):
    calls = mock_http({"results": [{"accession_number": "0001", "cik": "0000320193", "filing_date": "2025-02-01",
                                    "filing_url": "https://sec/x", "form_type": "10-K", "issuer_name": "Apple", "ticker": "AAPL"}]})  # fmt: skip
    (r,) = _run(MassiveCompanyFilingsFetcher, {"symbol": "aapl,msft"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/vX/index")
    assert calls[0]["params"]["ticker.any_of"] == "AAPL,MSFT"
    assert (r.filing_date, r.report_type, r.report_url, r.symbol) == (date(2025, 2, 1), "10-K", "https://sec/x", "AAPL")


def test_insider_trading_uses_form4(mock_http, massive_credentials):
    calls = mock_http({"results": [{
        "issuer_cik": "0000320193", "filing_date": "2025-02-01", "transaction_date": "2025-01-30",
        "owner_cik": "0001", "owner_name": "Doe J", "officer_title": "CFO", "direct_or_indirect": "D",
        "transaction_code": "S", "transaction_acquired_disposed": "D", "security_title": "Common Stock",
        "shares_owned_following_transaction": 900.0, "transaction_shares": 100.0,
        "transaction_price_per_share": 12.5, "filing_url": "https://sec/4", "transaction_value": 1250.0}]})  # fmt: skip
    (r,) = _run(MassiveInsiderTradingFetcher, {"symbol": "aapl"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/vX/form-4")
    assert calls[0]["params"]["tickers"] == "AAPL" and calls[0]["params"]["limit"] == 100
    assert (r.symbol, r.transaction_date, r.owner_name, r.owner_title) == ("AAPL", date(2025, 1, 30), "Doe J", "CFO")
    assert (r.securities_transacted, r.securities_owned, r.transaction_price, r.transaction_type) == (100.0, 900.0, 12.5, "S")


HOLDING = {"cusip": "037833100", "issuer_name": "APPLE INC", "market_value": 5000, "shares_or_principal_amount": 25,
           "shares_or_principal_type": "SH", "title_of_class": "COM", "put_call": "CALL", "period": "2025-03-31",
           "filer_cik": "0001067983", "investment_discretion": "SOLE", "voting_authority_sole": 25}  # fmt: skip


def test_form13fhr(mock_http, massive_credentials):
    old = {**HOLDING, "period": "2024-12-31", "cusip": "OLD"}
    calls = mock_http({"results": [HOLDING, old]})
    (r,) = _run(MassiveForm13FHRFetcher, {"symbol": "1067983"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/vX/13-F")
    assert calls[0]["params"]["filer_cik"] == "0001067983"
    assert calls[0]["params"]["sort"] == "filing_date.desc"  # only sortable column live
    assert (r.cusip, r.issuer, r.value, r.principal_amount) == ("037833100", "APPLE INC", 5000, 25)
    assert (r.period_ending, r.asset_class, r.security_type, r.option_type) == (date(2025, 3, 31), "COM", "SH", "call")
    (r2,) = _run(MassiveForm13FHRFetcher, {"symbol": "1067983", "date": date(2024, 12, 31)}, massive_credentials)
    assert r2.cusip == "OLD"


def test_form13fhr_rejects_non_cik(massive_credentials):
    with pytest.raises(OpenBBError):
        _run(MassiveForm13FHRFetcher, {"symbol": "AAPL"}, massive_credentials)


def test_10k_sections(mock_http, massive_credentials):
    calls = mock_http({"results": [{"cik": "1", "ticker": "AAPL", "filing_date": "2025-01-02", "period_end": "2024-09-28",
                                    "section": "business", "text": "..", "filing_url": "u"}]})  # fmt: skip
    (r,) = _run(MassiveTenKSectionsFetcher, {"symbol": "AAPL", "section": "business", "date": date(2025, 1, 2)}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/10-K/vX/sections")
    assert (calls[0]["params"]["ticker"], calls[0]["params"]["filing_date"], calls[0]["params"]["limit"]) == ("AAPL", "2025-01-02", 10)
    assert (r.symbol, r.date, r.period_end, r.section) == ("AAPL", date(2025, 1, 2), date(2024, 9, 28), "business")


def test_8k_text_and_disclosures(mock_http, massive_credentials):
    calls = mock_http({"results": [{"cik": "1", "ticker": "AAPL", "filing_date": "2025-01-02", "form_type": "8-K",
                                    "items_text": "Item 2.02", "accession_number": "a"}]})  # fmt: skip
    (r,) = _run(MassiveEightKTextFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/8-K/vX/text")
    assert (r.symbol, r.items_text, r.date) == ("AAPL", "Item 2.02", date(2025, 1, 2))
    calls = mock_http({"results": [{"cik": "1", "tickers": ["AAPL"], "filing_date": "2025-01-02", "primary_category": "p",
                                    "tertiary_category": "t", "supporting_text": "s"}]})  # fmt: skip
    (r,) = _run(MassiveEightKDisclosuresFetcher, {"symbol": "AAPL", "tertiary_category": "t"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/8-K/vX/disclosures")
    assert calls[0]["params"]["tickers"] == "AAPL" and calls[0]["params"]["tertiary_category"] == "t"
    assert (r.symbol, r.primary_category, r.supporting_text) == ("AAPL", "p", "s")


def test_risk_factors_and_taxonomies(mock_http, massive_credentials):
    calls = mock_http({"results": [{"cik": "1", "ticker": "AAPL", "filing_date": "2025-01-02", "primary_category": "p",
                                    "supporting_text": "s"}]})  # fmt: skip
    (r,) = _run(MassiveRiskFactorsFetcher, {"symbol": "AAPL"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/vX/risk-factors") and r.symbol == "AAPL"
    calls = mock_http({"results": [{"taxonomy": 1.0, "primary_category": "p", "description": "d"}]})
    (r,) = _run(MassiveRiskCategoriesFetcher, {"taxonomy": "1.0"}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/taxonomies/vX/risk-factors")
    assert (r.taxonomy, r.description) == (1.0, "d") and calls[0]["params"]["taxonomy"] == "1.0"
    calls = mock_http({"results": [{"taxonomy": "1.0", "primary_category": "p", "description": "d"}]})
    (r,) = _run(MassiveDisclosureCategoriesFetcher, {}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/taxonomies/vX/disclosures") and r.primary_category == "p"


def test_form3_holdings_activity(mock_http, massive_credentials):
    calls = mock_http({"results": [{"issuer_cik": "1", "tickers": ["AAPL"], "filing_date": "2025-01-02", "owner_name": "Doe",
                                    "shares_owned": 10.0, "form_type": "3"}]})  # fmt: skip
    (r,) = _run(MassiveForm3Fetcher, {"symbol": "AAPL", "date": date(2025, 1, 2)}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/filings/vX/form-3")
    assert (calls[0]["params"]["tickers"], calls[0]["params"]["filing_date"]) == ("AAPL", "2025-01-02")
    assert (r.symbol, r.date, r.shares_owned) == ("AAPL", date(2025, 1, 2), 10.0)
    calls = mock_http({"results": [{"issuer_cik": "1", "tickers": ["AAPL", "AAPLX"], "last_filing_date": "2025-01-02",
                                    "owner_name": "Doe", "roles": ["officer"], "ownership_pct": 0.1}]})  # fmt: skip
    (r,) = _run(MassiveInsiderHoldingsFetcher, {"symbol": "AAPL", "date": date(2025, 1, 2)}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/insiders/vX/holdings") and calls[0]["params"]["last_filing_date"] == "2025-01-02"
    assert (r.symbol, r.date, r.roles) == ("AAPL,AAPLX", date(2025, 1, 2), ["officer"])
    calls = mock_http({"results": [{"issuer_cik": "1", "tickers": ["AAPL"], "transaction_date": "2025-01-02", "net_value": -5.0}]})
    (r,) = _run(MassiveInsiderActivityFetcher, {"date": date(2025, 1, 2)}, massive_credentials)
    assert calls[0]["url"].endswith("/stocks/insiders/vX/activity") and calls[0]["params"]["transaction_date"] == "2025-01-02"
    assert (r.symbol, r.date, r.net_value) == ("AAPL", date(2025, 1, 2), -5.0)


def test_registered_and_doc_endpoints():
    known = set((Path(__file__).parent / "fixtures" / "massive_docs_endpoints.txt").read_text().split())
    for key, f in FETCHERS.items():
        assert massive_provider.fetcher_dict[key] is f, key
        assert f.doc_endpoints and set(f.doc_endpoints) <= known, key
    covered = {p for f in FETCHERS.values() for p in f.doc_endpoints}
    assert {f"rest/stocks/{n}" for n in ("news", "filings/form-4", "filings/insider-activity", "filings/index", "filings/13-f-filings")} <= covered
    assert len(covered) == 13


def test_form13fhr_stops_paging_once_period_covered(mock_http, massive_credentials):
    old = {**HOLDING, "period": "2024-12-31", "cusip": "OLD"}
    calls = mock_http({"results": [HOLDING, old], "next_url": "https://api.massive.com/p2"}, {"results": [old]})
    (r,) = _run(MassiveForm13FHRFetcher, {"symbol": "1067983"}, massive_credentials)
    assert len(calls) == 1 and r.cusip == "037833100"
    calls = mock_http({"results": [HOLDING], "next_url": "https://api.massive.com/p2"}, {"results": [old]})
    _run(MassiveForm13FHRFetcher, {"symbol": "1067983", "date": date(2024, 12, 31)}, massive_credentials)
    assert len(calls) == 2


def test_form13fhr_date_without_match_is_empty(mock_http, massive_credentials):
    from openbb_core.provider.utils.errors import EmptyDataError

    mock_http({"results": [HOLDING]})
    with pytest.raises(EmptyDataError):
        _run(MassiveForm13FHRFetcher, {"symbol": "1067983", "date": date(2020, 3, 31)}, massive_credentials)


def test_text_fetchers_resolve_types_and_uppercase_symbol():
    assert MassiveForm3Fetcher.query_params_type.__name__ == "Form3QueryParams"
    assert MassiveForm3Fetcher.data_type.__name__ == "Form3Data"
    assert MassiveRiskFactorsFetcher.transform_query({"symbol": "aapl"}).symbol == "AAPL"


def test_form13fhr_date_with_empty_page_is_empty_data_not_indexerror(mock_http, massive_credentials):
    from openbb_core.provider.utils.errors import EmptyDataError

    mock_http({"results": []})
    with pytest.raises(EmptyDataError):
        _run(MassiveForm13FHRFetcher, {"symbol": "1067983", "date": date(2024, 12, 31)}, massive_credentials)
