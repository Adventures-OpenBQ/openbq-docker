# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive futures reference data (/futures/v1/...).

FuturesInstruments (products) and FuturesInfo (contracts) satisfy the standard models;
the rest (schedules, snapshot, trades, quotes, market status, exchanges) are Massive-specific.
Futures bars live in futures_historical.py.
"""

from datetime import date as dateType
from datetime import datetime, timezone
from typing import Any, ClassVar

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Q, R
from openbb_core.provider.abstract.query_params import QueryParams
from openbb_core.provider.standard_models.futures_info import (
    FuturesInfoData,
    FuturesInfoQueryParams,
)
from openbb_core.provider.standard_models.futures_instruments import (
    FuturesInstrumentsData,
    FuturesInstrumentsQueryParams,
)
from pydantic import Field, field_validator

from openbq_massive.models._base import PassthroughFetcher


def _ns_to_datetime(v: Any) -> Any:
    """Nanosecond epoch ints become UTC datetimes; anything else passes through."""
    return datetime.fromtimestamp(v / 1e9, tz=timezone.utc) if isinstance(v, int) else v


class _Upper(QueryParams):
    """Upper-cases ``symbol``."""

    @field_validator("symbol", mode="before", check_fields=False)
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else None


# --- query params ------------------------------------------------------------


class MassiveFuturesInstrumentsQueryParams(FuturesInstrumentsQueryParams):
    """Futures products query."""

    product_code: str | None = Field(default=None, description="Product code, e.g. ES.")
    name: str | None = Field(default=None, description="Full product name.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC, e.g. XCME.")
    sector: str | None = Field(default=None, description="Product sector.")
    asset_class: str | None = Field(default=None, description="Product asset class.")
    type: str | None = Field(default=None, description="'single' or 'combo'.")
    date: dateType | None = Field(default=None, description="Point-in-time product set for this date.")
    limit: int = Field(default=100, description="Maximum rows.")


class MassiveFuturesInfoQueryParams(_Upper, FuturesInfoQueryParams):
    """Futures contracts query."""

    symbol: str | None = Field(default=None, description="Contract ticker, e.g. ESZ6.")
    product_code: str | None = Field(default=None, description="Product code, e.g. ES.")
    date: dateType | None = Field(default=None, description="Point-in-time contract definitions for this date.")
    active: bool | None = Field(default=None, description="Only contracts tradeable on the date.")
    limit: int = Field(default=100, description="Maximum rows.")


class MassiveFuturesSchedulesQueryParams(QueryParams):
    """Trading schedule query."""

    product_code: str | None = Field(default=None, description="Product code, e.g. ES.")
    session_end_date: dateType | None = Field(default=None, description="Trading date.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC.")
    limit: int = Field(default=100, description="Maximum rows.")


class MassiveFuturesSnapshotQueryParams(_Upper):
    """Contract snapshot query."""

    symbol: str | None = Field(default=None, description="Contract ticker, e.g. ESZ6.")
    product_code: str | None = Field(default=None, description="Product code, e.g. ES.")
    limit: int = Field(default=100, description="Maximum rows.")


class MassiveFuturesTicksQueryParams(_Upper):
    """Trades / quotes query for one contract."""

    symbol: str = Field(description="Contract ticker, e.g. GCJ5.")
    timestamp: str | None = Field(default=None, description="Exact time: ns epoch, YYYY-MM-DD or ISO 8601.")
    session_end_date: dateType | None = Field(default=None, description="Trading date.")
    limit: int = Field(default=100, description="Maximum rows.")


class MassiveFuturesMarketStatusQueryParams(QueryParams):
    """Market status query."""

    product_code: str | None = Field(default=None, description="Product code, e.g. ES.")
    limit: int = Field(default=10, description="Maximum rows.")


class MassiveFuturesExchangesQueryParams(QueryParams):
    """Exchanges query."""

    limit: int = Field(default=100, description="Maximum rows.")


# --- data --------------------------------------------------------------------


class MassiveFuturesInstrumentsData(FuturesInstrumentsData):
    """One futures product."""

    product_code: str | None = Field(default=None, description="Product code.")
    name: str | None = Field(default=None, description="Full product name.")
    date: dateType | None = Field(default=None, description="Point-in-time date.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC.")
    clearing_venue: str | None = Field(default=None, description="Clearing house identifier.")
    clearing_symbol: str | None = Field(default=None, description="Clearing symbol.")
    sector: str | None = Field(default=None, description="Sector.")
    sub_sector: str | None = Field(default=None, description="Sub-sector.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    asset_sub_class: str | None = Field(default=None, description="Asset sub-class.")
    type: str | None = Field(default=None, description="'single' or 'combo'.")
    strategy_type: str | None = Field(default=None, description="Combo strategy type.")
    price_quotation: str | None = Field(default=None, description="How prices are quoted.")
    unit_of_measure: str | None = Field(default=None, description="Unit of measure.")
    unit_of_measure_qty: float | None = Field(default=None, description="Unit of measure quantity.")
    trade_currency_code: str | None = Field(default=None, description="Trading currency.")
    settlement_currency_code: str | None = Field(default=None, description="Settlement currency.")
    settlement_method: str | None = Field(default=None, description="Settlement method.")
    settlement_type: str | None = Field(default=None, description="Settlement type.")
    provider_id: str | None = Field(default=None, description="Massive product identifier.")
    last_updated: datetime | None = Field(default=None, description="Last updated.")


class MassiveFuturesInfoData(FuturesInfoData):
    """One futures contract (``symbol`` is Massive's contract ticker)."""

    name: str | None = Field(default=None, description="Contract name.")
    product_code: str | None = Field(default=None, description="Product code.")
    date: dateType | None = Field(default=None, description="Point-in-time date.")
    active: bool | None = Field(default=None, description="Tradeable on the date.")
    type: str | None = Field(default=None, description="'single' or 'combo'.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC.")
    group_code: str | None = Field(default=None, description="CME Globex group code.")
    first_trade_date: dateType | None = Field(default=None, description="First trade date.")
    last_trade_date: dateType | None = Field(default=None, description="Last trade date.")
    settlement_date: dateType | None = Field(default=None, description="Settlement date.")
    days_to_maturity: int | None = Field(default=None, description="Calendar days to final settlement.")
    trade_tick_size: float | None = Field(default=None, description="Trade tick size.")
    spread_tick_size: float | None = Field(default=None, description="Spread tick size.")
    settlement_tick_size: float | None = Field(default=None, description="Settlement tick size.")
    min_order_quantity: int | None = Field(default=None, description="Minimum order quantity.")
    max_order_quantity: int | None = Field(default=None, description="Maximum order quantity.")
    provider_id: str | None = Field(default=None, description="Massive contract identifier.")
    provider_product_id: str | None = Field(default=None, description="Massive product identifier.")


class MassiveFuturesSchedulesData(Data):
    """One trading-session event."""

    product_code: str | None = Field(default=None, description="Product code.")
    product_name: str | None = Field(default=None, description="Product name.")
    event: str | None = Field(default=None, description="Session event type.")
    timestamp: datetime | None = Field(default=None, description="Event time.")
    session_end_date: dateType | None = Field(default=None, description="Trading date.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC.")


class MassiveFuturesSnapshotData(Data):
    """Snapshot of one contract (nested objects are kept as returned)."""

    symbol: str | None = Field(default=None, description="Contract ticker.")
    product_code: str | None = Field(default=None, description="Product code.")
    details: dict[str, Any] | None = Field(default=None, description="Contract details.")
    session: dict[str, Any] | None = Field(default=None, description="Session OHLC, change and settlement.")
    last_minute: dict[str, Any] | None = Field(default=None, description="Last minute bar.")
    last_trade: dict[str, Any] | None = Field(default=None, description="Last trade.")
    last_quote: dict[str, Any] | None = Field(default=None, description="Last quote.")


class _TickData(Data):
    """Fields shared by trades and quotes."""

    symbol: str | None = Field(default=None, description="Contract ticker.")
    timestamp: datetime | None = Field(default=None, description="Exchange time.")
    session_end_date: dateType | None = Field(default=None, description="Trading date.")
    sequence_number: int | None = Field(default=None, description="Exchange sequence number.")
    report_sequence: int | None = Field(default=None, description="Reporting sequence number.")
    channel: int | None = Field(default=None, description="CME multicast channel.")

    _ts = field_validator("timestamp", mode="before")(_ns_to_datetime)


class MassiveFuturesTradesData(_TickData):
    """One futures trade."""

    price: float | None = Field(default=None, description="Trade price.")
    size: int | None = Field(default=None, description="Contracts traded.")


class MassiveFuturesQuotesData(_TickData):
    """One futures quote."""

    bid_price: float | None = Field(default=None, description="Bid price.")
    bid_size: int | None = Field(default=None, description="Bid size.")
    bid_timestamp: datetime | None = Field(default=None, description="Bid time.")
    ask_price: float | None = Field(default=None, description="Ask price.")
    ask_size: int | None = Field(default=None, description="Ask size.")
    ask_timestamp: datetime | None = Field(default=None, description="Ask time.")

    _bid_ask_ts = field_validator("bid_timestamp", "ask_timestamp", mode="before")(_ns_to_datetime)


class MassiveFuturesMarketStatusData(Data):
    """Current market status of a product."""

    product_code: str | None = Field(default=None, description="Product code.")
    name: str | None = Field(default=None, description="Product name.")
    market_event: str | None = Field(default=None, description="Current market status.")
    timestamp: datetime | None = Field(default=None, description="Event time.")
    session_end_date: dateType | None = Field(default=None, description="Trading date.")
    trading_venue: str | None = Field(default=None, description="Trading venue MIC.")


class MassiveFuturesExchangesData(Data):
    """One futures exchange."""

    id: str | None = Field(default=None, description="Exchange identifier.")
    name: str | None = Field(default=None, description="Official name.")
    acronym: str | None = Field(default=None, description="Acronym, e.g. CME.")
    mic: str | None = Field(default=None, description="Market identifier code.")
    operating_mic: str | None = Field(default=None, description="Operating MIC.")
    locale: str | None = Field(default=None, description="Locale.")
    type: str | None = Field(default=None, description="Venue type.")
    url: str | None = Field(default=None, description="Website.")


# --- fetchers ----------------------------------------------------------------


class _FuturesFetcher(PassthroughFetcher[Q, R]):
    """Futures passthrough: Massive's ``ticker`` is the query's ``symbol``."""

    rename: ClassVar[dict[str, str]] = {"symbol": "ticker"}


class MassiveFuturesInstrumentsFetcher(
    _FuturesFetcher[MassiveFuturesInstrumentsQueryParams, list[MassiveFuturesInstrumentsData]]
):
    """Futures products (standard FuturesInstruments)."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/products",)
    path, page_max = "/futures/v1/products", 50000


class MassiveFuturesInfoFetcher(_FuturesFetcher[MassiveFuturesInfoQueryParams, list[MassiveFuturesInfoData]]):
    """Futures contracts (standard FuturesInfo)."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/contracts",)
    path = "/futures/v1/contracts"


class MassiveFuturesSchedulesFetcher(
    _FuturesFetcher[MassiveFuturesSchedulesQueryParams, list[MassiveFuturesSchedulesData]]
):
    """Futures trading schedules."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/schedules",)
    path = "/futures/v1/schedules"


class MassiveFuturesSnapshotFetcher(
    _FuturesFetcher[MassiveFuturesSnapshotQueryParams, list[MassiveFuturesSnapshotData]]
):
    """Futures contract snapshots."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/snapshots/contracts-snapshot",)
    path, page_max = "/futures/v1/snapshot", 50000


class MassiveFuturesTradesFetcher(_FuturesFetcher[MassiveFuturesTicksQueryParams, list[MassiveFuturesTradesData]]):
    """Futures trades for one contract."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/trades-quotes/trades",)
    path, page_max = "/futures/v1/trades/{symbol}", 50000


class MassiveFuturesQuotesFetcher(_FuturesFetcher[MassiveFuturesTicksQueryParams, list[MassiveFuturesQuotesData]]):
    """Futures quotes for one contract."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/trades-quotes/quotes",)
    path, page_max = "/futures/v1/quotes/{symbol}", 50000


class MassiveFuturesMarketStatusFetcher(
    _FuturesFetcher[MassiveFuturesMarketStatusQueryParams, list[MassiveFuturesMarketStatusData]]
):
    """Futures market status."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/market-operations/market-status",)
    path, page_max = "/futures/v1/market-status", 100


class MassiveFuturesExchangesFetcher(
    _FuturesFetcher[MassiveFuturesExchangesQueryParams, list[MassiveFuturesExchangesData]]
):
    """Futures exchanges."""

    doc_endpoints: tuple[str, ...] = ("rest/futures/market-operations/exchanges",)
    path = "/futures/v1/exchanges"
