# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""ETF Global partner data: shared helpers and the Massive-specific fetchers (no standard model).

ETF Global rows are point-in-time, keyed by ``composite_ticker`` (the plain ETF ticker, e.g. SPY)
and ``effective_date``; without a date the API returns every date it holds.
"""

from datetime import date as dateType
from typing import Any, ClassVar

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Q, R
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field, field_validator

from openbq_massive.models._base import PassthroughFetcher, api_params
from openbq_massive.models._client import massive_get

BASE = "/etf-global/v1"
MAX_PAGE = 5000


async def etf_rows(credentials: dict[str, str] | None, path: str, params: dict, limit: int | None) -> list[dict]:
    """GET an ETF Global endpoint (dates as ISO strings), newest processed date first."""
    params = api_params(params)
    params.setdefault("sort", "processed_date.desc")
    params["limit"] = min(limit or MAX_PAGE, MAX_PAGE)
    return await massive_get(credentials, BASE + path, params, limit=limit)


async def latest_snapshot(credentials: dict[str, str] | None, path: str, ticker: str | None = None) -> dict:
    """Rows of the effective date on the most recently processed row (for ``ticker``, or all)."""
    (newest,) = await etf_rows(credentials, path, {"composite_ticker": ticker}, 1)
    params = {"composite_ticker": ticker, "effective_date": newest["effective_date"]}
    return await etf_rows(credentials, path, params, None)


class EtfGlobalQueryParams(QueryParams):
    """Filter by ETF ticker and effective date."""

    symbol: str | None = Field(default=None, description="ETF ticker symbol (ETF Global composite ticker).")
    date: dateType | None = Field(default=None, description="Effective date; all dates if omitted.")
    limit: int = Field(default=100, description="Maximum rows.")

    @field_validator("symbol", mode="before")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else None


class EtfFundFlowsData(Data):
    """Daily net flow, NAV and share count of one ETF."""

    symbol: str | None = Field(default=None, description="ETF ticker symbol.")
    date: dateType | None = Field(default=None, description="Effective date.")
    fund_flow: float | None = Field(default=None, description="Net daily capital flow, USD.")
    nav: float | None = Field(default=None, description="Net asset value per share.")
    shares_outstanding: float | None = Field(default=None, description="Shares outstanding.")


class EtfAnalyticsData(Data):
    """ETF Global risk, reward and quant scores of one ETF (key not entitled; shape from docs only)."""

    symbol: str | None = Field(default=None, description="ETF ticker symbol.")
    date: dateType | None = Field(default=None, description="Effective date.")
    risk_total_score: float | None = Field(default=None, description="Overall risk score.")
    reward_score: float | None = Field(default=None, description="Reward score.")
    quant_total_score: float | None = Field(default=None, description="Overall quantitative score.")
    quant_grade: str | None = Field(default=None, description="Quantitative letter grade.")


class EtfTaxonomiesData(Data):
    """ETF Global classification of one ETF."""

    symbol: str | None = Field(default=None, description="ETF ticker symbol.")
    date: dateType | None = Field(default=None, description="Effective date.")
    description: str | None = Field(default=None, description="ETF name and description.")
    asset_class: str | None = Field(default=None, description="Primary asset class.")
    category: str | None = Field(default=None, description="Investment category.")
    focus: str | None = Field(default=None, description="Investment focus.")
    region: str | None = Field(default=None, description="Geographic region.")
    issuer: str | None = Field(default=None, description="Issuer.")
    leverage_style: str | None = Field(default=None, description="Leverage style.")
    levered_amount: float | None = Field(default=None, description="Leverage multiplier.")
    primary_benchmark: str | None = Field(default=None, description="Benchmark.")


def to_row(model: type[Data], row: dict) -> Data:
    """Build ``model`` from an ETF Global row: ``composite_ticker``/``effective_date`` -> symbol/date."""
    d = dict(row)
    d["symbol"] = d.pop("composite_ticker", None)
    d["date"] = d.pop("effective_date", None)
    return model(**d)


class _EtfGlobalFetcher(PassthroughFetcher[Q, R]):
    """Passthrough: GET ``path`` filtered by symbol/date and map rows onto the row model."""

    path: ClassVar[str]

    @classmethod
    def transform_query(cls, params: dict[str, Any]) -> Q:
        """Validate query params."""
        return cls.query_params_type(**params)

    @classmethod
    async def aextract_data(cls, query: Q, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return the endpoint's rows."""
        params = {"composite_ticker": query.symbol, "effective_date": query.date}
        return await etf_rows(credentials, cls.path, params, query.limit)

    @classmethod
    def transform_data(cls, query: Q, data: list[dict], **kwargs: Any) -> list[Data]:
        """Map rows onto the row model."""
        return [to_row(cls.data_type, r) for r in data]


class MassiveEtfFundFlowsFetcher(_EtfGlobalFetcher[EtfGlobalQueryParams, list[EtfFundFlowsData]]):
    """ETF fund flows."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/fundflows",)
    path = "/fund-flows"


class MassiveEtfAnalyticsFetcher(_EtfGlobalFetcher[EtfGlobalQueryParams, list[EtfAnalyticsData]]):
    """ETF Global analytics scores."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/analytics",)
    path = "/analytics"


class MassiveEtfTaxonomiesFetcher(_EtfGlobalFetcher[EtfGlobalQueryParams, list[EtfTaxonomiesData]]):
    """ETF Global classification taxonomy per ETF."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/taxonomies",)
    path = "/taxonomies"
