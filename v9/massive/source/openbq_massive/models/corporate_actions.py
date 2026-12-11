# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive dividends and splits: historical standard fetchers plus /v3/reference variants."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.historical_dividends import (
    HistoricalDividendsData,
    HistoricalDividendsQueryParams,
)
from openbb_core.provider.standard_models.historical_splits import (
    HistoricalSplitsData,
    HistoricalSplitsQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get

DIVIDENDS = "/stocks/v1/dividends"
SPLITS = "/stocks/v1/splits"
REF_DIVIDENDS = "/v3/reference/dividends"
REF_SPLITS = "/v3/reference/splits"


def date_range(field: str, start: dateType | None, end: dateType | None) -> dict:
    """Massive range filters for ``field``."""
    return {
        f"{field}.gte": start.isoformat() if start else None,
        f"{field}.lte": end.isoformat() if end else None,
    }


def split_ratio(row: dict) -> dict:
    """Split ratio fields: ``split_to`` is the numerator, ``split_from`` the denominator."""
    to, frm = row.get("split_to"), row.get("split_from")
    return {
        "numerator": to,
        "denominator": frm,
        "split_ratio": f"{to:g}:{frm:g}" if to and frm else None,
    }


def dividend_row(row: dict) -> dict:
    """Map a dividend row to the historical-dividends standard fields."""
    return {
        "symbol": row.get("ticker"),
        "ex_dividend_date": row["ex_dividend_date"],
        "amount": row["cash_amount"],
    }


# --- dividends ---------------------------------------------------------------


class MassiveHistoricalDividendsData(HistoricalDividendsData):
    """Massive Historical Dividends Data."""

    currency: str | None = Field(default=None, description="Currency of the payment.")
    declaration_date: dateType | None = Field(default=None, description="Declaration date.")
    record_date: dateType | None = Field(default=None, description="Record date.")
    pay_date: dateType | None = Field(default=None, description="Payment date.")
    frequency: int | None = Field(default=None, description="Payments per year (0 = one-time).")
    distribution_type: str | None = Field(
        default=None, description="Recurrence pattern: recurring, special, supplemental, irregular, unknown."
    )
    split_adjusted_cash_amount: float | None = Field(
        default=None, description="Amount adjusted for later stock splits."
    )
    historical_adjustment_factor: float | None = Field(
        default=None, description="Cumulative factor offsetting the dividend on historical prices."
    )


class MassiveHistoricalDividendsFetcher(
    Fetcher[HistoricalDividendsQueryParams, list[MassiveHistoricalDividendsData]]
):
    """Cash dividends for one ticker."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/dividends",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> HistoricalDividendsQueryParams:
        """Validate query params."""
        return HistoricalDividendsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: HistoricalDividendsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return dividend rows, oldest first."""
        params = {"ticker": query.symbol, "limit": 1000, "sort": "ex_dividend_date.asc"}
        params.update(date_range("ex_dividend_date", query.start_date, query.end_date))
        return await massive_get(credentials, DIVIDENDS, params)

    @staticmethod
    def transform_data(
        query: HistoricalDividendsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveHistoricalDividendsData]:
        """Map rows; Massive-only fields ride along."""
        return [
            MassiveHistoricalDividendsData(
                **dividend_row(r),
                **{k: r.get(k) for k in (
                    "currency", "declaration_date", "record_date", "pay_date", "frequency",
                    "distribution_type", "split_adjusted_cash_amount", "historical_adjustment_factor",
                )},
            )
            for r in data
        ]  # fmt: skip


class MassiveReferenceDividendsQueryParams(HistoricalDividendsQueryParams):
    """Massive Reference Dividends Query."""

    dividend_type: str | None = Field(
        default=None, description="Dividend type: CD (cash), SC (special cash), LT or ST (long/short term)."
    )


class MassiveReferenceDividendsData(HistoricalDividendsData):
    """Massive Reference Dividends Data."""

    dividend_type: str | None = Field(default=None, description="CD, SC, LT or ST.")
    currency: str | None = Field(default=None, description="Currency of the payment.")
    declaration_date: dateType | None = Field(default=None, description="Declaration date.")
    record_date: dateType | None = Field(default=None, description="Record date.")
    pay_date: dateType | None = Field(default=None, description="Payment date.")
    frequency: int | None = Field(default=None, description="Payments per year (0 = one-time).")


class MassiveReferenceDividendsFetcher(
    Fetcher[MassiveReferenceDividendsQueryParams, list[MassiveReferenceDividendsData]]
):
    """Dividends from the /v3/reference endpoint (adds dividend type, no adjustment factors)."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/reference-dividends",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveReferenceDividendsQueryParams:
        """Validate query params."""
        return MassiveReferenceDividendsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveReferenceDividendsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return dividend rows, oldest first."""
        params = {
            "ticker": query.symbol,
            "dividend_type": query.dividend_type,
            "limit": 1000,
            "sort": "ex_dividend_date",
            "order": "asc",
        }
        params.update(date_range("ex_dividend_date", query.start_date, query.end_date))
        return await massive_get(credentials, REF_DIVIDENDS, params)

    @staticmethod
    def transform_data(
        query: MassiveReferenceDividendsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveReferenceDividendsData]:
        """Map rows to the standard fields plus Massive extras."""
        return [
            MassiveReferenceDividendsData(
                **dividend_row(r),
                **{k: r.get(k) for k in (
                    "dividend_type", "currency", "declaration_date", "record_date", "pay_date", "frequency",
                )},
            )
            for r in data
        ]  # fmt: skip


# --- splits ------------------------------------------------------------------


class MassiveHistoricalSplitsData(HistoricalSplitsData):
    """Massive Historical Splits Data."""

    adjustment_type: str | None = Field(
        default=None, description="forward_split, reverse_split or stock_dividend."
    )
    historical_adjustment_factor: float | None = Field(
        default=None, description="Cumulative factor offsetting the split on historical prices."
    )


class MassiveHistoricalSplitsFetcher(
    Fetcher[HistoricalSplitsQueryParams, list[MassiveHistoricalSplitsData]]
):
    """Stock splits for one ticker."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/splits",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> HistoricalSplitsQueryParams:
        """Validate query params."""
        return HistoricalSplitsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: HistoricalSplitsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return split rows, oldest first."""
        params = {"ticker": query.symbol, "limit": 1000, "sort": "execution_date.asc"}
        return await massive_get(credentials, SPLITS, params)

    @staticmethod
    def transform_data(
        query: HistoricalSplitsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveHistoricalSplitsData]:
        """Map rows to the standard fields plus Massive extras."""
        return [
            MassiveHistoricalSplitsData(
                date=r["execution_date"],
                adjustment_type=r.get("adjustment_type"),
                historical_adjustment_factor=r.get("historical_adjustment_factor"),
                **split_ratio(r),
            )
            for r in data
        ]


class MassiveReferenceSplitsQueryParams(HistoricalSplitsQueryParams):
    """Massive Reference Splits Query."""

    reverse_split: bool | None = Field(
        default=None, description="True for reverse splits only, False for forward splits only."
    )


class MassiveReferenceSplitsFetcher(
    Fetcher[MassiveReferenceSplitsQueryParams, list[HistoricalSplitsData]]
):
    """Splits from the /v3/reference endpoint (adds the reverse-split filter)."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/reference-splits",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveReferenceSplitsQueryParams:
        """Validate query params."""
        return MassiveReferenceSplitsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveReferenceSplitsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return split rows, oldest first."""
        params = {
            "ticker": query.symbol,
            "reverse_split": None if query.reverse_split is None else str(query.reverse_split).lower(),
            "limit": 1000,
            "sort": "execution_date",
            "order": "asc",
        }
        return await massive_get(credentials, REF_SPLITS, params)

    @staticmethod
    def transform_data(
        query: MassiveReferenceSplitsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[HistoricalSplitsData]:
        """Map rows to the standard model."""
        return [HistoricalSplitsData(date=r["execution_date"], **split_ratio(r)) for r in data]
