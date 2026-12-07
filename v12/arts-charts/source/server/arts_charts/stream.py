# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""/arts_chart_ws: the arts_chart card's one live socket, FINOS core:data:stream's
`data.streamEndpoint`. Receive-only; its query is the card's params.

Two feeds share it, each message tagged with `kind`: `candles` from live-grid's chart-stream
(live_grid.follow, which this server holds and acks) and `studies` from this server's own study
feed (router.study_feed, /ta_series_ws's frames). Each feed sends a whole picture first --
a candles `snapshot`, a studies `series` -- then changes. When live-grid asks for a resync or
its socket drops, a fresh subscription sends a fresh `snapshot`. A message over FINOS' 256,000
characters goes as consecutive `chunk` messages whose `text` joins into it.

While a socket with a candle view is open it holds a short live-grid lease on its symbol
(ChartStream.lease), renewed each minute: a chart makes its own symbol tick, and stops when closed.

Refused before accept (1013) when no live-grid is configured, or it refuses or cannot be
reached: the card then polls through core:data:query. A card whose view chart-stream has no
candles for (an interval or symbol outside its grammar) is accepted: its first candles message
is `unavailable` (the card polls candles alone) and its studies stream as usual; so is one
where EMPTY_SUBSCRIPTIONS upstream subscriptions in a row end without a snapshot. Once open, a live-grid policy refusal or a failed resubscribe closes it 1011:
the host retries on its own backoff, and nothing here spins.
"""
from __future__ import annotations

import asyncio
import itertools
import json
import logging
import re
from contextlib import suppress
from datetime import date, datetime, timedelta, timezone

import anyio
from fastapi import APIRouter, WebSocket

from arts_charts.live_grid import ChartStream, Refused, follow
from arts_charts.ta.session import is_intraday

log = logging.getLogger("arts-charts.stream")

STREAM_PATH = "/arts_chart_ws"
#: FINOS' bound on one message, in characters.
MAX_MESSAGE = 256_000
#: The JSON text is ASCII and escaping at most doubles it, so a chunk stays under MAX_MESSAGE.
PIECE = 120_000
#: Between one upstream subscription's end and the next: a resync loop costs one a second.
RESUBSCRIBE_S = 1.0
#: Upstream subscriptions in a row that end with no snapshot (live-grid resetting each one at
#: admission) before candles are given up for this socket: `unavailable`, the card polls them.
EMPTY_SUBSCRIPTIONS = 3
MAX_ITEMS = 2000
#: The live-grid lease an open socket holds on its symbol, renewed every LEASE_RENEW_S: it lapses
#: within LEASE_TTL_S of the card closing, so a closed chart stops holding a vendor subscription.
LEASE_TTL_S = 120.0
LEASE_RENEW_S = 60.0
#: chart-stream-v1's view grammar (live-grid resources/chart-stream-v1.schema.json).
INTERVALS = ("1s", "1m", "5m", "15m", "30m", "1h", "1d")
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9._^=-]{0,63}")


def _instant(value: str, plus_day: bool = False) -> str:
    at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    at = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)
    # The view's end is exclusive; a bare-day end reads through that day, as /series does.
    if plus_day and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        at += timedelta(days=1)
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def card_start(interval: str) -> str:
    """The card's default window start when its params name none: five days back intraday, a
    year otherwise -- the widget's own (client window.ts barsWindow; chart_tools.ticker_query is
    its other port). The bar provider refuses a year of 1m or 5m bars."""
    return str(date.today() - timedelta(days=5 if is_intraday(interval) else 365))


def candle_view(query) -> dict:
    """The chart-stream view of a card's params and window (`start` set, card_start when the
    card named none). ValueError when chart-stream has no candles for it."""
    symbol, interval = query.get("symbol", "AAPL").upper(), query.get("interval", "1d")
    if interval not in INTERVALS or not SYMBOL.fullmatch(symbol):
        raise ValueError(f"no live candles for {symbol} at {interval}")
    view = {"symbol": symbol, "mode": "candles", "interval": interval, "max_items": MAX_ITEMS,
            "start": _instant(query["start"])}
    if query.get("end"):
        view["end"] = _instant(query["end"], plus_day=True)
    return view


def chunked(message: dict, seq: int) -> list[str]:
    """`message` as one text, or as `chunk` texts (`seq` names the message) when too long."""
    text = json.dumps(message, separators=(",", ":"))
    if len(text) <= MAX_MESSAGE:
        return [text]
    pieces = [text[i:i + PIECE] for i in range(0, len(text), PIECE)]
    return [json.dumps({"kind": message["kind"], "type": "chunk", "seq": seq, "index": index,
                        "count": len(pieces), "text": piece}, separators=(",", ":"))
            for index, piece in enumerate(pieces)]


def stream_router(study_feed, chart_stream: ChartStream | None, study_refusal=lambda query: None) -> APIRouter:
    """The socket over `study_feed(query, send, close)` (router.py) and live-grid's
    `chart_stream`; None (no ARTS_CHARTS_LIVE_GRID_URL) refuses every socket. A query the study
    feed would refuse (`study_refusal`) is refused at the handshake, so the host backs off."""
    api = APIRouter()

    @api.websocket(STREAM_PATH)
    async def arts_chart_ws(ws: WebSocket) -> None:
        upstream, view, unserved = None, None, None
        query = dict(ws.query_params)
        # A card's symbol list streams its list:1, the ticker its main feed has always been.
        if "symbol" in query:
            query["symbol"] = query["symbol"].split(",")[0].strip()
        # The host sends no window: both feeds read the card's default, not /series' year, and
        # the studies warm up before it as the poll's padStart does (candle_view reads it unpadded).
        if not query.get("start"):
            query["start"] = card_start(query.get("interval", "1d"))
            query.setdefault("warmup", "auto")
        refusal = study_refusal(query)
        if refusal is not None:
            log.warning("arts_chart_ws refused: %s", refusal)
            await ws.close(code=1008)
            return
        try:
            view = candle_view(query)
        except ValueError as exc:  # live-grid has no candles for it: studies alone
            unserved = str(exc)
        try:
            if chart_stream is not None and view is not None:
                await chart_stream.lease(view["symbol"], LEASE_TTL_S)  # first, so ticks are on their way
                upstream = await chart_stream.open()
        except Exception as exc:  # noqa: BLE001 - any refusal: the card polls instead
            log.warning("arts_chart_ws refused: %s", type(exc).__name__)
        if chart_stream is None or (upstream is None and unserved is None):
            await ws.close(code=1013)
            return
        await ws.accept()
        lock, chunks = asyncio.Lock(), itertools.count(1)

        async def send(message: dict) -> None:
            async with lock:  # one message's chunks go out together
                for text in chunked(message, next(chunks)):
                    await ws.send_text(text)

        async def candles() -> None:
            nonlocal upstream
            if unserved is not None:
                await send({"kind": "candles", "type": "unavailable", "reason": unserved})
                await anyio.sleep_forever()
            try:
                empty = 0
                while True:
                    delivered = await follow(upstream, view, lambda m: send({"kind": "candles", **m}))
                    await upstream.close()
                    empty = 0 if delivered else empty + 1
                    if empty == EMPTY_SUBSCRIPTIONS:  # stop dialling: the card polls candles
                        upstream = None
                        await send({"kind": "candles", "type": "unavailable",
                                    "reason": "live candles keep resetting"})
                        await anyio.sleep_forever()
                    await asyncio.sleep(RESUBSCRIBE_S)
                    upstream = None
                    upstream = await chart_stream.open()
            except Exception as exc:  # noqa: BLE001 - Refused, or live-grid gone: the host retries
                log.warning("arts_chart_ws candles ended: %s", type(exc).__name__)
                reason = "live candles refused" if isinstance(exc, Refused) else "live candles unavailable"
                with suppress(Exception):
                    await ws.close(code=1011, reason=reason)

        async def lease() -> None:
            while view is not None:
                await asyncio.sleep(LEASE_RENEW_S)
                await chart_stream.lease(view["symbol"], LEASE_TTL_S)

        async def studies() -> None:
            await study_feed(query, lambda frame: send({"kind": "studies", **frame}),
                             ws.close)

        async def listen() -> None:
            # Receive-only: a frame from the client closes the socket; a disconnect ends it.
            if (await ws.receive())["type"] != "websocket.disconnect":
                with suppress(Exception):
                    await ws.close(code=1008, reason="receive-only")

        try:
            async with anyio.create_task_group() as group:
                async def until(job) -> None:  # the first job to end ends the socket
                    await job()
                    group.cancel_scope.cancel()
                for job in (candles, studies, listen):
                    group.start_soon(until, job)
                group.start_soon(lease)  # cancelled with the socket
        finally:
            if upstream is not None:
                with suppress(Exception):
                    await upstream.close()

    return api
