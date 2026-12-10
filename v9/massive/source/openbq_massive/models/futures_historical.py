# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive Futures Historical Price Model (flat /futures/v1/aggs endpoint)."""

from datetime import date as dateType
from datetime import datetime, timezone
from typing import Any, Literal

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.futures_historical import (
    FuturesHistoricalData,
    FuturesHistoricalQueryParams,
)
from openbb_core.provider.utils.descriptions import QUERY_DESCRIPTIONS
from pydantic import Field

from openbq_massive.models._bars import default_window, futures_aggs


class MassiveFuturesHistoricalQueryParams(FuturesHistoricalQueryParams):
    """Massive Futures Historical Price Query."""

    # Futures has its own resolution names (_bars.futures_aggs): six widths only.
    __json_schema_extra__ = {"interval": {"choices": ["1m", "5m", "1h", "1d", "1W", "1M"]}}

    interval: Literal["1m", "5m", "1h", "1d", "1W", "1M"] = Field(
        default="1d", description=QUERY_DESCRIPTIONS.get("interval", "")
    )


class MassiveFuturesHistoricalData(FuturesHistoricalData):
    """Massive Futures Historical Price Data."""

    settlement_price: float | None = Field(
        default=None, description="Settlement price (session and longer bars only)."
    )
    transactions: int | None = Field(default=None, description="Number of transactions in the bar.")


class MassiveFuturesHistoricalFetcher(
    Fetcher[MassiveFuturesHistoricalQueryParams, list[MassiveFuturesHistoricalData]]
):
    """Extract and transform futures bars from Massive."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/aggregates",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveFuturesHistoricalQueryParams:
        """Default to a 1-year window."""
        return MassiveFuturesHistoricalQueryParams(**default_window(params))

    @staticmethod
    async def aextract_data(
        query: MassiveFuturesHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw futures aggregate rows."""
        if query.expiration:
            raise OpenBBError(
                "Massive futures tickers already encode the expiry (e.g. ESZ4);"
                " 'expiration' is not supported."
            )
        return await futures_aggs(
            credentials, query.symbol, query.interval, query.start_date, query.end_date
        )

    @staticmethod
    def transform_data(
        query: MassiveFuturesHistoricalQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveFuturesHistoricalData]:
        """Session+ bars are dated by trading date; intraday bars by UTC window start."""
        out = []
        for r in data:
            if query.interval in ("1d", "1W", "1M"):
                when = dateType.fromisoformat(r["session_end_date"])
            else:
                when = datetime.fromtimestamp(r["window_start"] / 1e9, tz=timezone.utc)
            out.append(
                MassiveFuturesHistoricalData(
                    date=when,
                    open=r.get("open"),
                    high=r.get("high"),
                    low=r.get("low"),
                    close=r.get("close"),
                    volume=r.get("volume"),
                    settlement_price=r.get("settlement_price"),
                    transactions=r.get("transactions"),
                )
            )
        return out
