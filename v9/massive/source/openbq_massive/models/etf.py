# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""ETF holdings, info and search from ETF Global (Massive partner endpoints)."""

from datetime import date as dateType
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.etf_holdings import EtfHoldingsData, EtfHoldingsQueryParams
from openbb_core.provider.standard_models.etf_info import EtfInfoData, EtfInfoQueryParams
from openbb_core.provider.standard_models.etf_search import EtfSearchData, EtfSearchQueryParams
from pydantic import Field

from openbq_massive.models.etf_global import etf_rows, latest_snapshot


class MassiveEtfHoldingsQueryParams(EtfHoldingsQueryParams):
    """Holdings query; the newest snapshot unless ``date`` is given."""

    date: dateType | None = Field(default=None, description="Effective date of the holdings snapshot.")


class MassiveEtfHoldingsData(EtfHoldingsData):
    """One constituent of an ETF."""

    weight: float | None = Field(default=None, description="Weight in the ETF, decimal fraction.")
    shares: float | None = Field(default=None, description="Shares held.")
    market_value: float | None = Field(default=None, description="Market value of the position.")
    rank: int | None = Field(default=None, description="Rank within the ETF for the date.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    security_type: str | None = Field(default=None, description="Security type.")
    isin: str | None = Field(default=None, description="ISIN.")
    figi: str | None = Field(default=None, description="FIGI.")
    date: dateType | None = Field(default=None, description="Effective date.")


class MassiveEtfHoldingsFetcher(
    Fetcher[MassiveEtfHoldingsQueryParams, list[MassiveEtfHoldingsData]]
):
    """ETF constituents."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/constituents",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEtfHoldingsQueryParams:
        """Validate query params."""
        return MassiveEtfHoldingsQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs) -> list[dict]:
        """Rows for the requested (or newest) effective date."""
        if query.date:
            params = {"composite_ticker": query.symbol, "effective_date": query.date}
            return await etf_rows(credentials, "/constituents", params, None)
        return await latest_snapshot(credentials, "/constituents", query.symbol)

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs) -> list[MassiveEtfHoldingsData]:
        """Map rows onto the holdings model."""
        return [
            MassiveEtfHoldingsData(
                symbol=r.get("constituent_ticker"), name=r.get("constituent_name"),
                weight=r.get("weight"), shares=r.get("shares_held"), market_value=r.get("market_value"),
                rank=r.get("constituent_rank"), asset_class=r.get("asset_class"),
                security_type=r.get("security_type"), isin=r.get("isin"), figi=r.get("figi"),
                date=r.get("effective_date"),
            )  # fmt: skip
            for r in data
        ]


class MassiveEtfInfoData(EtfInfoData):
    """ETF profile. Massive has no domicile or website, so those stay empty."""

    category: str | None = Field(default=None, description="Investment category.")
    asset_class: str | None = Field(default=None, description="Asset class.")
    aum: float | None = Field(default=None, description="Assets under management.")
    total_expenses: float | None = Field(default=None, description="Total expense ratio.")
    listing_exchange: str | None = Field(default=None, description="Listing exchange.")
    primary_benchmark: str | None = Field(default=None, description="Benchmark.")
    num_holdings: float | None = Field(default=None, description="Number of holdings.")
    date: dateType | None = Field(default=None, description="Effective date.")


def _info(r: dict) -> MassiveEtfInfoData:
    fields = ("category", "asset_class", "aum", "total_expenses", "listing_exchange", "primary_benchmark",
              "num_holdings", "issuer", "inception_date", "description")  # fmt: skip
    return MassiveEtfInfoData(
        symbol=r["composite_ticker"], name=r.get("description"), date=r.get("effective_date"),
        **{k: r.get(k) for k in fields},
    )  # fmt: skip


class MassiveEtfInfoFetcher(Fetcher[EtfInfoQueryParams, list[MassiveEtfInfoData]]):
    """ETF profile (newest snapshot)."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/profiles",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EtfInfoQueryParams:
        """Validate query params."""
        return EtfInfoQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs) -> list[dict]:
        """Newest profile row of the ETF."""
        return await latest_snapshot(credentials, "/profiles", query.symbol)

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs) -> list[MassiveEtfInfoData]:
        """Map rows onto the info model."""
        return [_info(r) for r in data]


class MassiveEtfSearchData(EtfSearchData):
    """ETF search hit."""

    issuer: str | None = Field(default=None, description="Issuer.")
    category: str | None = Field(default=None, description="Investment category.")
    aum: float | None = Field(default=None, description="Assets under management.")


class MassiveEtfSearchFetcher(Fetcher[EtfSearchQueryParams, list[MassiveEtfSearchData]]):
    """Search ETFs by ticker or name in the newest profile snapshot."""

    doc_endpoints: tuple[str, ...] = ("rest/partners/etf-global/profiles",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> EtfSearchQueryParams:
        """Validate query params."""
        return EtfSearchQueryParams(**params)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs) -> list[dict]:
        """The whole universe at the newest date; the endpoint has no text search."""
        return await latest_snapshot(credentials, "/profiles")

    @staticmethod
    def transform_data(query, data: list[dict], **kwargs) -> list[MassiveEtfSearchData]:
        """Filter by substring on ticker or name."""
        q = (query.query or "").lower()
        return [
            MassiveEtfSearchData(
                symbol=r["composite_ticker"], name=r.get("description"),
                issuer=r.get("issuer"), category=r.get("category"), aum=r.get("aum"),
            )  # fmt: skip
            for r in data
            if q in r["composite_ticker"].lower() or q in (r.get("description") or "").lower()
        ]
