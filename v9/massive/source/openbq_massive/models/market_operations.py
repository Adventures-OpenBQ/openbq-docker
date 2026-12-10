# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive market operations (Massive-specific): status, holidays, exchanges, conditions.

The same endpoints serve every asset class, so one fetcher each takes an optional
``asset_class`` filter where the endpoint has one. Futures use separate /futures/v1 paths.
"""

from datetime import date as dateType
from datetime import datetime
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field

from openbq_massive.models._client import massive_get, massive_get_object

_CLASSES = ("stocks", "options", "crypto", "forex", "indices")


def _docs(kind: str, classes: tuple[str, ...] = _CLASSES) -> tuple[str, ...]:
    return tuple(f"rest/{c}/market-operations/{kind}" for c in classes)


class MassiveEmptyQueryParams(QueryParams):
    """No parameters."""


class MassiveAssetClassQueryParams(QueryParams):
    """Optional asset class filter."""

    asset_class: str | None = Field(
        default=None, description="Filter by asset class: stocks, options, crypto, fx."
    )


# --- market status -------------------------------------------------------------


class MassiveMarketStatusData(Data):
    """Massive Market Status Data."""

    market: str | None = Field(default=None, description="Status of the market as a whole.")
    server_time: datetime | None = Field(default=None, description="Server time.")
    early_hours: bool | None = Field(default=None, description="In pre-market hours.")
    after_hours: bool | None = Field(default=None, description="In post-market hours.")
    overnight: bool | None = Field(default=None, description="In overnight hours.")
    nasdaq: str | None = Field(default=None, description="Nasdaq status.")
    nyse: str | None = Field(default=None, description="NYSE status.")
    otc: str | None = Field(default=None, description="OTC status.")
    crypto: str | None = Field(default=None, description="Crypto market status.")
    fx: str | None = Field(default=None, description="Forex market status.")
    indices_groups: dict[str, str] | None = Field(
        default=None, description="Status per index group."
    )


class MassiveMarketStatusFetcher(
    Fetcher[MassiveEmptyQueryParams, list[MassiveMarketStatusData]]
):
    """Current market status (one endpoint, all asset classes)."""

    doc_endpoints: tuple[str, ...] = _docs("market-status")

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEmptyQueryParams:
        """Validate query params."""
        return MassiveEmptyQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEmptyQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> dict:
        """Return the status object."""
        return await massive_get_object(credentials, "/v1/marketstatus/now")

    @staticmethod
    def transform_data(
        query: MassiveEmptyQueryParams, data: dict, **kwargs: Any
    ) -> list[MassiveMarketStatusData]:
        """Flatten the status object to one row."""
        ex, cur = data.get("exchanges") or {}, data.get("currencies") or {}
        return [
            MassiveMarketStatusData(
                market=data.get("market"),
                server_time=data.get("serverTime"),
                early_hours=data.get("earlyHours"),
                after_hours=data.get("afterHours"),
                overnight=data.get("overnight"),
                nasdaq=ex.get("nasdaq"),
                nyse=ex.get("nyse"),
                otc=ex.get("otc"),
                crypto=cur.get("crypto"),
                fx=cur.get("fx"),
                indices_groups=data.get("indicesGroups"),
            )
        ]


# --- market holidays -----------------------------------------------------------


class MassiveMarketHolidaysData(Data):
    """Massive Market Holidays Data."""

    date: dateType = Field(description="Holiday date.")
    exchange: str | None = Field(default=None, description="Exchange.")
    name: str | None = Field(default=None, description="Holiday name.")
    status: str | None = Field(default=None, description="closed or early-close.")
    open: datetime | None = Field(default=None, description="Open time on early-close days.")
    close: datetime | None = Field(default=None, description="Close time on early-close days.")


class MassiveMarketHolidaysFetcher(
    Fetcher[MassiveEmptyQueryParams, list[MassiveMarketHolidaysData]]
):
    """Upcoming market holidays."""

    doc_endpoints: tuple[str, ...] = _docs("market-holidays", ("stocks", "options", "crypto", "forex", "indices"))

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEmptyQueryParams:
        """Validate query params."""
        return MassiveEmptyQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEmptyQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return holiday rows (the body is a bare JSON array)."""
        return await massive_get_object(credentials, "/v1/marketstatus/upcoming")  # type: ignore[return-value]

    @staticmethod
    def transform_data(
        query: MassiveEmptyQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveMarketHolidaysData]:
        """Validate rows."""
        return [MassiveMarketHolidaysData(**r) for r in data]


# --- exchanges -----------------------------------------------------------------


class MassiveExchangesQueryParams(MassiveAssetClassQueryParams):
    """Massive Exchanges Query."""

    locale: str | None = Field(default=None, description="us or global.")


class MassiveExchangesData(Data):
    """Massive Exchanges Data."""

    id: int = Field(description="Massive exchange id.")
    name: str | None = Field(default=None, description="Exchange name.")
    acronym: str | None = Field(default=None, description="Abbreviation.")
    mic: str | None = Field(default=None, description="Market Identifier Code (ISO 10383).")
    operating_mic: str | None = Field(default=None, description="MIC of the operator.")
    participant_id: str | None = Field(default=None, description="SIP participant id.")
    type: str | None = Field(default=None, description="exchange, TRF or SIP.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    locale: str | None = Field(default=None, description="Locale.")
    url: str | None = Field(default=None, description="Website.")


class MassiveExchangesFetcher(
    Fetcher[MassiveExchangesQueryParams, list[MassiveExchangesData]]
):
    """Exchanges."""

    doc_endpoints: tuple[str, ...] = _docs("exchanges", ("stocks", "options", "crypto", "forex"))

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveExchangesQueryParams:
        """Validate query params."""
        return MassiveExchangesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveExchangesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return exchange rows."""
        return await massive_get(
            credentials,
            "/v3/reference/exchanges",
            {"asset_class": query.asset_class, "locale": query.locale},
        )

    @staticmethod
    def transform_data(
        query: MassiveExchangesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveExchangesData]:
        """Validate rows."""
        return [MassiveExchangesData(**r) for r in data]


# --- condition codes -----------------------------------------------------------


class MassiveConditionCodesQueryParams(MassiveAssetClassQueryParams):
    """Massive Condition Codes Query."""

    data_type: str | None = Field(default=None, description="trade, bbo or nbbo.")
    id: int | None = Field(default=None, description="Condition id.")
    sip: str | None = Field(default=None, description="Only conditions mapped for this SIP.")


class MassiveConditionCodesData(Data):
    """Massive Condition Codes Data."""

    id: int = Field(description="Massive condition id (unique per data type).")
    name: str | None = Field(default=None, description="Condition name.")
    type: str | None = Field(default=None, description="Condition type.")
    abbreviation: str | None = Field(default=None, description="Abbreviation.")
    description: str | None = Field(default=None, description="Semantics.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    data_types: list[str] | None = Field(default=None, description="Applicable data types.")
    exchange: int | None = Field(default=None, description="Exchange the SIP mapping depends on.")
    legacy: bool | None = Field(default=None, description="From an old SIP spec.")
    sip_mapping: dict | None = Field(default=None, description="SIP code mapping.")
    update_rules: dict | None = Field(default=None, description="Aggregation rules.")


class MassiveConditionCodesFetcher(
    Fetcher[MassiveConditionCodesQueryParams, list[MassiveConditionCodesData]]
):
    """Trade/quote condition codes."""

    doc_endpoints: tuple[str, ...] = _docs("condition-codes", ("stocks", "options", "crypto"))

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveConditionCodesQueryParams:
        """Validate query params."""
        return MassiveConditionCodesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveConditionCodesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return condition rows (all pages)."""
        return await massive_get(
            credentials,
            "/v3/reference/conditions",
            {
                "asset_class": query.asset_class,
                "data_type": query.data_type,
                "id": query.id,
                "sip": query.sip,
                "limit": 1000,
            },
        )

    @staticmethod
    def transform_data(
        query: MassiveConditionCodesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveConditionCodesData]:
        """Validate rows."""
        return [MassiveConditionCodesData(**r) for r in data]
