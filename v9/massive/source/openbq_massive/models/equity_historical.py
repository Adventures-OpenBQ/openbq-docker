# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive Equity Historical Price Model."""

from typing import Any, Literal

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.equity_historical import (
    EquityHistoricalData,
    EquityHistoricalQueryParams,
)
from openbb_core.provider.utils.descriptions import QUERY_DESCRIPTIONS
from pydantic import Field

from openbq_massive.models._bars import (
    INTERVAL_CHOICES,
    aggs_bars,
    bar_rows,
    default_window,
    qualify_equity,
)


class MassiveEquityHistoricalQueryParams(EquityHistoricalQueryParams):
    """Massive Equity Historical Price Query."""

    __json_schema_extra__ = {"interval": {"choices": INTERVAL_CHOICES}}

    interval: Literal["1m", "2m", "5m", "15m", "30m", "90m", "1h", "1d", "1W", "1M"] = Field(
        default="1d", description=QUERY_DESCRIPTIONS.get("interval", "")
    )
    adjusted: bool = Field(default=True, description="Return split-adjusted prices.")


class MassiveEquityHistoricalData(EquityHistoricalData):
    """Massive Equity Historical Price Data."""

    transactions: int | None = Field(default=None, description="Number of transactions in the bar.")


class MassiveEquityHistoricalFetcher(
    Fetcher[MassiveEquityHistoricalQueryParams, list[MassiveEquityHistoricalData]]
):
    """Extract and transform equity bars from Massive aggregates."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/aggregates/custom-bars",
        "rest/indices/aggregates/custom-bars",
        "rest/options/aggregates/custom-bars",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEquityHistoricalQueryParams:
        """Default to a 1-year window."""
        return MassiveEquityHistoricalQueryParams(**default_window(params))

    @staticmethod
    async def aextract_data(
        query: MassiveEquityHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw aggregate rows."""
        return await aggs_bars(
            credentials,
            qualify_equity(query.symbol),
            query.interval,
            query.start_date,
            query.end_date,
            adjusted=query.adjusted,
        )

    @staticmethod
    def transform_data(
        query: MassiveEquityHistoricalQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveEquityHistoricalData]:
        """Map aggregate rows to the standard model."""
        rows = bar_rows(data, query.interval, "ny")
        return [MassiveEquityHistoricalData.model_validate(r) for r in rows]
