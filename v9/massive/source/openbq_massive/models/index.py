# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive indices: available indices, index search, index snapshots."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.available_indices import (
    AvailableIndicesData,
    AvailableIndicesQueryParams,
)
from openbb_core.provider.standard_models.index_search import (
    IndexSearchData,
    IndexSearchQueryParams,
)
from openbb_core.provider.standard_models.index_snapshots import (
    IndexSnapshotsData,
    IndexSnapshotsQueryParams,
)

from openbq_massive.models._bars import strip_prefix
from openbq_massive.models._client import massive_get
from openbq_massive.models.reference import list_tickers

_INDEX_TICKERS = ("rest/indices/tickers/all-tickers",)


class MassiveAvailableIndicesFetcher(
    Fetcher[AvailableIndicesQueryParams, list[AvailableIndicesData]]
):
    """All active indices."""

    doc_endpoints: tuple[str, ...] = _INDEX_TICKERS

    @staticmethod
    def transform_query(params: dict[str, Any]) -> AvailableIndicesQueryParams:
        """Validate query params."""
        return AvailableIndicesQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: AvailableIndicesQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return index ticker rows."""
        return await list_tickers(credentials, "indices")

    @staticmethod
    def transform_data(
        query: AvailableIndicesQueryParams, data: list[dict], **kwargs: Any
    ) -> list[AvailableIndicesData]:
        """Map tickers to the standard model."""
        return [
            AvailableIndicesData(
                symbol=strip_prefix(r["ticker"]),
                name=r.get("name"),
                exchange=r.get("primary_exchange"),
                currency=r.get("currency_name"),
            )
            for r in data
        ]


class MassiveIndexSearchFetcher(Fetcher[IndexSearchQueryParams, list[IndexSearchData]]):
    """Search indices (same endpoint as AvailableIndices)."""

    doc_endpoints: tuple[str, ...] = _INDEX_TICKERS

    @staticmethod
    def transform_query(params: dict[str, Any]) -> IndexSearchQueryParams:
        """Validate query params."""
        return IndexSearchQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: IndexSearchQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return matching index ticker rows."""
        return await list_tickers(credentials, "indices", query.query, query.is_symbol)

    @staticmethod
    def transform_data(
        query: IndexSearchQueryParams, data: list[dict], **kwargs: Any
    ) -> list[IndexSearchData]:
        """Map tickers to the standard model (name falls back to the ticker)."""
        return [
            IndexSearchData(
                symbol=(sym := strip_prefix(r["ticker"])), name=r.get("name") or sym
            )
            for r in data
        ]


class MassiveIndexSnapshotsFetcher(
    Fetcher[IndexSnapshotsQueryParams, list[IndexSnapshotsData]]
):
    """Indices snapshot (``region`` is accepted but Massive has no region filter)."""

    doc_endpoints: tuple[str, ...] = ("rest/indices/snapshots/indices-snapshot",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> IndexSnapshotsQueryParams:
        """Validate query params."""
        return IndexSnapshotsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: IndexSnapshotsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return snapshot rows (all pages)."""
        return await massive_get(credentials, "/v3/snapshot/indices", {"limit": 250})

    @staticmethod
    def transform_data(
        query: IndexSnapshotsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[IndexSnapshotsData]:
        """Map rows, dropping per-ticker error rows; Massive's percent points become fractions."""
        out = []
        for r in data:
            if r.get("error"):
                continue
            s = r.get("session") or {}
            perc = s.get("change_percent")
            out.append(
                IndexSnapshotsData(
                    symbol=strip_prefix(r["ticker"]),
                    name=r.get("name"),
                    price=r.get("value"),
                    open=s.get("open"),
                    high=s.get("high"),
                    low=s.get("low"),
                    close=s.get("close"),
                    prev_close=s.get("previous_close"),
                    change=s.get("change"),
                    change_percent=None if perc is None else perc / 100,
                )
            )
        return out
