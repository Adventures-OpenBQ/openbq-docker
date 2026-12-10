# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive stock/crypto snapshots: shared row mapper, MarketSnapshots, CryptoSnapshot."""

from datetime import datetime, timezone
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.standard_models.market_snapshots import (
    MarketSnapshotsData,
    MarketSnapshotsQueryParams,
)
from pydantic import Field

from openbq_massive.models._bars import qualify_crypto, strip_prefix
from openbq_massive.models._client import massive_get_object


def to_dt(value: int | None, unit: str = "ns") -> datetime | None:
    """Epoch (ns or ms) -> tz-aware UTC datetime."""
    if value is None:
        return None
    return datetime.fromtimestamp(value / (1e9 if unit == "ns" else 1e3), tz=timezone.utc)


def snapshot_fields(t: dict) -> dict:
    """Map a Massive snapshot ticker block to standard field names.

    Massive's ``todaysChangePerc`` is in percent points; ODP wants a normalized fraction.
    """
    day, prev = t.get("day") or {}, t.get("prevDay") or {}
    perc = t.get("todaysChangePerc")
    return {
        "open": day.get("o"),
        "high": day.get("h"),
        "low": day.get("l"),
        "close": day.get("c"),
        "volume": day.get("v"),
        "prev_close": prev.get("c"),
        "change": t.get("todaysChange"),
        "change_percent": None if perc is None else perc / 100,
    }


class MassiveMarketSnapshotsQueryParams(MarketSnapshotsQueryParams):
    """Massive Market Snapshots Query."""

    symbol: str | None = Field(
        default=None, description="Comma separated tickers; omit for the whole market."
    )
    include_otc: bool = Field(default=False, description="Include OTC securities.")


class MassiveMarketSnapshotsFetcher(
    Fetcher[MassiveMarketSnapshotsQueryParams, list[MarketSnapshotsData]]
):
    """US stocks full-market snapshot."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/snapshots/full-market-snapshot",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveMarketSnapshotsQueryParams:
        """Validate query params."""
        return MassiveMarketSnapshotsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveMarketSnapshotsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw ticker blocks."""
        params = {
            "tickers": query.symbol.upper().replace(" ", "") if query.symbol else None,
            "include_otc": str(query.include_otc).lower() if query.include_otc else None,
        }
        body = await massive_get_object(
            credentials, "/v2/snapshot/locale/us/markets/stocks/tickers", params
        )
        return body.get("tickers") or []

    @staticmethod
    def transform_data(
        query: MassiveMarketSnapshotsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MarketSnapshotsData]:
        """Map snapshots to the standard model."""
        return [
            MarketSnapshotsData(symbol=t["ticker"], **snapshot_fields(t)) for t in data
        ]


class MassiveCryptoSnapshotQueryParams(QueryParams):
    """Massive Crypto Snapshot Query."""

    symbol: str | None = Field(
        default=None, description="Comma separated pairs (BTC-USD); omit for all."
    )


class MassiveCryptoSnapshotData(Data):
    """Massive Crypto Snapshot Data."""

    symbol: str = Field(description="Symbol (BTC-USD).")
    open: float | None = Field(default=None, description="Day open.")
    high: float | None = Field(default=None, description="Day high.")
    low: float | None = Field(default=None, description="Day low.")
    close: float | None = Field(default=None, description="Day close.")
    volume: float | None = Field(default=None, description="Day volume.")
    prev_close: float | None = Field(default=None, description="Previous day close.")
    change: float | None = Field(default=None, description="Change from previous close.")
    change_percent: float | None = Field(
        default=None,
        description="Change from previous close, as a normalized percent.",
        json_schema_extra={"x-unit_measurement": "percent", "x-frontend_multiply": 100},
    )
    price: float | None = Field(default=None, description="Last trade price.")
    size: float | None = Field(default=None, description="Last trade size.")
    exchange: int | None = Field(default=None, description="Last trade exchange ID.")
    timestamp: datetime | None = Field(default=None, description="Last trade time.")


class MassiveCryptoSnapshotFetcher(
    Fetcher[MassiveCryptoSnapshotQueryParams, list[MassiveCryptoSnapshotData]]
):
    """Crypto full-market snapshot."""

    doc_endpoints: tuple[str, ...] = ("rest/crypto/snapshots/full-market-snapshot",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveCryptoSnapshotQueryParams:
        """Validate query params."""
        return MassiveCryptoSnapshotQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveCryptoSnapshotQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw ticker blocks."""
        tickers = (
            ",".join(qualify_crypto(s) for s in query.symbol.split(",") if s.strip())
            if query.symbol
            else None
        )
        body = await massive_get_object(
            credentials,
            "/v2/snapshot/locale/global/markets/crypto/tickers",
            {"tickers": tickers},
        )
        return body.get("tickers") or []

    @staticmethod
    def transform_data(
        query: MassiveCryptoSnapshotQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCryptoSnapshotData]:
        """Map snapshots to the Massive crypto model (trade time is in ms)."""
        out = []
        for t in data:
            lt = t.get("lastTrade") or {}
            out.append(
                MassiveCryptoSnapshotData(
                    symbol=strip_prefix(t["ticker"]),
                    price=lt.get("p"),
                    size=lt.get("s"),
                    exchange=lt.get("x"),
                    timestamp=to_dt(lt.get("t"), "ms"),
                    **snapshot_fields(t),
                )
            )
        return out
