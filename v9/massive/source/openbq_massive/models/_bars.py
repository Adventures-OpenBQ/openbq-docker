# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Shared aggregates helpers: interval map, symbol (un)qualifying, bar row mapping."""

from datetime import date, datetime, timezone
from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError

from openbq_massive.models._client import massive_get

# Massive serves any multiple; these are the widths Arts Charts offers (design section 3).
_INTERVALS = {
    "1m": (1, "minute"),
    "2m": (2, "minute"),
    "5m": (5, "minute"),
    "15m": (15, "minute"),
    "30m": (30, "minute"),
    "90m": (90, "minute"),
    "1h": (1, "hour"),
    "1d": (1, "day"),
    "1W": (1, "week"),
    "1M": (1, "month"),
}
INTERVAL_CHOICES = list(_INTERVALS)
_DAILY_PLUS = {"1d", "1W", "1M"}


def interval_to_mult_timespan(interval: str) -> tuple[int, str]:
    """Map an OpenBB interval ('5m', '1W', ...) to Massive (multiplier, timespan)."""
    try:
        return _INTERVALS[interval]
    except KeyError:
        raise OpenBBError(
            f"Unsupported interval '{interval}'. Use one of {INTERVAL_CHOICES}."
        ) from None


# --- symbol qualifying (shared with reference data) --------------------------


def qualify_equity(symbol: str) -> str:
    """AAPL -> AAPL; ^GSPC -> I:GSPC; tickers already prefixed (O:...) pass through."""
    s = symbol.strip().upper()
    return "I:" + s[1:] if s.startswith("^") else s


def qualify_index(symbol: str) -> str:
    """^GSPC / GSPC -> I:GSPC."""
    s = symbol.strip().upper().lstrip("^")
    return s if s.startswith("I:") else f"I:{s}"


def qualify_crypto(symbol: str) -> str:
    """BTC-USD / BTC/USD / BTCUSD -> X:BTCUSD."""
    s = symbol.strip().upper().replace("-", "").replace("/", "")
    return s if s.startswith("X:") else f"X:{s}"


def qualify_forex(symbol: str) -> str:
    """EUR-USD / EURUSD -> C:EURUSD."""
    s = symbol.strip().upper().replace("-", "").replace("/", "")
    return s if s.startswith("C:") else f"C:{s}"


QUALIFIERS = {
    "stocks": qualify_equity,
    "options": lambda s: s.strip().upper(),
    "indices": qualify_index,
    "fx": qualify_forex,
    "crypto": qualify_crypto,
}


def strip_prefix(ticker: str) -> str:
    """Reverse of the qualifiers: X:BTCUSD -> BTC-USD, I:GSPC -> ^GSPC, C:EURUSD -> EURUSD."""
    if ticker.startswith("X:"):
        pair = ticker[2:]
        return f"{pair[:-3]}-USD" if pair.endswith("USD") and len(pair) > 3 else pair
    if ticker.startswith("I:"):
        return "^" + ticker[2:]
    if ticker.startswith("C:"):
        return ticker[2:]
    return ticker


# --- bars -----------------------------------------------------------------


def default_window(params: dict[str, Any]) -> dict[str, Any]:
    """Fill a missing start/end with a 1-year window ending today."""
    from dateutil.relativedelta import relativedelta  # pylint: disable=C0415

    out = dict(params)
    today = datetime.now().date()
    if out.get("start_date") is None:
        out["start_date"] = today - relativedelta(years=1)
    if out.get("end_date") is None:
        out["end_date"] = today
    return out


async def aggs_bars(
    credentials: dict[str, str] | None,
    ticker: str,
    interval: str,
    start: date,
    end: date,
    limit: int | None = None,
    adjusted: bool = True,
) -> list[dict]:
    """GET /v2/aggs/ticker/{ticker}/range/... for every asset class (all pages)."""
    mult, span = interval_to_mult_timespan(interval)
    path = f"/v2/aggs/ticker/{ticker}/range/{mult}/{span}/{start.isoformat()}/{end.isoformat()}"
    params = {"adjusted": str(adjusted).lower(), "sort": "asc", "limit": 50000}
    return await massive_get(credentials, path, params, limit=limit)


def stamp(t_ms: int, interval: str) -> date | datetime:
    """ms epoch -> session date (daily+) or tz-aware UTC datetime."""
    dt = datetime.fromtimestamp(t_ms / 1000, tz=timezone.utc)
    if interval not in _DAILY_PLUS:
        return dt
    # The UTC date, for stocks too: Massive stamps a daily stock bar at midnight New York or,
    # from 2026-12-07, at 02:00 UTC of the session date, which is the day before in New York.
    return dt.date()


def bar_rows(rows: list[dict], interval: str) -> list[dict]:
    """Map Massive o/h/l/c/v/vw/n/t rows to standard field names."""
    return [
        {
            "date": stamp(r["t"], interval),
            "open": r.get("o"),
            "high": r.get("h"),
            "low": r.get("l"),
            "close": r.get("c"),
            "volume": r.get("v"),
            "vwap": r.get("vw"),
            "transactions": r.get("n"),
        }
        for r in rows
    ]


async def futures_aggs(
    credentials: dict[str, str] | None,
    ticker: str,
    interval: str,
    start: date,
    end: date,
) -> list[dict]:
    """GET /futures/v1/aggs/{ticker}: flat aggregates endpoint (all pages)."""
    resolution = {
        "1m": "1min", "5m": "5min", "1h": "1hour",
        "1d": "1session", "1W": "1week", "1M": "1month",
    }[interval]  # fmt: skip
    params = {
        "resolution": resolution,
        "window_start.gte": start.isoformat(),
        "window_start.lte": end.isoformat(),
        "sort": "window_start.asc",
        "limit": 50000,
    }
    return await massive_get(credentials, f"/futures/v1/aggs/{ticker}", params)
