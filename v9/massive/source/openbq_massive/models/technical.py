# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific stock technical indicators (SMA, EMA, RSI, MACD). Stocks only."""

from datetime import date as dateType
from datetime import datetime, timezone
from typing import Any, Literal

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Q, R
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field, field_validator

from openbq_massive.models._base import PassthroughFetcher, api_params
from openbq_massive.models._client import massive_get_object


class MassiveIndicatorQueryParams(QueryParams):
    """Indicator query shared by all indicators."""

    symbol: str = Field(description="Stock ticker symbol (case-sensitive upstream; upper-cased here).")
    start_date: dateType | None = Field(default=None, description="First date (timestamp.gte).")
    end_date: dateType | None = Field(default=None, description="Last date (timestamp.lte).")
    timespan: Literal["minute", "hour", "day", "week", "month", "quarter", "year"] = Field(
        default="day", description="Aggregate window size."
    )
    adjusted: bool = Field(default=True, description="Use split-adjusted aggregates.")
    series_type: Literal["open", "high", "low", "close"] = Field(
        default="close", description="Price used in the calculation."
    )
    order: Literal["asc", "desc"] = Field(default="desc", description="Order by timestamp.")
    limit: int = Field(default=100, ge=1, le=5000, description="Maximum rows (API maximum 5000).")

    @field_validator("symbol", mode="before")
    @classmethod
    def _stock_only(cls, v: str) -> str:
        v = v.upper()
        if v[:2] in ("X:", "C:", "I:", "O:"):
            raise OpenBBError(f"Technical indicators are stocks only; got {v}.")
        return v


class MassiveWindowQueryParams(MassiveIndicatorQueryParams):
    """SMA / EMA / RSI query."""

    window: int = Field(default=14, ge=1, description="Window size.")


class MassiveMacdQueryParams(MassiveIndicatorQueryParams):
    """MACD query."""

    short_window: int = Field(default=12, ge=1, description="Short window.")
    long_window: int = Field(default=26, ge=1, description="Long window.")
    signal_window: int = Field(default=9, ge=1, description="Signal-line window.")


class MassiveIndicatorData(Data):
    """Indicator value at a time."""

    date: datetime = Field(description="Timestamp of the value.")
    value: float = Field(description="Indicator value (for MACD, the MACD line).")

    @field_validator("date", mode="before")
    @classmethod
    def _ms(cls, v: Any) -> Any:
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc) if isinstance(v, int) else v


class MassiveMacdData(MassiveIndicatorData):
    """MACD value, signal line and histogram."""

    signal: float | None = Field(default=None, description="Signal line.")
    histogram: float | None = Field(default=None, description="MACD minus signal.")


class _IndicatorFetcher(PassthroughFetcher[Q, R]):
    """One implementation for every indicator; subclasses set ``path`` and their types."""

    @classmethod
    async def aextract_data(cls, query: Q, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return the indicator values (limit <= 5000 means one page)."""
        params = api_params(query.model_dump(), {"start_date": "timestamp.gte", "end_date": "timestamp.lte"})
        body = await massive_get_object(credentials, cls.path.format(symbol=params.pop("symbol")), params)
        if not (values := (body.get("results") or {}).get("values")):
            raise EmptyDataError()
        return values

    @classmethod
    def transform_data(cls, query: Q, data: list[dict], **kwargs: Any) -> list[Data]:
        """Map ``timestamp`` onto ``date``."""
        return [cls.data_type(date=r["timestamp"], **{k: v for k, v in r.items() if k != "timestamp"}) for r in data]


class MassiveSmaFetcher(_IndicatorFetcher[MassiveWindowQueryParams, list[MassiveIndicatorData]]):
    """Simple moving average."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/technical-indicators/simple-moving-average",)
    path = "/v1/indicators/sma/{symbol}"


class MassiveEmaFetcher(_IndicatorFetcher[MassiveWindowQueryParams, list[MassiveIndicatorData]]):
    """Exponential moving average."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/technical-indicators/exponential-moving-average",)
    path = "/v1/indicators/ema/{symbol}"


class MassiveRsiFetcher(_IndicatorFetcher[MassiveWindowQueryParams, list[MassiveIndicatorData]]):
    """Relative strength index."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/technical-indicators/relative-strength-index",)
    path = "/v1/indicators/rsi/{symbol}"


class MassiveMacdFetcher(_IndicatorFetcher[MassiveMacdQueryParams, list[MassiveMacdData]]):
    """Moving average convergence/divergence."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/technical-indicators/moving-average-convergence-divergence",)
    path = "/v1/indicators/macd/{symbol}"
