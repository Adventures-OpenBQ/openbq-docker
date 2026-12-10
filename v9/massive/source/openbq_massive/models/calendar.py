# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive calendars: upcoming dividends, splits and IPOs."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.calendar_dividend import (
    CalendarDividendData,
    CalendarDividendQueryParams,
)
from openbb_core.provider.standard_models.calendar_ipo import (
    CalendarIpoData,
    CalendarIpoQueryParams,
)
from openbb_core.provider.standard_models.calendar_splits import (
    CalendarSplitsData,
    CalendarSplitsQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get
from openbq_massive.models.corporate_actions import DIVIDENDS, SPLITS, date_range

IPOS = "/vX/reference/ipos"


# --- dividends ---------------------------------------------------------------


class MassiveCalendarDividendData(CalendarDividendData):
    """Massive Calendar Dividend Data."""

    currency: str | None = Field(default=None, description="Currency of the payment.")
    frequency: int | None = Field(default=None, description="Payments per year (0 = one-time).")


class MassiveCalendarDividendFetcher(
    Fetcher[CalendarDividendQueryParams, list[MassiveCalendarDividendData]]
):
    """Dividends by ex-dividend date, from today when no start date is given."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/dividends",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CalendarDividendQueryParams:
        """Validate query params."""
        return CalendarDividendQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CalendarDividendQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return dividend rows in the window, soonest first."""
        params = {"limit": 1000, "sort": "ex_dividend_date.asc"}
        params.update(
            date_range("ex_dividend_date", query.start_date or dateType.today(), query.end_date)
        )
        return await massive_get(credentials, DIVIDENDS, params)

    @staticmethod
    def transform_data(
        query: CalendarDividendQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCalendarDividendData]:
        """Map rows; the dividends endpoint carries no company name."""
        return [
            MassiveCalendarDividendData(
                symbol=r["ticker"],
                ex_dividend_date=r["ex_dividend_date"],
                amount=r.get("cash_amount"),
                record_date=r.get("record_date"),
                payment_date=r.get("pay_date"),
                declaration_date=r.get("declaration_date"),
                currency=r.get("currency"),
                frequency=r.get("frequency"),
            )
            for r in data
        ]


# --- splits ------------------------------------------------------------------


class MassiveCalendarSplitsFetcher(
    Fetcher[CalendarSplitsQueryParams, list[CalendarSplitsData]]
):
    """Splits by execution date, from today when no start date is given."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/splits",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CalendarSplitsQueryParams:
        """Validate query params."""
        return CalendarSplitsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CalendarSplitsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return split rows in the window, soonest first."""
        params = {"limit": 1000, "sort": "execution_date.asc"}
        params.update(
            date_range("execution_date", query.start_date or dateType.today(), query.end_date)
        )
        return await massive_get(credentials, SPLITS, params)

    @staticmethod
    def transform_data(
        query: CalendarSplitsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[CalendarSplitsData]:
        """Map rows to the standard model."""
        return [
            CalendarSplitsData(
                date=r["execution_date"],
                symbol=r["ticker"],
                numerator=r["split_to"],
                denominator=r["split_from"],
            )
            for r in data
        ]


# --- IPOs --------------------------------------------------------------------


class MassiveCalendarIpoData(CalendarIpoData):
    """Massive Calendar IPO Data."""

    issuer_name: str | None = Field(default=None, description="Name of issuer.")
    ipo_status: str | None = Field(
        default=None,
        description="direct_listing_process, history, new, pending, postponed, rumor or withdrawn.",
    )
    primary_exchange: str | None = Field(default=None, description="Primary exchange MIC.")
    announced_date: dateType | None = Field(default=None, description="Date the IPO was announced.")
    lowest_offer_price: float | None = Field(default=None, description="Low end of the price range.")
    highest_offer_price: float | None = Field(default=None, description="High end of the price range.")
    final_issue_price: float | None = Field(default=None, description="Final issue price.")
    total_offer_size: float | None = Field(default=None, description="Total amount raised.")


class MassiveCalendarIpoFetcher(
    Fetcher[CalendarIpoQueryParams, list[MassiveCalendarIpoData]]
):
    """IPO events by listing date."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/ipos",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CalendarIpoQueryParams:
        """Validate query params."""
        return CalendarIpoQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CalendarIpoQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return IPO rows, soonest first, capped at ``limit``."""
        params = {
            "ticker": query.symbol.upper() if query.symbol else None,
            "limit": min(query.limit or 1000, 1000),
            "sort": "listing_date",
            "order": "asc",
        }
        params.update(date_range("listing_date", query.start_date or dateType.today(), query.end_date))
        return await massive_get(credentials, IPOS, params, limit=query.limit)

    @staticmethod
    def transform_data(
        query: CalendarIpoQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCalendarIpoData]:
        """Map rows to the standard fields plus Massive extras."""
        return [
            MassiveCalendarIpoData(
                symbol=r.get("ticker"),
                ipo_date=r.get("listing_date"),
                **{k: r.get(k) for k in (
                    "issuer_name", "ipo_status", "primary_exchange", "announced_date",
                    "lowest_offer_price", "highest_offer_price", "final_issue_price", "total_offer_size",
                )},
            )
            for r in data
        ]  # fmt: skip
