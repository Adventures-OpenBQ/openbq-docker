# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""POST /series: the arts_chart card's one endpoint, which FINOS core:data:query posts to.

A plain body (no `op`) answers GET /series for the card's query: first paint. A body
`{"op": <name>, "args": {...}}` answers one of the card's reads, and `args` is that read's
query. The operation set is closed; anything else is a 400 `{detail: {code, message}}`.
A front, not a second implementation: each read is the app's own GET route, reached
in-process, so validation and answers are exactly the GET's.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response

from arts_charts.calendar import XNYS, ExchangeCalendar
from arts_charts.classify import UNSUPPORTED, classify
from arts_charts.live_grid import LiveGridBars

#: The reads that are this app's GET route of the same name.
ROUTED = {"series", "ta_registry", "ta_snapshot"}
SAVED_CHART = re.compile(r"charts/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
#: FINOS core:data:query's own body cap.
MAX_BODY = 256 * 1024
#: The most symbol_meta waits on live-grid's name and logos: the card's exchange rides on its answer.
NAME_LOGO_DEADLINE = 2.0


def _refuse(code: str, message: str):
    raise HTTPException(400, {"code": code, "message": message})


def query_router(api: httpx.AsyncClient, live: LiveGridBars | None = None,
                 calendar: ExchangeCalendar | None = None,
                 now: Callable[[], datetime] | None = None) -> APIRouter:
    """POST /series over `api`, an in-process client of the app that serves the GET reads;
    `live` adds live-grid's name and logo to symbol_meta, `calendar` a US equity's exchange
    and its business-day calendar (the stack's, for the years either side of `now`)."""
    router = APIRouter()
    clock = now or (lambda: datetime.now(timezone.utc))

    async def exchange_calendar() -> dict:
        """XNYS's calendar as the card reads it, or {} -- a calendar failure costs the card nothing else."""
        if calendar is None:
            return {}
        try:
            # The exchange's own date, not UTC's: from 19:00 New York on December 31 the UTC year has turned.
            today = clock().astimezone(ZoneInfo("America/New_York")).date()
            # With the year a default card's oldest bar falls in (the bars route defaults to a year back).
            years = sorted({today.year - 1, today.year, today.year + 1, (today - timedelta(days=365)).year})
            await asyncio.wait_for(asyncio.gather(*(calendar.load(XNYS, y) for y in years)), NAME_LOGO_DEADLINE)
            body = calendar.envelope(XNYS, years)
        except Exception:  # noqa: BLE001
            return {}
        return {} if body is None else {"exchange": XNYS, "calendar": body}

    @router.post("/series")
    async def query(request: Request) -> Response:
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise HTTPException(413, {"code": "too_large", "message": "the body is at most 256 KiB"})
        try:
            body = json.loads(raw) if raw.strip() else {}
        except ValueError:
            _refuse("invalid_body", "the body is a JSON object")
        if not isinstance(body, dict) or set(body) - {"op", "args"}:
            _refuse("invalid_body", 'the body is {} or {"op": name, "args": {...}}')
        op, args = body.get("op"), body.get("args", {})
        if op is None:
            path, params = "/series", request.query_params.multi_items()
        else:
            if not isinstance(args, dict) or not all(isinstance(v, str) for v in args.values()):
                _refuse("invalid_args", "args is an object of text values")
            if op == "symbol_meta":
                # The card takes its exchange (so its trading calendar) from `asset`; the feed
                # classifier is the only source this server has. The header's name and logo are
                # live-grid's, when it is configured and answers.
                symbols = [s.strip().upper() for s in args.get("symbol", "").split(",") if s.strip()]
                # A Yahoo-style future or FX pair (ES=F, EURUSD=X) trades round the clock: no asset,
                # so no XNYS session cuts it. An index (^GSPC) keeps "us": XNYS hours and holidays.
                assets = [(s, None if "=" in s or (a := classify(s)) == UNSUPPORTED else a) for s in symbols]

                async def names() -> dict:
                    try:  # the name and logo are decoration: no failure there may cost the card its exchange
                        return (await asyncio.wait_for(live.meta(symbols), NAME_LOGO_DEADLINE)
                                if live is not None and symbols else {})
                    except Exception:  # noqa: BLE001
                        return {}

                async def none() -> dict:
                    return {}

                # Side by side: the answer waits one short deadline at most for both.
                shown, cal = await asyncio.gather(
                    names(), exchange_calendar() if any(a == "us" for _, a in assets) else none())
                # The calendar rides once per answer, on its exchange's first row; later rows name the exchange.
                first_us = next((i for i, (_, a) in enumerate(assets) if a == "us"), None)
                rows = [{"symbol": s, **({} if a is None else {"asset": a}),
                         **((cal if i == first_us else {k: v for k, v in cal.items() if k != "calendar"})
                            if a == "us" else {}), **shown.get(s, {})}
                        for i, (s, a) in enumerate(assets)]
                return Response(json.dumps(rows), media_type="application/json")
            if not isinstance(op, str) or not (op in ROUTED or SAVED_CHART.fullmatch(op)):
                _refuse("unknown_op", "op is one of ta_registry, ta_snapshot, series, symbol_meta,"
                                      " charts/<id>")
            path, params = "/" + op, args
        answer = await api.get(path, params=params)
        return Response(answer.content, answer.status_code,
                        media_type=answer.headers.get("content-type"))

    return router
