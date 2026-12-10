# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""The current session's minute bars from live-grid's kdb tick plane.

Two calls, both under live-grid's Basic-auth middleware with the stack's pair:

- `GET /api/subscriptions` -> `{pinned, leased, ...}`: the symbols live-grid
  holds at the vendor. Their union is what is covered, kept 60 s (a failure
  is "unknown", None, kept as long).
- `GET /ticks?symbol=&interval=1m&start=` -> `{symbol, interval, bars, span}`:
  the merged route of the live-composed-bars spec §4, kdb + lake only. Always
  `1m`, from the session's extended open: ComposedBars folds the minutes into
  the chart's interval, anchored at the session open, so one call per symbol
  serves every interval. Paced by HistoryPacer: reused 5 s (shorter than one
  1m bar), and after a failure (unreachable, 401, a 404 from a live-grid
  without the route) not asked again until its backoff passes -- 1 minute,
  doubling, capped at 15.

- `GET /symbol_meta?symbol=` -> `[{symbol, name, logo_url, ...}]`: the card header's name
  and logo (meta); the logo itself is fetched without credentials and inlined.

live-grid's `/series` is never called: it fetches EODHD history first.
Neither the URL nor the credentials reach a log line.

The live card's candles are a third conversation, a WebSocket: live-grid's chart-stream-v1
(`/chart_stream_ws`, live-grid app/chart_stream.py), held here for stream.py. ChartStream
opens it with the stack's pair; `follow` subscribes one candle view, pongs each heartbeat,
acks the cursor it holds and keeps the accepted candles (CandleBook, the 1.2.1 client's
lib/accepted/candles.ts ported, trusting live-grid's own outgoing validation).
"""
from __future__ import annotations

import asyncio
import base64
import itertools
import json
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone

import httpx
from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed

from arts_charts.classify import classify
from arts_charts.history_pacer import HistoryPacer

log = logging.getLogger("arts-charts.live-grid")

COVERAGE_S = 60.0
#: The longest a tape answer is reused: shorter than one 1m bar.
LIVE_REUSE_S = 5.0
TIMEOUT = 5.0  # a hung live-grid must not hold a chart for long: history serves alone
#: An inlined header logo's cap: live-grid's logos are small PNGs.
LOGO_MAX = 64 * 1024
#: A logo that could not be fetched is not asked again for this long (live-grid's own negative TTL).
LOGO_RETRY_S = 3600.0


def utc(raw) -> datetime:
    """An ISO stamp as an aware UTC datetime; a naive one is UTC (the tick plane's clock)."""
    at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    return at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at.astimezone(timezone.utc)


@dataclass(frozen=True)
class Tape:
    minutes: list[dict]          # live-grid's 1m bars, oldest first
    first: datetime | None       # span.first: the oldest tick held, or None (none held)


def _brief(exc: BaseException) -> str:
    status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
    return type(exc).__name__ + (f" {status}" if status else "")


class LiveGridBars:
    def __init__(self, base_url: str, auth: httpx.Auth | tuple[str, str] | None = None,
                 transport: httpx.AsyncBaseTransport | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self._base = base_url.rstrip("/")
        self._auth, self._transport, self._clock = auth, transport, clock
        self._covered: frozenset[str] | None = frozenset()  # None: unknown, live-grid failed
        self._refused: frozenset[str] = frozenset()
        self._covered_until = float("-inf")
        # ponytail: one pacer per symbol, never evicted -- bounded by the symbols charts ask for.
        self._pacers: dict[str, HistoryPacer] = {}
        self._logged: dict[str, BaseException] = {}  # a held failure is logged once, not per call
        # ponytail: inlined logos by URL, bounded by the symbols asked for; a failure is None until its retry time.
        self._logos: dict[str, tuple[str | None, float]] = {}

    async def _get(self, path: str, params: dict | None = None) -> dict:
        async with httpx.AsyncClient(timeout=TIMEOUT, auth=self._auth,
                                     transport=self._transport) as client:
            response = await client.get(self._base + path, params=params)
            response.raise_for_status()
            return response.json()

    async def meta(self, symbols: list[str]) -> dict[str, dict]:
        """live-grid's /symbol_meta name and logo by symbol, the logo inlined as a data: URI (a
        plugin frame shows data:/blob: images only, and no upstream URL may reach it); {} when
        live-grid cannot answer, so the header shows the ticker alone."""
        try:
            rows = await self._get("/symbol_meta", {"symbol": ",".join(symbols)})
        except Exception as exc:  # noqa: BLE001 - metadata is decoration, never a failure
            log.info("live-grid symbol_meta unavailable (%s)", _brief(exc))
            return {}
        rows = [row for row in (rows if isinstance(rows, list) else [])
                if isinstance(row, dict) and isinstance(row.get("symbol"), str)]
        logos = await asyncio.gather(*(self._logo(row.get("logo_url")) for row in rows))
        return {row["symbol"]: {"name": row.get("name") if isinstance(row.get("name"), str) else None,
                                "logo_url": logo} for row, logo in zip(rows, logos)}

    async def _logo(self, url) -> str | None:
        if not isinstance(url, str) or not url.startswith("https://"):
            return None
        held = self._logos.get(url)
        if held is None or (held[0] is None and self._clock() >= held[1]):
            self._logos[url] = (await self._fetch_logo(url), self._clock() + LOGO_RETRY_S)
        return self._logos[url][0]

    async def _fetch_logo(self, url: str) -> str | None:
        try:
            # No auth: the logo host is public, and the stack's pair is for live-grid alone.
            async with (httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as client,
                        client.stream("GET", url) as response):
                kind = response.headers.get("content-type", "").split(";")[0].strip()
                if response.status_code != 200 or not kind.startswith("image/"):
                    return None
                body = b""
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > LOGO_MAX:  # stop reading at the cap
                        return None
        except Exception:  # noqa: BLE001 - a bad URL (httpx.InvalidURL is no HTTPError) or fetch is just no logo
            return None
        return f"data:{kind};base64,{base64.b64encode(body).decode()}"

    async def covers(self, symbol: str) -> bool | None:
        """Whether live-grid holds `symbol` at the vendor; None when its subscriptions cannot
        be read (down, refusing, unreachable) or the vendor refuses its feed (`refused`)."""
        if self._clock() >= self._covered_until:
            try:
                payload = await self._get("/api/subscriptions")
                self._covered = frozenset(str(s).strip().upper() for s in
                                          [*payload["pinned"], *payload["leased"]])
                # Symbols the vendor refuses (e.g. its symbol limit): held, but no feed.
                self._refused = frozenset(str(s).strip().upper()
                                          for s in payload.get("refused") or ())
            except Exception as exc:  # noqa: BLE001 - live-grid down: coverage unknown
                log.warning("live-grid subscriptions unavailable (%s)", _brief(exc))
                self._covered = None
            self._covered_until = self._clock() + COVERAGE_S
        symbol = symbol.strip().upper()
        if self._covered is None or symbol in self._refused:
            return None
        return symbol in self._covered

    async def _tape(self, symbol, interval, start, _end, _provider) -> Tape:
        payload = await self._get("/ticks", {"symbol": symbol, "interval": interval,
                                             "start": start})
        span = payload["span"]
        bars = list(payload["bars"])
        for bar in bars:  # one bad bar fails the whole tape: the pacer holds it, history serves alone
            utc(bar["date"])
            for key in ("open", "high", "low", "close"):
                if isinstance(bar[key], bool) or not isinstance(bar[key], (int, float)):
                    raise ValueError(f"bar {key} is not a number")
        return Tape(bars, utc(span["first"]) if span else None)

    async def tape(self, symbol: str, start: datetime, fresh: bool = False) -> Tape | None:
        """The minutes from `start` (aware) and the span's first tick; None when live-grid
        cannot answer now (history serves alone)."""
        pacer = self._pacers.setdefault(symbol, HistoryPacer(
            self._tape, self._clock, reuse=lambda _interval: LIVE_REUSE_S))
        if fresh:
            pacer.refresh()
        try:
            return await pacer(symbol, "1m", start.astimezone(timezone.utc).isoformat(), "",
                               "live-grid")
        except Exception as exc:  # noqa: BLE001 - the pacer holds the failure until its backoff
            if self._logged.get(symbol) is not exc:
                self._logged[symbol] = exc
                log.warning("live-grid ticks unavailable for %s (%s)", symbol, _brief(exc))
            return None


#: live-grid's chart-stream-v1 socket and its own per-connection bound (app/chart_stream.py).
CHART_STREAM_PATH = "/chart_stream_ws"
CHART_FRAME_MAX = 8 * 1024 * 1024
#: An ack waits this long after the data it covers (the 1.2.1 client's debounce); live-grid
#: allows ten controls a second and wants an ack within 15 s, and heartbeats come every 5 s.
ACK_EVERY_S = 0.25
SUBSCRIPTION = "arts-chart"


class Refused(Exception):
    """live-grid closed the subscription on policy (1008: e.g. its subscription limit)."""


class ChartStream:
    """Opens live-grid's chart-stream socket. `authorization` gives the stack's pair per call:
    live-grid refuses this socket to anyone without it."""

    def __init__(self, base_url: str, authorization: Callable[[], str | None],
                 connect: Callable = ws_connect, transport: httpx.AsyncBaseTransport | None = None):
        self._base = base_url.rstrip("/")
        self._url = "ws" + self._base.removeprefix("http") + CHART_STREAM_PATH
        self._authorization, self._connect, self._transport = authorization, connect, transport

    async def lease(self, symbol: str, ttl: float) -> None:
        """Ask live-grid to hold `symbol` at the vendor for `ttl` seconds (its POST /subscribe,
        renewable). Without a lease or a pin live-grid has no ticks for the symbol, so its candle
        stream stays empty. Best effort: a refusal (its subscription cap, a symbol its feed cannot
        take) or a failure leaves the stream as it was, and the card polls."""
        header = self._authorization()
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT, transport=self._transport) as client:
                response = await client.post(self._base + "/subscribe",
                                             json={"symbols": [symbol], "ttl": ttl},
                                             headers={"Authorization": header} if header else None)
                response.raise_for_status()
        except Exception as exc:  # noqa: BLE001 - never the socket's failure
            log.warning("live-grid lease not taken (%s)", _brief(exc))

    async def open(self):
        """An open socket, or an exception: refused (403), unreachable, or timed out."""
        header = self._authorization()
        return await self._connect(self._url, open_timeout=TIMEOUT, max_size=CHART_FRAME_MAX,
                                   additional_headers={"Authorization": header} if header else None)


def _seq(cursor: dict) -> int:
    return int(cursor["seq"])


def quote_volume(bar: dict) -> float:
    """A crypto bar's volume in its quote currency (dollars for BTC-USD), as the history providers
    count it: live-grid's crypto feed counts the coins traded (a trade's `q`). Coins times the
    bar's vwap, its close when it has none."""
    return (bar.get("volume") or 0) * (bar.get("vwap") or bar["close"])


def drawable(rows, quote: bool = False) -> list[dict]:
    """Candles the chart draws: a bucket with no trade yet (null prices) is left out. `quote`: a
    crypto view, its volume in the quote currency (quote_volume)."""
    return [{"time": int(utc(row["key"]["bucket_start"][:19]).timestamp()), "open": row["open"],
             "high": row["high"], "low": row["low"], "close": row["close"],
             "volume": quote_volume(row) if quote else row["volume"] or 0}
            for row in rows if None not in (row["open"], row["high"], row["low"], row["close"])]


class CandleBook:
    """One subscription's accepted candles by bucket, newest `max_items` kept."""

    def __init__(self, max_items: int, quote: bool = False):
        self.max_items, self.rows, self.stage, self.quote = max_items, {}, None, quote
        self.generation: str | None = None
        self.cursor: dict | None = None
        self.floor = ""

    def _trim(self) -> None:
        kept = sorted(at for at in self.rows if at >= self.floor)
        if len(kept) > self.max_items:
            kept = kept[-self.max_items:]
            self.floor = kept[0]
        self.rows = {at: self.rows[at] for at in kept}

    def receive(self, frame: dict) -> dict | None:
        """The downstream message `frame` makes -- a whole `snapshot` or a `change` of the
        candles it moved -- or None."""
        kind = frame["type"]
        if kind == "snapshot_begin":
            self.generation, self.cursor = frame["generation"], None
            self.stage = {"rows": {}, "floor": frame["view_floor"]["bucket_start"],
                          "complete": frame["coverage"]["complete"], "truncated": frame["truncated"]}
            return None
        if frame.get("generation") != self.generation:
            return None
        if kind == "snapshot_chunk" and self.stage is not None:
            self.stage["rows"].update((c["key"]["bucket_start"], c) for c in frame["items"])
        elif kind == "snapshot_end" and self.stage is not None:
            stage, self.stage = self.stage, None
            self.rows, self.floor, self.cursor = stage["rows"], stage["floor"], frame["cursor"]
            self._trim()
            return {"type": "snapshot", "candles": drawable((self.rows[at] for at in sorted(self.rows)), self.quote),
                    "complete": stage["complete"], "truncated": stage["truncated"]}
        elif kind == "candles" and self.cursor is not None:
            moved = []
            for row in frame["candles"]:
                at, old = row["key"]["bucket_start"], self.rows.get(row["key"]["bucket_start"])
                if at >= self.floor and (old is None or _seq(row["revision"]) > _seq(old["revision"])):
                    self.rows[at] = row
                    moved.append(at)
            self._trim()
            if _seq(frame["through_cursor"]) > _seq(self.cursor):
                self.cursor = frame["through_cursor"]
            changed = drawable((self.rows[at] for at in sorted(moved) if at in self.rows), self.quote)
            return {"type": "change", "candles": changed} if changed else None
        return None


async def follow(upstream, view: dict, emit: Callable[[dict], Awaitable[None]],
                 clock: Callable[[], float] = time.monotonic) -> bool:
    """Subscribe `view` on `upstream` and `emit` its candle messages until live-grid asks for a
    resync or the socket drops (returns whether a snapshot was emitted: the caller subscribes
    afresh, which resnapshots). Refused when live-grid closes it on policy: do not retry."""
    requests = itertools.count(1)

    async def control(kind: str, **fields) -> None:
        await upstream.send(json.dumps({"protocol_version": 1, "type": kind,
                                        "subscription_id": SUBSCRIPTION,
                                        "request_id": f"arts-{next(requests)}", **fields}))

    book = CandleBook(view["max_items"], quote=classify(view["symbol"]) == "crypto")
    owed_since, snapshotted = None, False
    try:
        await control("subscribe", view=view)
        while True:
            frame = json.loads(await upstream.recv())
            kind = frame.get("type")
            if kind in ("resync_required", "error"):
                log.info("live-grid chart-stream reset the subscription (%s)", frame.get("reason"))
                return snapshotted
            if (message := book.receive(frame)) is not None:
                await emit(message)
                snapshotted = snapshotted or message["type"] == "snapshot"
            if frame.get("generation") != book.generation or book.cursor is None:
                continue
            if kind == "heartbeat":
                await control("pong", generation=book.generation)
            elif kind in ("snapshot_end", "candles") and owed_since is None:
                owed_since = clock()
            if owed_since is not None and clock() - owed_since >= ACK_EVERY_S:
                await control("ack", generation=book.generation, cursor=book.cursor)
                owed_since = None
    except ConnectionClosed as exc:
        if exc.rcvd is not None and exc.rcvd.code == 1008:
            raise Refused(exc.rcvd.reason or "refused") from None
        return snapshotted
