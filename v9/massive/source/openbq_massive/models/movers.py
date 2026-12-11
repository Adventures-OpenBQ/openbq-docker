# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive stock top market movers (gainers / losers)."""

from typing import Any, Literal

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.market_movers import (
    MarketMoversData,
    MarketMoversQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get_object
from openbq_massive.models.snapshots import snapshot_fields


class MassiveMarketMoversQueryParams(MarketMoversQueryParams):
    """Massive Market Movers Query."""

    __json_schema_extra__ = {"direction": {"choices": ["gainers", "losers"]}}

    direction: Literal["gainers", "losers"] = Field(
        default="gainers", description="Top gainers or top losers."
    )
    include_otc: bool = Field(default=False, description="Include OTC securities.")


class MassiveMarketMoversFetcher(
    Fetcher[MassiveMarketMoversQueryParams, list[MarketMoversData]]
):
    """Top 20 US stock gainers or losers."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/snapshots/top-market-movers",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveMarketMoversQueryParams:
        """Validate query params."""
        return MassiveMarketMoversQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveMarketMoversQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw ticker blocks."""
        body = await massive_get_object(
            credentials,
            f"/v2/snapshot/locale/us/markets/stocks/{query.direction}",
            {"include_otc": "true" if query.include_otc else None},
        )
        return body.get("tickers") or []

    @staticmethod
    def transform_data(
        query: MassiveMarketMoversQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MarketMoversData]:
        """Map to the standard model; rows without a price/change cannot fill required fields."""
        out = []
        for t in data:
            f = snapshot_fields(t)
            price = (t.get("lastTrade") or {}).get("p") or f["close"]
            if price is None or f["change"] is None or f["change_percent"] is None:
                continue
            out.append(
                MarketMoversData(
                    symbol=t["ticker"],
                    price=price,
                    change=f["change"],
                    change_percent=f["change_percent"],
                )
            )
        return out
