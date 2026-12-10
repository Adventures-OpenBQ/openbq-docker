# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive options chains, unusual trades and contract reference as standard models."""

from datetime import date, datetime, timezone
from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.options_chains import (
    OptionsChainsData,
    OptionsChainsQueryParams,
)
from openbb_core.provider.standard_models.options_snapshots import (
    OptionsSnapshotsData,
    OptionsSnapshotsQueryParams,
)
from openbb_core.provider.standard_models.options_unusual import (
    OptionsUnusualData,
    OptionsUnusualQueryParams,
)
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field

from openbq_massive.models._client import massive_get, massive_get_object

CHAIN = "/v3/snapshot/options/{}"
UNUSUAL = "/options/v1/unusual-trades"
CONTRACTS = "/v3/reference/options/contracts"


def _ts(ns: int | None) -> datetime | None:
    return datetime.fromtimestamp(ns / 1e9, timezone.utc) if ns else None


def _g(d: dict | None, key: str) -> Any:
    return (d or {}).get(key)


class MassiveOptionsChainsData(OptionsChainsData):
    """Massive Options Chains Data."""

    __doc__ = OptionsChainsData.__doc__


class MassiveOptionsChainsFetcher(Fetcher[OptionsChainsQueryParams, MassiveOptionsChainsData]):
    """Full option-chain snapshot for an underlying (requires an options snapshot entitlement)."""

    doc_endpoints: tuple[str, ...] = ("rest/options/snapshots/option-chain-snapshot",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> OptionsChainsQueryParams:
        """Validate query params."""
        return OptionsChainsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: OptionsChainsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return every contract snapshot of the chain (all pages)."""
        return await massive_get(credentials, CHAIN.format(query.symbol), {"limit": 250})

    @staticmethod
    def transform_data(
        query: OptionsChainsQueryParams, data: list[dict], **kwargs: Any
    ) -> MassiveOptionsChainsData:
        """Pivot rows into the column-oriented standard model."""
        cols: dict[str, list] = {}
        for r in data:
            det, day, q, t, gr = (r.get(k) or {} for k in ("details", "day", "last_quote", "last_trade", "greeks"))
            row = {
                "underlying_symbol": _g(r.get("underlying_asset"), "ticker"),
                "underlying_price": _g(r.get("underlying_asset"), "price"),
                "contract_symbol": det.get("ticker"),
                "expiration": det.get("expiration_date"),
                "strike": det.get("strike_price"),
                "option_type": det.get("contract_type"),
                "contract_size": det.get("shares_per_contract"),
                "open_interest": r.get("open_interest"),
                "volume": day.get("volume"),
                "last_trade_price": t.get("price"),
                "last_trade_size": t.get("size"),
                "last_trade_time": _ts(t.get("sip_timestamp")),
                "bid": q.get("bid"),
                "bid_size": q.get("bid_size"),
                "bid_time": _ts(q.get("last_updated")),
                "ask": q.get("ask"),
                "ask_size": q.get("ask_size"),
                "ask_time": _ts(q.get("last_updated")),
                "mark": q.get("midpoint"),
                "open": day.get("open"),
                "high": day.get("high"),
                "low": day.get("low"),
                "close": day.get("close"),
                "prev_close": day.get("previous_close"),
                "change": day.get("change"),
                "change_percent": None if day.get("change_percent") is None else day["change_percent"] / 100,
                "implied_volatility": r.get("implied_volatility"),
                "delta": gr.get("delta"),
                "gamma": gr.get("gamma"),
                "theta": gr.get("theta"),
                "vega": gr.get("vega"),
            }
            for k, v in row.items():
                cols.setdefault(k, []).append(v)
        return MassiveOptionsChainsData(**cols)


class MassiveOptionsUnusualQueryParams(OptionsUnusualQueryParams):
    """Massive Options Unusual Query."""

    limit: int = Field(default=100, description="Maximum number of trades to return.")


class MassiveOptionsUnusualData(OptionsUnusualData):
    """Massive Options Unusual Data."""

    timestamp: datetime | None = Field(default=None, description="SIP timestamp of the trade.")
    price: float | None = Field(default=None, description="Trade price per whole contract.")
    size: int | None = Field(default=None, description="Trade size in contracts.")
    exchange: int | None = Field(default=None, description="Exchange ID.")
    conditions: list[int] | None = Field(default=None, description="Trade condition codes.")
    flags: list[str] | None = Field(default=None, description="Unusual-activity cases the trade meets.")
    root: str | None = Field(default=None, description="OCC root symbol of the contract.")
    sequence_number: int | None = Field(default=None, description="Trade sequence number.")


class MassiveOptionsUnusualFetcher(Fetcher[MassiveOptionsUnusualQueryParams, list[MassiveOptionsUnusualData]]):
    """Unusual options trades (block premium, block size, sweeps)."""

    doc_endpoints: tuple[str, ...] = ("rest/options/unusual-options-activity/unusual-trades",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveOptionsUnusualQueryParams:
        """Validate query params."""
        return MassiveOptionsUnusualQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveOptionsUnusualQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return trades; an underlying narrows the options-ticker prefix range server-side."""
        params: dict[str, Any] = {"limit": min(query.limit, 50000)}
        if query.symbol:
            # shortcut: prefix range also matches look-alike roots; transform_data re-filters exactly.
            params["ticker.gte"] = f"O:{query.symbol}"
            params["ticker.lt"] = f"O:{query.symbol[:-1]}{chr(ord(query.symbol[-1]) + 1)}"
        return await massive_get(credentials, UNUSUAL, params, limit=query.limit)

    @staticmethod
    def transform_data(
        query: MassiveOptionsUnusualQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveOptionsUnusualData]:
        """Map trades to the standard fields."""
        rows = [
            MassiveOptionsUnusualData(
                underlying_symbol=r.get("underlying_ticker"),
                contract_symbol=r["ticker"],
                timestamp=_ts(r.get("sip_timestamp")),
                **{k: r.get(k) for k in ("price", "size", "exchange", "conditions", "flags", "root", "sequence_number")},
            )
            for r in data
            if not query.symbol or r.get("underlying_ticker") == query.symbol
        ]
        if not rows:
            raise EmptyDataError()
        return rows


class MassiveOptionsSnapshotsQueryParams(OptionsSnapshotsQueryParams):
    """Massive Options Snapshots Query (contract reference filters)."""

    underlying_symbol: str | None = Field(default=None, description="Underlying ticker to list contracts for.")
    options_ticker: str | None = Field(
        default=None, description="A single options ticker; uses the contract-overview endpoint."
    )
    limit: int = Field(default=1000, description="Maximum number of contracts to return.")


class MassiveOptionsSnapshotsData(OptionsSnapshotsData):
    """Massive Options Snapshots Data."""

    __doc__ = OptionsSnapshotsData.__doc__


class MassiveOptionsSnapshotsFetcher(Fetcher[MassiveOptionsSnapshotsQueryParams, MassiveOptionsSnapshotsData]):
    """Option contracts from Massive reference data.

    Reference data only: the five required standard fields are filled, while every
    price field (volume, open_interest, last_*, open/high/low/close) stays None. Live
    contract snapshots are not mapped here.
    """

    doc_endpoints: tuple[str, ...] = (
        "rest/options/contracts/all-contracts",
        "rest/options/contracts/contract-overview",
    )

    @staticmethod
    def transform_query(params: dict[str, Any]) -> MassiveOptionsSnapshotsQueryParams:
        """Validate query params."""
        return MassiveOptionsSnapshotsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: MassiveOptionsSnapshotsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return contract rows (one for ``options_ticker``, else the filtered list)."""
        if query.options_ticker:
            body = await massive_get_object(credentials, f"{CONTRACTS}/{query.options_ticker.upper()}")
            if not body.get("results"):
                raise EmptyDataError()
            return [body["results"]]
        params = {"underlying_ticker": query.underlying_symbol, "limit": min(query.limit, 1000)}
        return await massive_get(credentials, CONTRACTS, params, limit=query.limit)

    @staticmethod
    def transform_data(
        query: MassiveOptionsSnapshotsQueryParams, data: list[dict], **kwargs: Any
    ) -> MassiveOptionsSnapshotsData:
        """Pivot contracts into the column-oriented standard model."""
        today = date.today()
        cols: dict[str, list] = {k: [] for k in (
            "underlying_symbol", "contract_symbol", "expiration", "dte", "strike", "option_type",
            "volume", "open_interest", "last_price", "last_size", "last_timestamp",
            "open", "high", "low", "close")}  # fmt: skip
        for r in data:
            exp = date.fromisoformat(r["expiration_date"])
            cols["underlying_symbol"].append(r["underlying_ticker"])
            cols["contract_symbol"].append(r["ticker"])
            cols["expiration"].append(exp)
            cols["dte"].append((exp - today).days)
            cols["strike"].append(r["strike_price"])
            cols["option_type"].append(r["contract_type"])
            for k in cols.keys() - {"underlying_symbol", "contract_symbol", "expiration", "dte", "strike", "option_type"}:
                cols[k].append(None)
        return MassiveOptionsSnapshotsData(**cols)
