# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive financial statements: income statement, balance sheet, cash flow."""

from typing import Any, Literal

from openbb_core.provider.standard_models.balance_sheet import (
    BalanceSheetData,
    BalanceSheetQueryParams,
)
from openbb_core.provider.standard_models.cash_flow import (
    CashFlowStatementData,
    CashFlowStatementQueryParams,
)
from openbb_core.provider.standard_models.income_statement import (
    IncomeStatementData,
    IncomeStatementQueryParams,
)
from openbb_core.provider.abstract.fetcher import Fetcher
from pydantic import Field

from openbq_massive.models._client import massive_get

_FINANCIALS = "/stocks/financials/v1"
_TIMEFRAME = {"annual": "annual", "quarter": "quarterly", "ttm": "trailing_twelve_months"}
_DESC = "Reporting period. Massive has no TTM balance sheet."
_TTM_DESC = "Reporting period: annual, quarter or trailing twelve months."


class MassiveIncomeStatementQueryParams(IncomeStatementQueryParams):
    """Massive Income Statement Query."""

    period: Literal["annual", "quarter", "ttm"] = Field(default="annual", description=_TTM_DESC)


class MassiveBalanceSheetQueryParams(BalanceSheetQueryParams):
    """Massive Balance Sheet Query."""

    period: Literal["annual", "quarter"] = Field(default="annual", description=_DESC)


class MassiveCashFlowStatementQueryParams(CashFlowStatementQueryParams):
    """Massive Cash Flow Statement Query."""

    period: Literal["annual", "quarter", "ttm"] = Field(default="annual", description=_TTM_DESC)


async def _extract(query, credentials, path: str) -> list[dict]:
    limit = query.limit or None  # 0 / None = all pages
    params = {
        "tickers": query.symbol,
        "timeframe": _TIMEFRAME[query.period],
        "sort": "period_end.desc",
        "limit": min(limit or 100, 50000),
    }
    return await massive_get(credentials, f"{_FINANCIALS}/{path}", params, limit=limit)


def _fiscal_period(row: dict) -> str | None:
    tf = row.get("timeframe")
    if tf == "quarterly":
        return f"Q{row['fiscal_quarter']}" if row.get("fiscal_quarter") else None
    return {"annual": "FY", "trailing_twelve_months": "TTM"}.get(tf)


def _transform(data: list[dict], cls: type) -> list:
    """Map Massive rows (period_end, timeframe) to the standard model; the rest passes through."""
    drop = {"period_end", "timeframe", "fiscal_quarter"}
    return [
        cls(
            period_ending=r["period_end"],
            fiscal_period=_fiscal_period(r),
            **{k: v for k, v in r.items() if k not in drop and v is not None},
        )
        for r in data
    ]


class MassiveIncomeStatementFetcher(
    Fetcher[MassiveIncomeStatementQueryParams, list[IncomeStatementData]]
):
    """Income statements."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/income-statements",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveIncomeStatementQueryParams:
        """Validate query params."""
        return MassiveIncomeStatementQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return income statement rows."""
        return await _extract(query, credentials, "income-statements")

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs: Any) -> list[IncomeStatementData]:
        """Map rows to the standard model."""
        return _transform(data, IncomeStatementData)


class MassiveBalanceSheetFetcher(Fetcher[MassiveBalanceSheetQueryParams, list[BalanceSheetData]]):
    """Balance sheets."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/balance-sheets",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveBalanceSheetQueryParams:
        """Validate query params."""
        return MassiveBalanceSheetQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return balance sheet rows."""
        return await _extract(query, credentials, "balance-sheets")

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs: Any) -> list[BalanceSheetData]:
        """Map rows to the standard model."""
        return _transform(data, BalanceSheetData)


class MassiveCashFlowStatementFetcher(
    Fetcher[MassiveCashFlowStatementQueryParams, list[CashFlowStatementData]]
):
    """Cash flow statements."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/cash-flow-statements",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveCashFlowStatementQueryParams:
        """Validate query params."""
        return MassiveCashFlowStatementQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return cash flow rows."""
        return await _extract(query, credentials, "cash-flow-statements")

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs: Any) -> list[CashFlowStatementData]:
        """Map rows to the standard model."""
        return _transform(data, CashFlowStatementData)
