# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific aggregates: previous-day bar, daily market and ticker summaries.

No ODP standard model exists for these, so each is a Massive model that takes a
``market`` param; classes a given endpoint does not serve raise OpenBBError.
"""

from datetime import date as dateType
from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field

from openbq_massive.models._bars import QUALIFIERS, bar_rows, strip_prefix
from openbq_massive.models._client import massive_get, massive_get_object

_TZ = {"stocks": "ny", "options": "ny", "indices": "ny", "fx": "utc", "crypto": "utc"}
PREV_MARKETS = ("stocks", "options", "indices", "fx", "crypto")
SUMMARY_LOCALE = {"stocks": "us", "fx": "global", "crypto": "global"}
TICKER_SUMMARY_MARKETS = ("stocks", "crypto", "indices", "options")


def _market(market: str, allowed: tuple[str, ...] | dict, what: str) -> str:
    m = market.strip().lower()
    if m not in allowed:
        raise OpenBBError(
            f"Massive {what} does not serve market '{market}'. Use one of {list(allowed)}."
        )
    return m


class MassiveBarData(Data):
    """One aggregate bar (previous-day bar or daily market summary row)."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    date: dateType = Field(description="Bar date.")
    open: float | None = Field(default=None, description="Open price.")
    high: float | None = Field(default=None, description="High price.")
    low: float | None = Field(default=None, description="Low price.")
    close: float | None = Field(default=None, description="Close price.")
    volume: float | None = Field(default=None, description="Volume.")
    vwap: float | None = Field(default=None, description="Volume weighted average price.")
    transactions: int | None = Field(default=None, description="Number of transactions.")


class MassivePreviousDayBarQueryParams(QueryParams):
    """Previous-day bar query."""

    symbol: str = Field(description="Ticker symbol (unprefixed; BTC-USD, EURUSD, ^GSPC ok).")
    market: str = Field(default="stocks", description=f"One of {list(PREV_MARKETS)}.")
    adjusted: bool = Field(default=True, description="Return split-adjusted prices.")


class MassivePreviousDayBarFetcher(Fetcher[MassivePreviousDayBarQueryParams, list[MassiveBarData]]):
    """Previous trading day's OHLCV bar for stocks, options, indices, forex, crypto."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/aggregates/previous-day-bar",
        "rest/options/aggregates/previous-day-bar",
        "rest/indices/aggregates/previous-day-bar",
        "rest/forex/aggregates/previous-day-bar",
        "rest/crypto/aggregates/previous-day-bar",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassivePreviousDayBarQueryParams:
        return MassivePreviousDayBarQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs: Any) -> list[dict]:
        market = _market(query.market, PREV_MARKETS, "previous-day bar")
        ticker = QUALIFIERS[market](query.symbol)
        return await massive_get(
            credentials,
            f"/v2/aggs/ticker/{ticker}/prev",
            {"adjusted": str(query.adjusted).lower()},
        )

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs: Any) -> list[MassiveBarData]:
        tz = _TZ[query.market.strip().lower()]
        rows = bar_rows(data, "1d", tz)
        return [MassiveBarData(symbol=d.get("T"), **r) for d, r in zip(data, rows)]


class MassiveDailyMarketSummaryQueryParams(QueryParams):
    """Daily market summary (grouped daily bars) query."""

    market: str = Field(default="stocks", description=f"One of {list(SUMMARY_LOCALE)}.")
    date: dateType = Field(description="Trading date.")
    adjusted: bool = Field(default=True, description="Return split-adjusted prices.")


class MassiveDailyMarketSummaryFetcher(
    Fetcher[MassiveDailyMarketSummaryQueryParams, list[MassiveBarData]]
):
    """Daily bars for every ticker of a market (stocks, forex, crypto)."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/aggregates/daily-market-summary",
        "rest/forex/aggregates/daily-market-summary",
        "rest/crypto/aggregates/daily-market-summary",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveDailyMarketSummaryQueryParams:
        return MassiveDailyMarketSummaryQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs: Any) -> list[dict]:
        market = _market(query.market, SUMMARY_LOCALE, "daily market summary")
        path = (
            f"/v2/aggs/grouped/locale/{SUMMARY_LOCALE[market]}/market/{market}"
            f"/{query.date.isoformat()}"
        )
        return await massive_get(credentials, path, {"adjusted": str(query.adjusted).lower()})

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs: Any) -> list[MassiveBarData]:
        # Grouped rows carry the window end timestamp; the requested date is the bar date.
        rows = bar_rows(data, "1d", "utc")
        return [
            MassiveBarData(symbol=d.get("T"), **{**r, "date": query.date})
            for d, r in zip(data, rows)
        ]


class MassiveDailyTickerSummaryData(Data):
    """Open/close summary for one ticker and day."""

    symbol: str | None = Field(default=None, description="Ticker symbol.")
    date: dateType = Field(description="Trading date.")
    open: float | None = Field(default=None, description="Open price.")
    high: float | None = Field(default=None, description="High price.")
    low: float | None = Field(default=None, description="Low price.")
    close: float | None = Field(default=None, description="Close price.")
    volume: float | None = Field(default=None, description="Volume.")
    pre_market: float | None = Field(default=None, description="Pre-market open price.")
    after_hours: float | None = Field(default=None, description="After-hours close price.")


class MassiveDailyTickerSummaryQueryParams(QueryParams):
    """Daily ticker summary (open/close) query."""

    symbol: str = Field(description="Ticker symbol.")
    market: str = Field(default="stocks", description=f"One of {list(TICKER_SUMMARY_MARKETS)}.")
    date: dateType = Field(description="Trading date.")
    adjusted: bool = Field(default=True, description="Return split-adjusted prices.")


class MassiveDailyTickerSummaryFetcher(
    Fetcher[MassiveDailyTickerSummaryQueryParams, list[MassiveDailyTickerSummaryData]]
):
    """Open/close for stocks, crypto, indices and options (not forex)."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/aggregates/daily-ticker-summary",
        "rest/crypto/aggregates/daily-ticker-summary",
        "rest/indices/aggregates/daily-ticker-summary",
        "rest/options/aggregates/daily-ticker-summary",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveDailyTickerSummaryQueryParams:
        return MassiveDailyTickerSummaryQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs: Any) -> dict:
        market = _market(query.market, TICKER_SUMMARY_MARKETS, "daily ticker summary")
        ticker = QUALIFIERS[market](query.symbol)
        day = query.date.isoformat()
        if market == "crypto":
            pair = strip_prefix(ticker)
            if "-" not in pair:
                raise OpenBBError(f"Cannot split crypto pair '{query.symbol}'; use BASE-QUOTE.")
            base, quote = pair.split("-", 1)
            path = f"/v1/open-close/crypto/{base}/{quote}/{day}"
        else:
            path = f"/v1/open-close/{ticker}/{day}"
        return await massive_get_object(
            credentials, path, {"adjusted": str(query.adjusted).lower()}
        )

    @staticmethod
    def transform_data(query, data: dict, **kwargs: Any) -> list[MassiveDailyTickerSummaryData]:
        return [
            MassiveDailyTickerSummaryData(
                symbol=data.get("symbol"),
                date=query.date,
                open=data.get("open"),
                high=data.get("high"),
                low=data.get("low"),
                close=data.get("close"),
                volume=data.get("volume"),
                pre_market=data.get("preMarket"),
                after_hours=data.get("afterHours"),
            )
        ]
