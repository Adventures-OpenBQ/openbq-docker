# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""GET /api/v1/fundamentals/fiscal_year_end?symbol=<TICKER> -> {"fiscalYearEnd": "September"}.

Read Yahoo's lastFiscalYearEnd through the public SDK. BDOBB uses a 404
response to warn and fall back when the year end is unavailable.
"""
import asyncio
from datetime import datetime, timedelta, timezone
from math import isfinite

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.app.router import Router
from starlette.responses import JSONResponse
from yfinance import Ticker, cache

router = Router(prefix="")


def month_of(timestamp: int) -> str:
    """The fiscal year-end month of a year-end date.

    A 52/53-week year ending on the weekday nearest a month end can land up to
    three days into the next month (Home Depot: 2026-02-01 for January), so
    the first three days count as the month before.
    """
    day = datetime.fromtimestamp(timestamp, tz=timezone.utc).date()
    if day.day <= 3:
        day -= timedelta(days=day.day)
    return day.strftime("%B")


def _year_end_timestamp(symbol: str):
    cookies = cache.get_cookie_cache()
    if not isinstance(cookies, cache._CookieCacheDummy):
        if not isinstance(cookies, cache._CookieCache):
            raise OpenBBError("Unsupported Yahoo cookie cache.")
        cookies.dummy = True
    try:
        return (Ticker(symbol).info or {}).get("lastFiscalYearEnd")
    except Exception as exc:
        raise OpenBBError(f"Yahoo Finance request failed: {exc}") from exc


@router.command(methods=["GET"], no_validate=True, widget_config={"exclude": True})
async def fiscal_year_end(symbol: str):
    """Fiscal year-end month for one ticker, as a month name."""
    timestamp = await asyncio.to_thread(_year_end_timestamp, symbol)
    if type(timestamp) in (int, float) and isfinite(timestamp) and timestamp > 0:
        try:
            month = month_of(int(timestamp))
        except (OverflowError, OSError, ValueError):
            pass
        else:
            return JSONResponse({"fiscalYearEnd": month})
    return JSONResponse({"detail": f"No fiscal year end for {symbol}."}, status_code=404)
