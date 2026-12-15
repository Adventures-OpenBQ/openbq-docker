# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive (api.massive.com) US-equity feed helpers. The API key is sent only
as a bearer header (REST) and never appears in a URL, log line or exception
text: failures log the status code or exception class name alone."""

import json
import logging
import threading
import time

import httpx
import websocket

from app.classify import classify, normalize
from app.gapfill import _stamp

log = logging.getLogger("live-grid")

MASSIVE_REST = "https://api.massive.com"
MASSIVE_WS = "wss://socket.massive.com/stocks"
RECONNECT_SECONDS = 5
# Consecutive reconnects with no kept trade before the client stops itself (stopped_reason
# reconnect_limit, surfaced as a refusal); FeedManager rebuilds it every STALE_AFTER. It also caps
# an owner (LIVE_GRID_MASSIVE_OWNER) retaking the socket, trades or not, so two owners stop fighting.
RECONNECT_LIMIT = 5
# An owner signed in this long before a max_connections knock-off was stable: its knock-off count restarts.
OWNER_STABLE_SECONDS = 60
# Form T / Extended Hours: pre/post-market trades are kept even though they do not update the day's high/low/open/close.
KEEP_CODES = frozenset({12})
# Status events that are not a refusal: the connect, auth and subscribe acks (wire strings per
# the branch plan; any other status, e.g. auth_failed, max_connections, error, is a refusal).
ACK_STATUSES = frozenset({"connected", "auth_success", "success"})


def _client() -> httpx.Client:
    return httpx.Client(timeout=10.0)


def _async_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10.0)


def _now_ms() -> int:
    return int(time.time() * 1000)


def _monotonic() -> float:
    return time.monotonic()


def _bearer(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"}


# live-grid spells US share classes with a dash (BRK-B, as EODHD does); Massive uses a dot (BRK.B),
# and for preferreds root + "p" + series with no separator (BAC-PL -> BACpL, bare BAC-P -> BACp).
def to_massive(symbol: str) -> str:
    root, dash, suffix = symbol.partition("-")
    if dash and suffix[:1] == "P" and suffix.isalpha():
        return f"{root}p{suffix[1:]}"
    return symbol.replace("-", ".")


def from_massive(symbol: str) -> str:
    root, p, series = symbol.partition("p")
    return f"{root}-P{series}" if p else symbol.replace(".", "-")


def fetch_trade_drop_codes(api_key: str) -> frozenset[int]:
    """Trade-condition ids that update neither consolidated high/low nor
    open/close. Fails open: any error yields an empty set (nothing dropped)."""
    codes: set[int] = set()
    url = MASSIVE_REST + "/v3/reference/conditions"
    params = {"asset_class": "stocks", "data_type": "trade", "limit": 1000}
    try:
        with _client() as client:
            while url:
                response = client.get(url, params=params, headers=_bearer(api_key))
                if response.status_code != 200:
                    log.warning("massive conditions fetch failed: HTTP %s", response.status_code)
                    return frozenset()
                body = response.json()
                for item in body.get("results") or []:
                    rules = (item.get("update_rules") or {}).get("consolidated") or {}
                    # a missing flag counts as updating, so the trade is kept
                    if rules.get("updates_high_low", True) or rules.get("updates_open_close", True):
                        continue
                    codes.add(item["id"])
                url, params = body.get("next_url"), None  # next_url already carries the cursor
    except Exception as exc:  # fail open
        log.warning("massive conditions fetch failed: %s", type(exc).__name__)
        return frozenset()
    return frozenset(codes - KEEP_CODES)


async def recent_minutes(symbol: str, api_key: str) -> list[dict]:
    """Recent closed 1m bars for one US equity as history rows (gapfill.parse_history's shape).
    Raises RuntimeError without the URL or key in the text."""
    if not api_key:
        raise RuntimeError("MASSIVE_API_KEY is not set")
    now = _now_ms()
    url = f"{MASSIVE_REST}/v2/aggs/ticker/{to_massive(symbol)}/range/1/minute/{now - 4 * 3600_000}/{now}"
    try:
        async with _async_client() as client:
            response = await client.get(url, params={"adjusted": "true", "sort": "asc", "limit": 5000},
                                        headers=_bearer(api_key))
    except httpx.HTTPError as exc:
        raise RuntimeError(f"massive recent minutes unreachable: {type(exc).__name__}") from None
    if response.status_code != 200:
        raise RuntimeError(f"massive recent minutes failed: HTTP {response.status_code}")
    try:
        results = response.json().get("results") or []
    except ValueError:
        raise RuntimeError("massive recent minutes: invalid response") from None
    forming = _stamp(now - now % 60_000)
    rows = []
    for bar in results:
        stamp = _stamp(bar.get("t")) if isinstance(bar, dict) else None
        if stamp is None or any(bar.get(k) is None for k in "ohlc"):
            continue
        if stamp >= forming:  # still-forming minute; fill_gaps wants closed bars
            continue
        rows.append({"date": stamp, "open": bar["o"], "high": bar["h"], "low": bar["l"],
                     "close": bar["c"], "volume": bar.get("v")})
    return rows[-120:]


def translate(event: dict, drop: frozenset[int]) -> dict | None:
    """A Massive trade event as live-grid's tick row, or None when it is not a kept trade."""
    if event.get("ev") != "T" or event.get("sym") is None or event.get("p") is None:
        return None
    if any(code in drop for code in event.get("c") or []):
        return None
    return {"s": from_massive(event["sym"]), "p": event["p"], "v": event.get("s"), "t": event.get("t")}


def is_connection_limit(status_msg: dict) -> bool:
    # Measured on the wire (2026-12-10): Massive keeps the newest connection on a key and sends the
    # older one this status, then closes it with code 1008.
    return status_msg.get("ev") == "status" and status_msg.get("status") == "max_connections"


class MassiveFeedClient:
    """Massive trade WebSocket. The key is held only to build the auth frame."""

    def __init__(self, api_key: str, feed: str, symbols: list[str], owner: bool = False,
                 wildcard: bool = False):
        self._api_key = api_key
        # LIVE_GRID_MASSIVE_WILDCARD: subscribe T.* (every US trade), not one T.<symbol> per watchlist symbol.
        # shortcut: the client still exists only while the watchlist holds a US symbol, and every trade
        # takes the per-tick Python path; give the tape its own always-on, batched path if that falls behind.
        self._wildcard = wildcard
        self.covers_all = wildcard  # FeedManager: a changed symbol set needs no new client
        # Owner of the key's one socket: a max_connections refusal reconnects (the newest
        # connection wins) instead of stopping the client.
        self._owner = owner
        self._feed = feed
        self._symbols = list(symbols)
        self._drop: frozenset[int] = frozenset()
        self._authed = False
        self._stopping = False
        self._wake = threading.Event()  # cuts the reconnect delay short on stop()
        self._reconnects = 0  # since the last kept trade
        self._knockoffs = 0  # an owner's max_connections in a row; a kept trade does not reset it
        self._signed_in_at = 0.0  # _monotonic() at the last auth_success
        self._ws: websocket.WebSocketApp | None = None
        self._thread: threading.Thread | None = None
        self.running = False
        self.data_list: list[dict] = []
        self.stopped_reason: str | None = None
        # The EODHD SDK's last-frame surface FeedManager._check_refusal reads: a refusal sets an
        # {"status", "message"} frame, a kept trade sets a code-less frame (clears the refusal).
        self.message: str | None = None

    def start(self) -> None:
        self._ws = websocket.WebSocketApp(
            MASSIVE_WS, on_open=self._on_open, on_message=self._on_message,
            on_error=self._on_error, on_close=self._on_close)
        self._thread = threading.Thread(target=self._run, daemon=True, name="massive-feed")
        self._thread.start()

    def _run(self) -> None:
        # Fetched here, not in start(): FeedManager calls start() on the event loop and this is a
        # blocking HTTP call. Fails open (empty set) like before.
        self._drop = fetch_trade_drop_codes(self._api_key)
        # Reconnects here, not via run_forever(reconnect=...): websocket-client 1.9.2 reports a drop
        # it is about to retry through no callback (handleDisconnect skips on_error and on_close), so
        # `running` could not fall. Without it every drop or failed connect ends in on_close and
        # run_forever returns. Checked before each run: run_forever resets keep_running, so a stop()
        # or terminal status that landed between runs would otherwise be lost.
        while not self._stopping and self.stopped_reason is None:
            try:
                self._ws.run_forever()
            except Exception as exc:
                log.warning("massive feed stopped: %s", type(exc).__name__)
            if self._stopping or self.stopped_reason is not None:
                break
            if self._knockoffs > RECONNECT_LIMIT:  # retook the socket RECONNECT_LIMIT times, lost it each time
                self.stopped_reason = "reconnect_limit"
                self.message = json.dumps({"status": "reconnect_limit", "message": (
                    f"another connection took this key's socket {self._knockoffs} times in a row; only one "
                    "stack per key may set LIVE_GRID_MASSIVE_OWNER")})
                break
            if self._reconnects >= RECONNECT_LIMIT:
                self.stopped_reason = "reconnect_limit"
                self.message = json.dumps({"status": "reconnect_limit", "message": (
                    f"connection dropped {RECONNECT_LIMIT + 1} times in a row with no trade")})
                break
            self._reconnects += 1
            self._wake.wait(RECONNECT_SECONDS)
        self.running = False

    def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        try:
            if self._ws is not None:
                self._ws.close()
        except Exception as exc:
            log.warning("massive feed stop failed: %s", type(exc).__name__)
        # run_forever may sit in a select of up to ~10s; the thread is a daemon, so wait only briefly
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.running = False

    def _on_open(self, ws) -> None:
        if self._stopping:  # a reconnect that raced stop()
            ws.close()
            return
        self._authed = False  # the server sends `connected` again, so auth and subscribe re-run

    def _on_message(self, ws, raw) -> None:
        try:
            events = json.loads(raw)
        except (TypeError, ValueError):
            return
        for event in events if isinstance(events, list) else [events]:
            if not isinstance(event, dict):
                continue
            if event.get("ev") == "status":
                self._on_status(ws, event)
            else:
                row = translate(event, self._drop)
                if row is not None:
                    self.data_list.append(row)
                    self.message = "{}"
                    self._reconnects = 0

    def _on_status(self, ws, event: dict) -> None:
        status = event.get("status")
        if status == "connected":
            ws.send(json.dumps({"action": "auth", "params": self._api_key}))
        elif status == "auth_success":
            self._authed = True
            self.running = True
            self._signed_in_at = _monotonic()
            if self._owner:  # the socket is retaken: end a max_connections refusal (code-less frame)
                self.message = "{}"
            params = "T.*" if self._wildcard else ",".join(f"T.{to_massive(s)}" for s in self._symbols)
            ws.send(json.dumps({"action": "subscribe", "params": params}))
        if status in ACK_STATUSES:
            return
        text = str(event.get("message") or f"status {status}")
        if self._api_key:
            text = text.replace(self._api_key, "***")
        self.message = json.dumps({"status": status, "message": text})
        if is_connection_limit(event) or status == "auth_failed":
            if not (self._owner and is_connection_limit(event)):
                self.stopped_reason = status
            else:
                if _monotonic() - self._signed_in_at >= OWNER_STABLE_SECONDS:
                    self._knockoffs = 0  # the last sign-in held: not a fight
                self._knockoffs += 1
            self.running = False
            # _run does not reconnect after a stopped_reason. FeedManager rebuilds auth_failed every
            # STALE_AFTER; max_connections stays stopped until a restart or watchlist change, except
            # for an owner, which _run reconnects like any drop (capped by RECONNECT_LIMIT knock-offs).
            ws.close()

    def _on_error(self, ws, error) -> None:
        # class name only: the message can embed the URL or a header
        log.warning("massive feed error: %s", type(error).__name__)

    def _on_close(self, ws, code, reason) -> None:
        self.running = False  # every drop ends here: run_forever runs without its own reconnect


class MassiveSnapshotClient:
    """Single-ticker snapshot in the EODHD real-time shape quotes._seed_one reads."""

    def __init__(self, api_key: str):
        self._api_key = api_key

    def get_live_stock_prices(self, ticker: str) -> dict:
        symbol = ticker[:-3] if ticker.upper().endswith(".US") else ticker
        url = f"{MASSIVE_REST}/v2/snapshot/locale/us/markets/stocks/tickers/{to_massive(symbol)}"
        try:
            with _client() as client:
                response = client.get(url, headers=_bearer(self._api_key))
            if response.status_code != 200:
                log.warning("massive snapshot failed: HTTP %s", response.status_code)
                return {}
            t = response.json().get("ticker") or {}
        except Exception as exc:  # callers degrade a falsy snapshot to a blank row
            log.warning("massive snapshot failed: %s", type(exc).__name__)
            return {}
        day = t.get("day") or {}
        return {
            "close": (t.get("lastTrade") or {}).get("p", day.get("c")),
            "previousClose": (t.get("prevDay") or {}).get("c"),
            "change": t.get("todaysChange"),
            "change_p": t.get("todaysChangePerc"),
            "volume": day.get("v"),
            "open": day.get("o"),
            "high": day.get("h"),
            "low": day.get("l"),
        }


class SeedDispatcher:
    """Seed client: US snapshots from Massive, everything else (crypto/forex quotes and
    every other method, e.g. symbol metadata) from the lazily built EODHD client."""

    def __init__(self, massive, eodhd_factory):
        self._massive = massive
        self._eodhd_factory = eodhd_factory
        self._eodhd = None

    def _eodhd_client(self):
        if self._eodhd is None:
            self._eodhd = self._eodhd_factory()
        return self._eodhd

    def get_live_stock_prices(self, ticker: str):
        if classify(normalize(ticker) or ticker) == "us":
            return self._massive.get_live_stock_prices(ticker=ticker)
        return self._eodhd_client().get_live_stock_prices(ticker=ticker)

    def __getattr__(self, name):
        return getattr(self._eodhd_client(), name)
