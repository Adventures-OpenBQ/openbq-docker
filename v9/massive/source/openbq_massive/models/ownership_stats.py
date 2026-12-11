# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive float, short volume and (Massive-specific) short interest."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.standard_models.share_statistics import (
    ShareStatisticsData,
    ShareStatisticsQueryParams,
)
from openbb_core.provider.standard_models.short_volume import (
    ShortVolumeData,
    ShortVolumeQueryParams,
)
from pydantic import Field, NonNegativeInt, field_validator

from openbq_massive.models._client import massive_get


class MassiveShareStatisticsFetcher(Fetcher[ShareStatisticsQueryParams, list[ShareStatisticsData]]):
    """Free float (latest). Massive does not provide shares outstanding."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/float",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> ShareStatisticsQueryParams:
        """Validate query params."""
        return ShareStatisticsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: ShareStatisticsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return float rows."""
        return await massive_get(credentials, "/stocks/vX/float", {"ticker": query.symbol}, limit=1)

    @staticmethod
    def transform_data(
        query: ShareStatisticsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[ShareStatisticsData]:
        """Shares go to float_shares; the percent becomes the standard fractional free_float."""
        pct = lambda r: None if r.get("free_float_percent") is None else r["free_float_percent"] / 100  # noqa: E731
        return [
            ShareStatisticsData(
                symbol=r["ticker"],
                date=r.get("effective_date"),
                float_shares=r.get("free_float"),
                free_float=pct(r),
            )
            for r in data
        ]


class MassiveShortVolumeQueryParams(ShortVolumeQueryParams):
    """Massive Short Volume Query."""

    limit: NonNegativeInt = Field(default=100, description="Maximum number of days to return.")

    @field_validator("symbol", mode="before", check_fields=False)
    @classmethod
    def to_upper(cls, v: str):
        """Convert field to uppercase."""
        return v.upper()


def _whole(v: Any) -> Any:
    return round(v) if isinstance(v, float) else v


class MassiveShortVolumeFetcher(Fetcher[MassiveShortVolumeQueryParams, list[ShortVolumeData]]):
    """Daily FINRA off-exchange short sale volume."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/short-volume",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveShortVolumeQueryParams:
        """Validate query params."""
        return MassiveShortVolumeQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveShortVolumeQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return short volume rows, newest first."""
        return await massive_get(
            credentials,
            "/stocks/v1/short-volume",
            {"ticker": query.symbol, "sort": "date.desc", "limit": min(query.limit or 100, 50000)},
            limit=query.limit or None,
        )

    @staticmethod
    def transform_data(
        query: MassiveShortVolumeQueryParams, data: list[dict], **kwargs: Any
    ) -> list[ShortVolumeData]:
        """Map rows to the standard model; per-venue columns pass through."""
        drop = {"ticker", "exempt_volume"}
        # Massive reports fractional share counts; the standard model wants whole shares.
        whole = {"short_volume", "total_volume"}
        return [
            ShortVolumeData(
                short_exempt_volume=_whole(r.get("exempt_volume")),
                **{k: (_whole(v) if k in whole else v) for k, v in r.items() if k not in drop and v is not None},
            )
            for r in data
        ]


# --- Massive-specific: the standard EquityShortInterest needs 5 fields Massive lacks.


class MassiveShortInterestQueryParams(QueryParams):
    """Massive Short Interest Query."""

    symbol: str = Field(description="Symbol to get data for.")
    limit: NonNegativeInt = Field(default=100, description="Maximum number of settlement dates.")

    @field_validator("symbol", mode="before", check_fields=False)
    @classmethod
    def to_upper(cls, v: str):
        """Convert field to uppercase."""
        return v.upper()


class MassiveShortInterestData(Data):
    """Massive Short Interest Data."""

    symbol: str = Field(description="Symbol representing the entity requested in the data.")
    settlement_date: dateType = Field(description="FINRA settlement date.")
    short_interest: int | None = Field(default=None, description="Shares sold short, not yet covered.")
    avg_daily_volume: int | None = Field(default=None, description="Average daily volume.")
    days_to_cover: float | None = Field(default=None, description="short_interest / avg_daily_volume.")


class MassiveShortInterestFetcher(
    Fetcher[MassiveShortInterestQueryParams, list[MassiveShortInterestData]]
):
    """Bi-monthly FINRA short interest."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/short-interest",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveShortInterestQueryParams:
        """Validate query params."""
        return MassiveShortInterestQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveShortInterestQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return short interest rows, newest first."""
        return await massive_get(
            credentials,
            "/stocks/v1/short-interest",
            {"ticker": query.symbol, "sort": "settlement_date.desc", "limit": min(query.limit or 100, 50000)},
            limit=query.limit or None,
        )

    @staticmethod
    def transform_data(
        query: MassiveShortInterestQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveShortInterestData]:
        """Validate rows."""
        return [MassiveShortInterestData(symbol=r["ticker"], **{k: v for k, v in r.items() if k != "ticker"}) for r in data]
