# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive Crypto Historical Price Model."""

from typing import Any, Literal

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.crypto_historical import (
    CryptoHistoricalData,
    CryptoHistoricalQueryParams,
)
from openbb_core.provider.utils.descriptions import QUERY_DESCRIPTIONS
from pydantic import Field

from openbq_massive.models._bars import (
    INTERVAL_CHOICES,
    aggs_bars,
    bar_rows,
    default_window,
    qualify_crypto,
)


class MassiveCryptoHistoricalQueryParams(CryptoHistoricalQueryParams):
    """Massive Crypto Historical Price Query."""

    __json_schema_extra__ = {"interval": {"choices": INTERVAL_CHOICES}}

    interval: Literal["1m", "2m", "5m", "15m", "30m", "90m", "1h", "1d", "1W", "1M"] = Field(
        default="1d", description=QUERY_DESCRIPTIONS.get("interval", "")
    )


class MassiveCryptoHistoricalData(CryptoHistoricalData):
    """Massive Crypto Historical Price Data."""

    transactions: int | None = Field(default=None, description="Number of transactions in the bar.")


class MassiveCryptoHistoricalFetcher(
    Fetcher[MassiveCryptoHistoricalQueryParams, list[MassiveCryptoHistoricalData]]
):
    """Extract and transform crypto bars from Massive aggregates."""

    doc_endpoints: tuple[str, ...] = ("rest/crypto/aggregates/custom-bars",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveCryptoHistoricalQueryParams:
        """Default to a 1-year window."""
        return MassiveCryptoHistoricalQueryParams(**default_window(params))

    @staticmethod
    async def aextract_data(
        query: MassiveCryptoHistoricalQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return raw aggregate rows."""
        return await aggs_bars(
            credentials,
            qualify_crypto(query.symbol),
            query.interval,
            query.start_date,
            query.end_date,
        )

    @staticmethod
    def transform_data(
        query: MassiveCryptoHistoricalQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCryptoHistoricalData]:
        """Map aggregate rows to the standard model."""
        rows = bar_rows(data, query.interval, "utc")
        return [MassiveCryptoHistoricalData.model_validate(r) for r in rows]
