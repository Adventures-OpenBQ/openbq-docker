# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific unified snapshot (all asset classes) and crypto trades."""

from datetime import datetime
from typing import Any, Literal

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field

from openbq_massive.models._bars import qualify_crypto, strip_prefix
from openbq_massive.models._base import api_params
from openbq_massive.models._client import massive_get
from openbq_massive.models.snapshots import to_dt


class MassiveUnifiedSnapshotQueryParams(QueryParams):
    """Massive Unified Snapshot Query."""

    symbol: str | None = Field(
        default=None,
        description="Comma-separated Massive tickers (max 250), passed through as-is: use the "
        "class prefix for non-stock assets (O:, C:, X:, I:). Omit for all tickers.",
    )
    asset_type: Literal["stocks", "options", "fx", "crypto", "indices"] | None = Field(
        default=None, description="Restrict to one asset class."
    )
    order: Literal["asc", "desc"] | None = Field(default=None, description="Sort direction.")
    sort: str | None = Field(default=None, description="Field to sort by.")
    limit: int | None = Field(
        default=None,
        ge=1,
        le=250,
        description="Maximum snapshots (API maximum 250). Default: one per symbol given, else 10.",
    )


class MassiveUnifiedSnapshotData(Data):
    """One ticker's snapshot; class-specific blocks (greeks, details, ...) ride along as extras."""

    symbol: str | None = Field(default=None, description="Massive ticker (class prefix kept).")
    type: str | None = Field(default=None, description="Asset class of the ticker.")
    name: str | None = Field(default=None, description="Name of the instrument.")
    market_status: str | None = Field(default=None, description="Market status for the ticker.")
    session: dict | None = Field(default=None, description="Current-session metrics.")
    last_trade: dict | None = Field(default=None, description="Most recent trade, if on plan.")
    last_quote: dict | None = Field(default=None, description="Most recent quote, if on plan.")
    last_minute: dict | None = Field(default=None, description="Most recent minute aggregate.")
    fmv: float | None = Field(default=None, description="Fair market value (Business plans).")
    fmv_last_updated: datetime | None = Field(default=None, description="Last FMV calculation.")
    error: str | None = Field(default=None, description="Per-ticker error, if any.")
    message: str | None = Field(default=None, description="Per-ticker error message, if any.")


class MassiveUnifiedSnapshotFetcher(
    Fetcher[MassiveUnifiedSnapshotQueryParams, list[MassiveUnifiedSnapshotData]]
):
    """GET /v3/snapshot: one endpoint serving every asset class."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/snapshots/unified-snapshot",
        "rest/crypto/snapshots/unified-snapshot",
        "rest/forex/snapshots/unified-snapshot",
        "rest/indices/snapshots/unified-snapshot",
        "rest/options/snapshots/unified-snapshot",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveUnifiedSnapshotQueryParams:
        """Validate query params."""
        return MassiveUnifiedSnapshotQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveUnifiedSnapshotQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw snapshot rows."""
        params = api_params(
            query.model_dump(exclude={"limit"}),
            {"symbol": "ticker.any_of", "asset_type": "type"},
        )
        # None rather than a numeric default: the command runner passes defaults explicitly,
        # so "was limit given" cannot be read from model_fields_set.
        limit = query.limit or (min(len(query.symbol.split(",")), 250) if query.symbol else 10)
        params["limit"] = limit
        return await massive_get(credentials, "/v3/snapshot", params, limit=limit)

    @staticmethod
    def transform_data(
        query: MassiveUnifiedSnapshotQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveUnifiedSnapshotData]:
        """Map rows; Massive's ``ticker`` becomes ``symbol``."""
        out = []
        for r in data:
            r = dict(r)
            r["symbol"] = r.pop("ticker", None)
            r["fmv_last_updated"] = to_dt(r.get("fmv_last_updated"))
            out.append(MassiveUnifiedSnapshotData(**r))
        return out


class MassiveCryptoTradesQueryParams(QueryParams):
    """Massive Crypto Trades Query."""

    symbol: str = Field(description="Crypto pair, e.g. BTC-USD (qualified to X:BTCUSD).")
    date: str | None = Field(
        default=None, description="Trade date (YYYY-MM-DD) or nanosecond timestamp."
    )
    limit: int = Field(default=1000, description="Maximum number of trades to return.")


class MassiveCryptoTradeData(Data):
    """One crypto trade."""

    symbol: str = Field(description="Crypto pair, e.g. BTC-USD.")
    price: float = Field(description="Trade price in the pair's quote currency.")
    size: float | None = Field(default=None, description="Trade size.")
    timestamp: datetime | None = Field(default=None, description="Exchange timestamp.")
    received_timestamp: datetime | None = Field(default=None, description="Receipt by Massive.")
    conditions: list[int] | None = Field(default=None, description="Trade condition codes.")
    exchange: int | None = Field(default=None, description="Exchange ID.")
    id: str | None = Field(default=None, description="Exchange trade ID.")


class MassiveCryptoTradesFetcher(
    Fetcher[MassiveCryptoTradesQueryParams, list[MassiveCryptoTradeData]]
):
    """Tick-level crypto trades."""

    doc_endpoints: tuple[str, ...] = ("rest/crypto/trades/trades",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveCryptoTradesQueryParams:
        """Validate query params."""
        return MassiveCryptoTradesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveCryptoTradesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw trade rows."""
        params = {"timestamp": query.date, "order": "desc", "limit": min(query.limit, 50000)}
        return await massive_get(
            credentials,
            f"/v3/trades/{qualify_crypto(query.symbol)}",
            api_params(params),
            limit=query.limit,
        )

    @staticmethod
    def transform_data(
        query: MassiveCryptoTradesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCryptoTradeData]:
        """Map trade rows."""
        symbol = strip_prefix(qualify_crypto(query.symbol))
        return [
            MassiveCryptoTradeData(
                symbol=symbol,
                price=r["price"],
                size=r.get("size"),
                timestamp=to_dt(r.get("participant_timestamp")),
                received_timestamp=to_dt(r.get("received_timestamp")),
                conditions=r.get("conditions"),
                exchange=r.get("exchange"),
                id=r.get("id"),
            )
            for r in data
        ]
