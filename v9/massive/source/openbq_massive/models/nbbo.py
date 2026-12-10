# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive stock NBBO quotes (historical quotes endpoint)."""

from datetime import datetime
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.equity_nbbo import (
    EquityNBBOData,
    EquityNBBOQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get
from openbq_massive.models.snapshots import to_dt


class MassiveEquityNBBOQueryParams(EquityNBBOQueryParams):
    """Massive Equity NBBO Query."""

    date: str | None = Field(
        default=None, description="Quote date (YYYY-MM-DD) or nanosecond timestamp."
    )
    limit: int = Field(default=1000, description="Maximum number of quotes to return.")


class MassiveEquityNBBOData(EquityNBBOData):
    """Massive Equity NBBO Data."""

    timestamp: datetime | None = Field(default=None, description="SIP timestamp of the quote.")
    conditions: list[int] | None = Field(default=None, description="Quote condition codes.")
    indicators: list[int] | None = Field(default=None, description="Quote indicator codes.")
    sequence_number: int | None = Field(default=None, description="Sequence number.")


class MassiveEquityNBBOFetcher(
    Fetcher[MassiveEquityNBBOQueryParams, list[MassiveEquityNBBOData]]
):
    """Historical NBBO quotes."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/trades-quotes/quotes",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEquityNBBOQueryParams:
        """Validate query params."""
        return MassiveEquityNBBOQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEquityNBBOQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw quote rows."""
        params = {"timestamp": query.date, "order": "desc", "limit": min(query.limit, 50000)}
        return await massive_get(
            credentials, f"/v3/quotes/{query.symbol}", params, limit=query.limit
        )

    @staticmethod
    def transform_data(
        query: MassiveEquityNBBOQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveEquityNBBOData]:
        """Map quote rows (exchange IDs become strings)."""
        required = ("ask_price", "ask_size", "ask_exchange", "bid_price", "bid_size", "bid_exchange")
        return [
            MassiveEquityNBBOData(
                ask=r.get("ask_price"),
                ask_size=r.get("ask_size"),
                ask_exchange=str(r.get("ask_exchange")),
                bid=r.get("bid_price"),
                bid_size=r.get("bid_size"),
                bid_exchange=str(r.get("bid_exchange")),
                timestamp=to_dt(r.get("sip_timestamp")),
                conditions=r.get("conditions"),
                indicators=r.get("indicators"),
                sequence_number=r.get("sequence_number"),
            )
            for r in data
            if all(r.get(k) is not None for k in required)  # standard model requires these
        ]
