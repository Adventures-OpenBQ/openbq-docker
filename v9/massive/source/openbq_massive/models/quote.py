# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive equity quote: last NBBO merged with the single-ticker snapshot."""

import asyncio
import warnings
from typing import Any

from openbb_core.app.model.abstract.warning import OpenBBWarning
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.equity_quote import (
    EquityQuoteData,
    EquityQuoteQueryParams,
)

from openbq_massive.models._client import massive_get_object
from openbq_massive.models.snapshots import snapshot_fields, to_dt


class MassiveEquityQuoteQueryParams(EquityQuoteQueryParams):
    """Massive Equity Quote Query (comma separated symbols allowed)."""


class MassiveEquityQuoteFetcher(
    Fetcher[MassiveEquityQuoteQueryParams, list[EquityQuoteData]]
):
    """Latest quote: bid/ask from last NBBO, OHLC/last trade/change from the snapshot."""

    doc_endpoints: tuple[str, ...] = (
        "rest/stocks/snapshots/single-ticker-snapshot",
        "rest/stocks/trades-quotes/last-quote",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveEquityQuoteQueryParams:
        """Validate query params."""
        return MassiveEquityQuoteQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveEquityQuoteQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Fetch NBBO and snapshot for each symbol."""

        async def one(sym: str) -> dict:
            nbbo, snap = await asyncio.gather(
                massive_get_object(credentials, f"/v2/last/nbbo/{sym}"),
                massive_get_object(
                    credentials, f"/v2/snapshot/locale/us/markets/stocks/tickers/{sym}"
                ),
            )
            return {"symbol": sym, "nbbo": nbbo.get("results") or {}, "snap": snap.get("ticker") or {}}

        symbols = [s.strip().upper() for s in query.symbol.split(",") if s.strip()]
        results = await asyncio.gather(*(one(s) for s in symbols), return_exceptions=True)
        failed = [(s, r) for s, r in zip(symbols, results) if isinstance(r, BaseException)]
        if failed and len(failed) == len(results):
            raise failed[0][1]
        if failed:
            warnings.warn(
                "Massive quote failed for " + "; ".join(f"{s}: {e}" for s, e in failed),
                OpenBBWarning,
            )
        return [r for r in results if not isinstance(r, BaseException)]

    @staticmethod
    def transform_data(
        query: MassiveEquityQuoteQueryParams, data: list[dict], **kwargs: Any
    ) -> list[EquityQuoteData]:
        """Merge the two payloads into the standard model."""
        out = []
        for d in data:
            n, snap = d["nbbo"], d["snap"]
            lt = snap.get("lastTrade") or {}
            exch = lambda v: None if v is None else str(v)  # noqa: E731
            out.append(
                EquityQuoteData(
                    symbol=d["symbol"],
                    bid=n.get("p"),
                    bid_size=n.get("s"),
                    bid_exchange=exch(n.get("x")),
                    ask=n.get("P"),
                    ask_size=n.get("S"),
                    ask_exchange=exch(n.get("X")),
                    quote_conditions=n.get("c"),
                    quote_indicators=n.get("i"),
                    sequence_number=n.get("q"),
                    participant_timestamp=to_dt(n.get("y")),
                    trf_timestamp=to_dt(n.get("f")),
                    sip_timestamp=to_dt(n.get("t")),
                    last_price=lt.get("p"),
                    last_size=lt.get("s"),
                    last_timestamp=to_dt(lt.get("t")),
                    sales_conditions=lt.get("c"),
                    **snapshot_fields(snap),
                )
            )
        return out
