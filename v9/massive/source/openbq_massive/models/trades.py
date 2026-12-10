# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific stock trades and last trade (no ODP standard model)."""

from datetime import datetime
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field

from openbq_massive.models._client import massive_get, massive_get_object
from openbq_massive.models.snapshots import to_dt


class MassiveTradesQueryParams(QueryParams):
    """Massive Trades Query."""

    symbol: str = Field(description="Ticker symbol.")
    date: str | None = Field(
        default=None, description="Trade date (YYYY-MM-DD) or nanosecond timestamp."
    )
    limit: int = Field(default=1000, description="Maximum number of trades to return.")


class MassiveTradeData(Data):
    """One trade."""

    symbol: str = Field(description="Ticker symbol.")
    price: float = Field(description="Trade price.")
    size: float | None = Field(default=None, description="Trade size.")
    timestamp: datetime | None = Field(default=None, description="SIP timestamp of the trade.")
    conditions: list[int] | None = Field(default=None, description="Trade condition codes.")
    exchange: int | None = Field(default=None, description="Exchange ID.")
    id: str | None = Field(default=None, description="Trade ID.")


class MassiveTradesFetcher(Fetcher[MassiveTradesQueryParams, list[MassiveTradeData]]):
    """Tick-level trades."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/trades-quotes/trades",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveTradesQueryParams:
        """Validate query params."""
        return MassiveTradesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveTradesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw trade rows."""
        params = {"timestamp": query.date, "order": "desc", "limit": min(query.limit, 50000)}
        return await massive_get(
            credentials, f"/v3/trades/{query.symbol.upper()}", params, limit=query.limit
        )

    @staticmethod
    def transform_data(
        query: MassiveTradesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveTradeData]:
        """Map trade rows."""
        return [
            MassiveTradeData(
                symbol=query.symbol.upper(),
                price=r["price"],
                size=r.get("size"),
                timestamp=to_dt(r.get("sip_timestamp")),
                conditions=r.get("conditions"),
                exchange=r.get("exchange"),
                id=r.get("id"),
            )
            for r in data
        ]


class MassiveLastTradeQueryParams(QueryParams):
    """Massive Last Trade Query."""

    symbol: str = Field(description="Ticker symbol.")


class MassiveLastTradeFetcher(Fetcher[MassiveLastTradeQueryParams, list[MassiveTradeData]]):
    """Most recent trade."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/trades-quotes/last-trade",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveLastTradeQueryParams:
        """Validate query params."""
        return MassiveLastTradeQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveLastTradeQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return the single raw trade."""
        body = await massive_get_object(credentials, f"/v2/last/trade/{query.symbol.upper()}")
        return [body.get("results") or {}]

    @staticmethod
    def transform_data(
        query: MassiveLastTradeQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveTradeData]:
        """Map the last-trade object (short keys)."""
        return [
            MassiveTradeData(
                symbol=r.get("T") or query.symbol.upper(),
                price=r["p"],
                size=r.get("s"),
                timestamp=to_dt(r.get("t")),
                conditions=r.get("c"),
                exchange=r.get("x"),
                id=r.get("i"),
            )
            for r in data
        ]
