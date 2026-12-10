# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive currency pairs and forex snapshots."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.currency_pairs import (
    CurrencyPairsData,
    CurrencyPairsQueryParams,
)
from openbb_core.provider.standard_models.currency_snapshots import (
    CurrencySnapshotsData,
    CurrencySnapshotsQueryParams,
)

from openbq_massive.models._bars import strip_prefix
from openbq_massive.models._client import massive_get_object
from openbq_massive.models.reference import list_tickers


class MassiveCurrencyPairsFetcher(
    Fetcher[CurrencyPairsQueryParams, list[CurrencyPairsData]]
):
    """Available forex pairs (all pages)."""

    doc_endpoints: tuple[str, ...] = ("rest/forex/tickers/all-tickers",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CurrencyPairsQueryParams:
        """Validate query params."""
        return CurrencyPairsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CurrencyPairsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return forex ticker rows."""
        return await list_tickers(credentials, "fx", query.query)

    @staticmethod
    def transform_data(
        query: CurrencyPairsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[CurrencyPairsData]:
        """Map tickers to the standard model."""
        return [
            CurrencyPairsData(symbol=strip_prefix(r["ticker"]), name=r.get("name"))
            for r in data
        ]


def _rate(t: dict) -> float | None:
    """Best available rate: last trade, quote midpoint, then day close."""
    p = (t.get("lastTrade") or {}).get("p")
    q = t.get("lastQuote") or {}
    if p is None and q.get("a") and q.get("b"):
        p = (q["a"] + q["b"]) / 2
    return p or (t.get("day") or {}).get("c")


def _inv(x: float | None) -> float | None:
    return 1 / x if x else None


class MassiveCurrencySnapshotsFetcher(
    Fetcher[CurrencySnapshotsQueryParams, list[CurrencySnapshotsData]]
):
    """Forex full-market snapshot, re-based on ``base``."""

    doc_endpoints: tuple[str, ...] = ("rest/forex/snapshots/full-market-snapshot",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CurrencySnapshotsQueryParams:
        """Validate query params."""
        return CurrencySnapshotsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CurrencySnapshotsQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return all forex snapshot blocks."""
        body = await massive_get_object(
            credentials, "/v2/snapshot/locale/global/markets/forex/tickers"
        )
        return body.get("tickers") or []

    @staticmethod
    def transform_data(
        query: CurrencySnapshotsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[CurrencySnapshotsData]:
        """Keep pairs containing ``base``; invert pairs quoted the other way round.

        Massive pairs are BASE+QUOTE (C:EURUSD). Indirect (default) = foreign per one
        unit of ``base``; direct = the inverse.
        """
        wanted = set(query.counter_currencies.split(",")) if query.counter_currencies else None
        out = []
        for t in data:
            pair = t["ticker"].removeprefix("C:")
            first, second = pair[:3], pair[3:]
            if query.base not in (first, second) or (rate := _rate(t)) is None:
                continue
            flip = (second == query.base) != (query.quote_type == "direct")
            counter = first if second == query.base else second
            if wanted and counter not in wanted:
                continue
            day, prev = t.get("day") or {}, t.get("prevDay") or {}
            o, h, lo, c, pc = day.get("o"), day.get("h"), day.get("l"), day.get("c"), prev.get("c")
            if flip:  # inversion swaps the high and the low
                rate, o, h, lo, c, pc = _inv(rate), _inv(o), _inv(lo), _inv(h), _inv(c), _inv(pc)
            if rate is None:
                continue
            vol = day.get("v")
            out.append(
                CurrencySnapshotsData(
                    base_currency=query.base,
                    counter_currency=counter,
                    last_rate=rate,
                    open=o, high=h, low=lo, close=c, prev_close=pc,
                    volume=None if vol is None else int(vol),
                )
            )  # fmt: skip
        return out
