# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific SEC text, disclosure, taxonomy and insider fetchers (no standard model)."""

from datetime import date as dateType
from typing import Any, ClassVar

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Q, R
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field, field_validator

from openbq_massive.models._base import PassthroughFetcher


def to_row(model: type[Data], row: dict, date_field: str | None = None) -> Data:
    """Build ``model`` from a Massive row: ticker(s) become ``symbol``, ``date_field`` becomes ``date``."""
    d = dict(row)
    ticker, tickers = d.pop("ticker", None), d.pop("tickers", None)
    d["symbol"] = ticker or ",".join(tickers or []) or None
    if date_field:
        d["date"] = d.pop(date_field, None)
    return model(**d)


# --- query params ------------------------------------------------------------


class _UpperSymbol(QueryParams):
    """Upper-cases ``symbol`` like the standard query params."""

    @field_validator("symbol", mode="before", check_fields=False)
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else None


class FilingsQueryParams(_UpperSymbol):
    """Filter by company and filing date."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    cik: str | None = Field(default=None, description="SEC CIK (10 digits, zero-padded).")
    date: dateType | None = Field(default=None, description="Filing date.")
    limit: int = Field(default=100, description="Maximum rows.")


class TenKSectionsQueryParams(FilingsQueryParams):
    """10-K sections query."""

    section: str | None = Field(default=None, description="Section id, e.g. business, risk_factors.")
    period_end: dateType | None = Field(default=None, description="Fiscal period end date.")
    limit: int = Field(default=10, description="Maximum rows.")


class EightKTextQueryParams(FilingsQueryParams):
    """8-K text query."""

    form_type: str | None = Field(default=None, description="'8-K' or '8-K/A'.")
    limit: int = Field(default=10, description="Maximum rows.")


class EightKDisclosuresQueryParams(FilingsQueryParams):
    """8-K disclosures query."""

    tertiary_category: str | None = Field(default=None, description="Most specific disclosure category.")


class TaxonomyQueryParams(QueryParams):
    """Taxonomy filters."""

    taxonomy: str | None = Field(default=None, description="Taxonomy version, e.g. 1.0.")
    primary_category: str | None = Field(default=None, description="Top-level category.")
    secondary_category: str | None = Field(default=None, description="Mid-level category.")
    tertiary_category: str | None = Field(default=None, description="Most specific category.")
    limit: int = Field(default=200, description="Maximum rows.")


class InsiderQueryParams(_UpperSymbol):
    """Insider filters (``date`` is the endpoint's own date column)."""

    symbol: str | None = Field(default=None, description="Issuer ticker symbol.")
    issuer_cik: str | None = Field(default=None, description="Issuer CIK.")
    date: dateType | None = Field(default=None, description="Exact date; see each endpoint.")
    limit: int = Field(default=100, description="Maximum rows.")


class Form3QueryParams(InsiderQueryParams):
    """Form 3 query (``date`` = filing date)."""

    owner_cik: str | None = Field(default=None, description="Reporting owner CIK.")
    form_type: str | None = Field(default=None, description="'3' or '3/A'.")


class InsiderHoldingsQueryParams(InsiderQueryParams):
    """Insider holdings query (``date`` = owner's last filing date)."""

    owner_cik: str | None = Field(default=None, description="Reporting owner CIK.")


# --- data --------------------------------------------------------------------


class TenKSectionsData(Data):
    """One 10-K section."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    cik: str | None = Field(default=None, description="SEC CIK.")
    date: dateType | None = Field(default=None, description="Filing date.")
    period_end: dateType | None = Field(default=None, description="Fiscal period end date.")
    section: str | None = Field(default=None, description="Standardized section id.")
    text: str | None = Field(default=None, description="Raw section text.")
    filing_url: str | None = Field(default=None, description="SEC filing URL.")


class EightKTextData(Data):
    """Parsed text of one 8-K."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    cik: str | None = Field(default=None, description="SEC CIK.")
    date: dateType | None = Field(default=None, description="Filing date.")
    accession_number: str | None = Field(default=None, description="SEC accession number.")
    form_type: str | None = Field(default=None, description="'8-K' or '8-K/A'.")
    items_text: str | None = Field(default=None, description="Parsed item text.")
    filing_url: str | None = Field(default=None, description="SEC filing URL.")


class CategorizedTextData(Data):
    """Text excerpt labelled with a three-level category (risk factors, 8-K disclosures)."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    cik: str | None = Field(default=None, description="SEC CIK.")
    date: dateType | None = Field(default=None, description="Filing date.")
    accession_number: str | None = Field(default=None, description="SEC accession number.")
    primary_category: str | None = Field(default=None, description="Top-level category.")
    secondary_category: str | None = Field(default=None, description="Mid-level category.")
    tertiary_category: str | None = Field(default=None, description="Most specific category.")
    supporting_text: str | None = Field(default=None, description="Verbatim supporting excerpt.")
    filing_url: str | None = Field(default=None, description="SEC filing URL.")


class TaxonomyData(Data):
    """One taxonomy category definition."""

    taxonomy: str | float | None = Field(default=None, description="Taxonomy version.")
    primary_category: str | None = Field(default=None, description="Top-level category.")
    secondary_category: str | None = Field(default=None, description="Mid-level category.")
    tertiary_category: str | None = Field(default=None, description="Most specific category.")
    description: str | None = Field(default=None, description="What the category covers.")


class Form3Data(Data):
    """One Form 3 (initial insider ownership) row."""

    symbol: str | None = Field(default=None, description="Issuer ticker symbol(s).")
    date: dateType | None = Field(default=None, description="Filing date.")
    issuer_cik: str | None = Field(default=None, description="Issuer CIK.")
    issuer_name: str | None = Field(default=None, description="Issuer name.")
    owner_cik: str | None = Field(default=None, description="Reporting owner CIK.")
    owner_name: str | None = Field(default=None, description="Reporting owner name.")
    officer_title: str | None = Field(default=None, description="Officer title, if an officer.")
    security_title: str | None = Field(default=None, description="Security title.")
    security_type: str | None = Field(default=None, description="'non-derivative' or 'derivative'.")
    shares_owned: float | None = Field(default=None, description="Shares beneficially owned.")
    direct_or_indirect: str | None = Field(default=None, description="'D' or 'I'.")
    form_type: str | None = Field(default=None, description="'3' or '3/A'.")
    accession_number: str | None = Field(default=None, description="SEC accession number.")
    filing_url: str | None = Field(default=None, description="SEC filing URL.")


class InsiderHoldingsData(Data):
    """Current non-derivative holdings of one insider in one issuer."""

    symbol: str | None = Field(default=None, description="Issuer ticker symbol(s).")
    date: dateType | None = Field(default=None, description="Owner's most recent filing date.")
    issuer_cik: str | None = Field(default=None, description="Issuer CIK.")
    issuer_name: str | None = Field(default=None, description="Issuer name.")
    owner_cik: str | None = Field(default=None, description="Owner CIK.")
    owner_name: str | None = Field(default=None, description="Owner name.")
    officer_title: str | None = Field(default=None, description="Officer title.")
    roles: list[str] | None = Field(default=None, description="Relationships to the issuer.")
    shares_owned: float | None = Field(default=None, description="Total shares owned.")
    shares_owned_direct: float | None = Field(default=None, description="Shares held directly.")
    shares_owned_indirect: float | None = Field(default=None, description="Shares held indirectly.")
    ownership_pct: float | None = Field(default=None, description="Percent of issuer shares.")


class InsiderActivityData(Data):
    """Aggregated open-market insider buying and selling for one issuer and day."""

    symbol: str | None = Field(default=None, description="Issuer ticker symbol(s).")
    date: dateType | None = Field(default=None, description="Transaction date.")
    issuer_cik: str | None = Field(default=None, description="Issuer CIK.")
    issuer_name: str | None = Field(default=None, description="Issuer name.")
    purchase_count: int | None = Field(default=None, description="Open-market purchases.")
    purchase_shares: float | None = Field(default=None, description="Shares purchased.")
    purchase_value: float | None = Field(default=None, description="USD purchased.")
    sale_count: int | None = Field(default=None, description="Open-market sales.")
    sale_shares: float | None = Field(default=None, description="Shares sold.")
    sale_value: float | None = Field(default=None, description="USD sold.")
    net_shares: float | None = Field(default=None, description="Shares bought minus sold.")
    net_value: float | None = Field(default=None, description="USD bought minus sold.")


# --- fetchers ----------------------------------------------------------------

BY_TICKER = {"symbol": "ticker", "date": "filing_date"}
BY_TICKERS = {"symbol": "tickers", "date": "filing_date"}


class _PassthroughFetcher(PassthroughFetcher[Q, R]):
    """SEC passthrough under /stocks; ``date_field`` is the row's own date column."""

    prefix: ClassVar[str] = "/stocks"
    date_field: ClassVar[str | None] = None

    @classmethod
    def transform_data(cls, query: Q, data: list[dict], **kwargs: Any) -> list[Data]:
        """Map rows onto the row model."""
        return [to_row(cls.data_type, r, cls.date_field) for r in data]


class MassiveTenKSectionsFetcher(_PassthroughFetcher[TenKSectionsQueryParams, list[TenKSectionsData]]):
    """Sections of 10-K filings."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/10-k-sections",)
    path, rename, date_field = "/filings/10-K/vX/sections", BY_TICKER, "filing_date"


class MassiveEightKTextFetcher(_PassthroughFetcher[EightKTextQueryParams, list[EightKTextData]]):
    """Parsed text of 8-K filings."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/8-k-text",)
    path, rename, date_field = "/filings/8-K/vX/text", BY_TICKER, "filing_date"


class MassiveEightKDisclosuresFetcher(
    _PassthroughFetcher[EightKDisclosuresQueryParams, list[CategorizedTextData]]
):
    """Categorized disclosures extracted from 8-K filings."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/8-k-disclosures",)
    path, rename, date_field = "/filings/8-K/vX/disclosures", BY_TICKERS, "filing_date"


class MassiveRiskFactorsFetcher(_PassthroughFetcher[FilingsQueryParams, list[CategorizedTextData]]):
    """Categorized risk-factor excerpts from filings."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/risk-factors",)
    path, rename, date_field = "/filings/vX/risk-factors", BY_TICKER, "filing_date"


class MassiveRiskCategoriesFetcher(_PassthroughFetcher[TaxonomyQueryParams, list[TaxonomyData]]):
    """Risk-factor taxonomy."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/risk-categories",)
    path = "/taxonomies/vX/risk-factors"


class MassiveDisclosureCategoriesFetcher(_PassthroughFetcher[TaxonomyQueryParams, list[TaxonomyData]]):
    """8-K disclosure taxonomy."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/disclosure-categories",)
    path = "/taxonomies/vX/disclosures"


class MassiveForm3Fetcher(_PassthroughFetcher[Form3QueryParams, list[Form3Data]]):
    """Form 3 initial insider ownership statements."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/form-3",)
    path, rename, date_field = "/filings/vX/form-3", BY_TICKERS, "filing_date"


class MassiveInsiderHoldingsFetcher(_PassthroughFetcher[InsiderHoldingsQueryParams, list[InsiderHoldingsData]]):
    """Current insider holdings per owner and issuer."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/insider-holdings",)
    path, date_field = "/insiders/vX/holdings", "last_filing_date"
    rename = {"symbol": "tickers", "date": "last_filing_date"}


class MassiveInsiderActivityFetcher(_PassthroughFetcher[InsiderQueryParams, list[InsiderActivityData]]):
    """Daily aggregated insider buying and selling per issuer."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/insider-activity",)
    path, date_field = "/insiders/vX/activity", "transaction_date"
    rename = {"symbol": "tickers", "date": "transaction_date"}
