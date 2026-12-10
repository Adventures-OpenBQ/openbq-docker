# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive Currency Historical Price Model."""

from typing import Any, Literal

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.currency_historical import (
    CurrencyHistoricalData,
    CurrencyHistoricalQueryParams,
)
from openbb_core.provider.utils.descriptions import QUERY_DESCRIPTIONS
from pydantic import Field

from openbq_massive.models._bars import (
    INTERVAL_CHOICES,
    aggs_bars,
    bar_rows,
    default_window,
    qualify_forex,
)


class MassiveCurrencyHistoricalQueryParams(CurrencyHistoricalQueryParams):
    """Massive Currency Historical Price Query."""

    __json_schema_extra__ = {"interval": {"choices": INTERVAL_CHOICES}}

    interval: Literal["1m", "2m", "5m", "15m", "30m", "90m", "1h", "1d", "1W", "1M"] = Field(
        default="1d", description=QUERY_DESCRIPTIONS.get("interval", "")
    )


class MassiveCurrencyHistoricalData(CurrencyHistoricalData):
    """Massive Currency Historical Price Data."""

    transactions: int | None = Field(default=None, description="Number of transactions in the bar.")


class MassiveCurrencyHistoricalFetcher(
    Fetcher[MassiveCurrencyHistoricalQueryParams, list[MassiveCurrencyHistoricalData]]
):
    """Extract and transform currency bars from Massive aggregates."""

    doc_endpoints: tuple[str, ...] = ("rest/forex/aggregates/custom-bars",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveCurrencyHistoricalQueryParams:
        """Default to a 1-year window."""
        return MassiveCurrencyHistoricalQueryParams(**default_window(params))

    @staticmethod
    async def aextract_data(
        query: MassiveCurrencyHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw aggregate rows."""
        return await aggs_bars(
            credentials,
            qualify_forex(query.symbol),
            query.interval,
            query.start_date,
            query.end_date,
        )

    @staticmethod
    def transform_data(
        query: MassiveCurrencyHistoricalQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCurrencyHistoricalData]:
        """Map aggregate rows to the standard model."""
        rows = bar_rows(data, query.interval, "utc")
        return [MassiveCurrencyHistoricalData.model_validate(r) for r in rows]
