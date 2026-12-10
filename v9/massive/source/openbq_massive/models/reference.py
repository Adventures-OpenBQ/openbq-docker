# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive reference data: ticker overview, search, peers, ticker types and events."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.standard_models.equity_info import (
    EquityInfoData,
    EquityInfoQueryParams,
)
from openbb_core.provider.standard_models.equity_peers import (
    EquityPeersData,
    EquityPeersQueryParams,
)
from openbb_core.provider.standard_models.equity_search import (
    EquitySearchData,
    EquitySearchQueryParams,
)
from pydantic import Field

from openbq_massive.models._bars import QUALIFIERS, qualify_equity
from openbq_massive.models._client import massive_get, massive_get_object

TICKERS = "/v3/reference/tickers"


async def list_tickers(
    credentials: dict[str, str] | None,
    market: str,
    query: str | None = None,
    is_symbol: bool = False,
    limit: int | None = None,
) -> list[dict]:
    """GET /v3/reference/tickers for one market; ``query`` is a ticker or a free-text search."""
    params: dict[str, Any] = {"market": market, "active": "true", "limit": 1000}
    if query and is_symbol:
        params["ticker"] = QUALIFIERS[market](query)
    elif query:
        params["search"] = query
    return await massive_get(credentials, TICKERS, params, limit=limit)


# --- equity info -------------------------------------------------------------


class MassiveEquityInfoQueryParams(EquityInfoQueryParams):
    """Massive Equity Info Query."""

    date: dateType | None = Field(
        default=None, description="Point in time for the ticker details; defaults to latest."
    )


class MassiveEquityInfoData(EquityInfoData):
    """Massive Equity Info Data."""


class MassiveEquityInfoFetcher(
    Fetcher[MassiveEquityInfoQueryParams, MassiveEquityInfoData]
):
    """Ticker overview."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/tickers/ticker-overview",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEquityInfoQueryParams:
        """Validate query params."""
        return MassiveEquityInfoQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEquityInfoQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> dict:
        """Return the ticker details object."""
        body = await massive_get_object(
            credentials,
            f"{TICKERS}/{qualify_equity(query.symbol)}",
            {"date": query.date.isoformat() if query.date else None},
        )
        return body.get("results") or {}

    @staticmethod
    def transform_data(
        query: MassiveEquityInfoQueryParams, data: dict, **kwargs: Any
    ) -> MassiveEquityInfoData:
        """Map ticker details to the standard model."""
        a = data.get("address") or {}
        sic = data.get("sic_code")
        return MassiveEquityInfoData(
            symbol=data.get("ticker") or query.symbol,
            name=data.get("name"),
            cik=data.get("cik"),
            sic=int(sic) if sic else None,
            stock_exchange=data.get("primary_exchange"),
            long_description=data.get("description"),
            company_url=data.get("homepage_url"),
            business_phone_no=data.get("phone_number"),
            employees=data.get("total_employees"),
            hq_address1=a.get("address1"),
            hq_address2=a.get("address2"),
            hq_address_city=a.get("city"),
            hq_address_postal_code=a.get("postal_code"),
            hq_state=a.get("state"),
            industry_category=data.get("sic_description"),
            standardized_active=data.get("active"),
        )


# --- equity search / peers ---------------------------------------------------


class MassiveEquitySearchQueryParams(EquitySearchQueryParams):
    """Massive Equity Search Query."""

    query: str = Field(
        default="",
        description="Search query. An empty query returns only the first 1000 tickers.",
    )


class MassiveEquitySearchFetcher(
    Fetcher[MassiveEquitySearchQueryParams, list[EquitySearchData]]
):
    """Search active US stock tickers."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/tickers/all-tickers",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEquitySearchQueryParams:
        """Validate query params."""
        return MassiveEquitySearchQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEquitySearchQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return all matches; an empty query is capped at one page."""
        return await list_tickers(
            credentials,
            "stocks",
            query.query,
            query.is_symbol,
            limit=None if query.query else 1000,
        )

    @staticmethod
    def transform_data(
        query: MassiveEquitySearchQueryParams, data: list[dict], **kwargs: Any
    ) -> list[EquitySearchData]:
        """Map tickers to the standard model."""
        return [EquitySearchData(symbol=r["ticker"], name=r.get("name")) for r in data]


class MassiveEquityPeersFetcher(
    Fetcher[EquityPeersQueryParams, EquityPeersData]
):
    """Related tickers."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/tickers/related-tickers",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EquityPeersQueryParams:
        """Validate query params."""
        return EquityPeersQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: EquityPeersQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return related-ticker rows."""
        body = await massive_get_object(
            credentials, f"/v1/related-companies/{qualify_equity(query.symbol)}"
        )
        return body.get("results") or []

    @staticmethod
    def transform_data(
        query: EquityPeersQueryParams, data: list[dict], **kwargs: Any
    ) -> list[EquityPeersData]:
        """Map related tickers to the standard model."""
        return [EquityPeersData(symbol=r["ticker"]) for r in data]


# --- Massive-specific: ticker types and events -------------------------------


class MassiveTickerTypesQueryParams(QueryParams):
    """Massive Ticker Types Query."""

    asset_class: str | None = Field(default=None, description="stocks, options, crypto, fx, indices.")
    locale: str | None = Field(default=None, description="us or global.")


class MassiveTickerTypesData(Data):
    """Massive Ticker Types Data."""

    code: str = Field(description="Massive code for this ticker type.")
    description: str | None = Field(default=None, description="Short description.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    locale: str | None = Field(default=None, description="Locale.")


class MassiveTickerTypesFetcher(
    Fetcher[MassiveTickerTypesQueryParams, list[MassiveTickerTypesData]]
):
    """Ticker types (one endpoint, all asset classes)."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/tickers/ticker-types",
        "rest/forex/tickers/ticker-types",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveTickerTypesQueryParams:
        """Validate query params."""
        return MassiveTickerTypesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveTickerTypesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return ticker type rows."""
        return await massive_get(
            credentials,
            f"{TICKERS}/types",
            {"asset_class": query.asset_class, "locale": query.locale},
        )

    @staticmethod
    def transform_data(
        query: MassiveTickerTypesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveTickerTypesData]:
        """Validate rows."""
        return [MassiveTickerTypesData(**r) for r in data]


class MassiveTickerEventsQueryParams(QueryParams):
    """Massive Ticker Events Query."""

    symbol: str = Field(description="Ticker, CUSIP or composite FIGI.")
    types: str | None = Field(default=None, description="Comma separated event types (ticker_change).")


class MassiveTickerEventsData(Data):
    """Massive Ticker Events Data."""

    date: dateType = Field(description="Event date.")
    type: str = Field(description="Event type.")
    ticker: str | None = Field(default=None, description="Ticker adopted by a ticker_change.")
    name: str | None = Field(default=None, description="Name of the asset.")


class MassiveTickerEventsFetcher(
    Fetcher[MassiveTickerEventsQueryParams, list[MassiveTickerEventsData]]
):
    """Ticker change events."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/corporate-actions/ticker-events",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveTickerEventsQueryParams:
        """Validate query params."""
        return MassiveTickerEventsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveTickerEventsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> dict:
        """Return the events object."""
        body = await massive_get_object(
            credentials,
            f"/vX/reference/tickers/{query.symbol.strip().upper()}/events",
            {"types": query.types},
        )
        return body.get("results") or {}

    @staticmethod
    def transform_data(
        query: MassiveTickerEventsQueryParams, data: dict, **kwargs: Any
    ) -> list[MassiveTickerEventsData]:
        """Flatten events."""
        return [
            MassiveTickerEventsData(
                date=e["date"],
                type=e["type"],
                ticker=(e.get("ticker_change") or {}).get("ticker"),
                name=data.get("name"),
            )
            for e in data.get("events") or []
        ]
