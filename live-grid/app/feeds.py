# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""One official-SDK websocket client per EODHD feed, driven by grid subscriptions."""

import asyncio
import json
import logging
import os
import signal
import time
from datetime import datetime, timezone

import re

from app.classify import FEEDS, classify, normalize, split_by_feed
from app.quotes import QuoteTable

log = logging.getLogger("live-grid")

PRUNE_INTERVAL = 60.0  # seconds between rolling-window prunes of the tick cache
LIVENESS_INTERVAL = 60.0  # seconds between zombie-feed checks
STALE_AFTER = float(os.getenv("LIVE_GRID_FEED_STALE_S", "300"))


def _expect_ticks(feed: str, when: datetime | None = None, *, whole_tape: bool = False) -> bool:
    """Whether a healthy feed should be delivering ticks right now.

    crypto trades around the clock. For us, weekdays 14:30-20:00 UTC is
    inside NYSE regular hours whether the US is on EST or EDT, so silence
    there is never the market's fault.

    `whole_tape`: the client carries every US trade (Massive T.*), extended hours included
    (04:00-20:00 New York), and some symbol trades in any five minutes of them. Weekdays
    09:00-24:00 UTC is inside those hours on EST and on EDT alike.
    """
    # ponytail: ignores US market holidays (worst case: one spurious rebuild
    # per STALE_AFTER on a holiday) and never expects forex ticks (feed is
    # unused on this deployment). Add a holiday calendar / forex sessions if
    # either ever matters.
    if feed == "crypto":
        return True
    if feed != "us":
        return False
    now = when if when is not None else datetime.now(timezone.utc)
    if whole_tape:
        return now.weekday() < 5 and now.hour >= 9
    return now.weekday() < 5 and (14, 30) <= (now.hour, now.minute) < (20, 0)


def _build_client(api_key: str, feed: str, symbols: list[str]):
    """Construct the official WebSocketClient without clobbering signal handlers.

    The SDK registers SIGINT/SIGTERM handlers in __init__ (fine for its CLI
    demo, fatal for a server: uvicorn/docker-stop would break). Snapshot and
    restore around construction. Must run on the main thread — signal.signal
    raises ValueError anywhere else.
    """
    # pylint: disable=import-outside-toplevel
    from eodhd import WebSocketClient

    prev_int = signal.getsignal(signal.SIGINT)
    prev_term = signal.getsignal(signal.SIGTERM)
    try:
        # max_symbols: the SDK's own guard defaults to 50, the basic plan's allowance, and
        # refusing here took the whole feed down at the 51st symbol. LIVE_GRID_MAX_SYMBOLS
        # (main._admit) is this service's cap and EODHD's server is the authority.
        return WebSocketClient(
            api_key=api_key, endpoint=feed, symbols=list(symbols), store_data=True,
            max_symbols=len(symbols),
        )
    finally:
        signal.signal(signal.SIGINT, prev_int)
        signal.signal(signal.SIGTERM, prev_term)


# The SDK's refusal of one symbol (eodhd/websocketclient.py), which fails the whole client.
_INVALID_SYMBOL = re.compile(r"Symbol is invalid: (\S+)")


def _stop_quietly(client) -> None:
    try:
        client.stop()
    except Exception as exc:  # noqa: BLE001 -- best-effort teardown
        log.warning("error stopping feed client: %s", exc)


class FeedManager:
    """Tracks grid connections; keeps EODHD subscriptions equal to their union."""

    def __init__(
        self,
        api_key: str,
        quotes: QuoteTable,
        *,
        client_factory=_build_client,
        drain_interval: float = 0.2,
        rebuild_delay: float = 1.0,
        recorder=None,
        clock=time.monotonic,
        always_on: frozenset[str] = frozenset(),
    ) -> None:
        self._api_key = api_key
        self.quotes = quotes
        self._client_factory = client_factory
        self._drain_interval = drain_interval
        self._rebuild_delay = rebuild_delay
        self.recorder = recorder
        self._conns: dict[str, dict[str, set[str]]] = {}  # conn_id -> feed -> symbols
        self._dirty: dict[str, set[str]] = {}  # conn_id -> symbols with fresh ticks
        self._quote_ready: dict[str, asyncio.Event] = {}  # only actual quote publishers
        self._delivery = dict(wait_calls=0, dirty_notifications=0)
        self._subscribers: dict[str, dict[str, set[str]]] = {feed: {} for feed in FEEDS}
        self._clients: dict[str, object] = {}  # feed -> SDK WebSocketClient
        self._active: dict[str, frozenset[str]] = {}  # feed -> wanted set last synced
        # feed -> wanted symbols the feed cannot take (L1): left out of the client, warned once
        self._rejected: dict[str, set[str]] = {feed: set() for feed in FEEDS}
        # feed -> EODHD's refusal message while its subscription stands refused, else None
        self._refused: dict[str, str | None] = {feed: None for feed in FEEDS}
        self.bad_messages = 0  # feed messages apply_tick raised on, skipped (L4)
        # Feeds whose client is kept up with no symbol wanted: a collector on the vendor's
        # every-symbol subscription (LIVE_GRID_MASSIVE_WILDCARD) records the tape whether or not
        # anything is pinned or leased. The first sync builds them, so one is pending from the start.
        self._always_on = frozenset(always_on)
        self._rebuild_pending = bool(self._always_on)
        self._last_rebuild = float("-inf")
        # -inf, not 0.0, and for the same reason as _last_rebuild above:
        # loop.time() is CLOCK_MONOTONIC, so 0.0 is not a harmless "long
        # ago" -- it is a real instant this host may not have reached yet.
        # Comparing against it made the startup prune depend on machine
        # uptime, skipping it entirely on a host booted less than
        # PRUNE_INTERVAL ago (a CI runner is exactly that).
        self._last_prune = float("-inf")
        self._clock = clock
        self._last_tick: dict[str, float] = {}  # feed -> clock() at last buffer activity
        self._last_liveness = float("-inf")

    # -- subscription tracking ------------------------------------------------
    def register(self, conn_id: str, symbols: list[str]) -> None:
        # _dirty FIRST. These are two separate statements, so another thread
        # can observe the dict between them; establishing the dirty set before
        # the connection becomes visible means "conn_id is in _conns" always
        # implies "conn_id is in _dirty". The reverse order let a caller that
        # waited on _conns write a dirty mark into a dict that did not have the
        # key yet -- the mark went nowhere and the row was never flushed.
        self._dirty.setdefault(conn_id, set())
        wanted = split_by_feed(symbols)
        self._remove_subscriber(conn_id)
        self._conns[conn_id] = wanted
        self._dirty[conn_id].intersection_update(set().union(*wanted.values()))
        ready = self._quote_ready.get(conn_id)
        if ready is not None:
            ready.set() if self._dirty[conn_id] else ready.clear()
        for feed, symbols_for_feed in wanted.items():
            for symbol in symbols_for_feed:
                self._subscribers[feed].setdefault(symbol, set()).add(conn_id)
        self._rebuild_pending = True

    def _remove_subscriber(self, conn_id: str) -> None:
        for feed, symbols in self._conns.get(conn_id, {}).items():
            for symbol in symbols:
                subscribers = self._subscribers[feed][symbol]
                subscribers.remove(conn_id)
                if not subscribers:
                    del self._subscribers[feed][symbol]

    def unregister(self, conn_id: str) -> None:
        self._remove_subscriber(conn_id)
        self._conns.pop(conn_id, None)
        self._dirty.pop(conn_id, None)
        ready = self._quote_ready.pop(conn_id, None)
        if ready is not None:
            ready.set()  # release an idle publisher without leaving a notification entry
        self._rebuild_pending = True

    def mark_dirty(self, symbol: str, *, feed=None) -> None:
        """Event-loop-only notification for a changed tick or live seed merge."""
        feed = classify(symbol) if feed is None else feed
        for conn_id in self._subscribers[feed].get(symbol, ()):
            self._dirty[conn_id].add(symbol)
            ready = self._quote_ready.get(conn_id)
            if ready is not None:
                ready.set()
                self._delivery["dirty_notifications"] += 1

    def delivery_stats(self) -> dict:
        return {**self._delivery, "waiters": len(self._quote_ready)}

    def is_registered(self, conn_id: str) -> bool:
        return conn_id in self._conns

    def is_subscribed(self, conn_id: str, symbol: str) -> bool:
        return symbol in self._conns.get(conn_id, {}).get(classify(symbol), ())

    async def wait_dirty(self, conn_id: str) -> bool:
        # Event-loop owned like _dirty. SDK threads append buffers; they never
        # mutate these sets/events. Check the set before waiting to cover a
        # drain that finished before this publisher started waiting.
        self._delivery["wait_calls"] += 1
        ready = self._quote_ready.setdefault(conn_id, asyncio.Event())
        while not self._dirty.get(conn_id):
            ready.clear()
            await ready.wait()
            if self._quote_ready.get(conn_id) is not ready:
                return False
        return True

    def pop_dirty(self, conn_id: str) -> set[str]:
        dirty = self._dirty.get(conn_id)
        if not dirty:
            return set()
        out = set(dirty)
        dirty.clear()
        ready = self._quote_ready.get(conn_id)
        if ready is not None:
            ready.clear()
        return out

    def status(self) -> dict:
        now = self._clock()
        return {
            feed: {
                "symbols": sorted(self._active.get(feed, frozenset()) - self._rejected[feed]),
                "running": bool(getattr(self._clients.get(feed), "running", False)),
                "stopped_reason": getattr(self._clients.get(feed), "stopped_reason", None),
                # Age of the last buffer activity -- the honest liveness
                # signal; `running` is only the SDK's connection flag.
                "last_tick_age_s": (
                    round(now - self._last_tick[feed], 1) if feed in self._last_tick else None
                ),
                "refused": self._refused[feed],
            }
            for feed in FEEDS
        }

    def _union(self, feed: str) -> frozenset[str]:
        out: set[str] = set()
        for by_feed in self._conns.values():
            out |= by_feed[feed]
        return frozenset(out)

    # -- EODHD client lifecycle -------------------------------------------------
    async def _sync_feeds(self) -> None:
        """Rebuild any feed whose wanted symbol set changed (the SDK fixes
        symbols at construction, so a change means stop + new client)."""
        for feed in FEEDS:
            want = self._union(feed)
            # An always-on feed with no client (never built, failed to start, or dropped as a
            # zombie) is built even though its wanted set did not change.
            missing = feed in self._always_on and feed not in self._clients
            if want == self._active.get(feed, frozenset()) and not missing:
                continue
            # A client on the vendor's every-symbol subscription (Massive T.*) already carries
            # any symbol: rebuilding it would drop the whole tape for the reconnect. An always-on
            # one is kept when the last symbol goes, too.
            if (want or feed in self._always_on) and getattr(self._clients.get(feed), "covers_all", False) is True:
                self._active[feed] = want
                continue
            client = self._clients.pop(feed, None)
            if client is not None:
                # stop() joins reader threads -- do it off the event loop.
                await asyncio.to_thread(_stop_quietly, client)
            # L1: a symbol the SDK refuses ("Symbol is invalid: X") made it refuse the whole
            # set, so the feed stayed down for every symbol of its class and every sync
            # retried. Each such symbol is left out, with one warning; the rest start.
            rejected = self._rejected[feed]
            rejected &= want  # a symbol no longer wanted may be warned about again
            for sym in sorted(want - rejected):
                if normalize(sym) != sym:
                    self._reject(feed, sym, "not a feed symbol")
            while want - rejected or missing:
                missing = False  # one attempt; _check_liveness asks again if it fails
                try:
                    # Construct on the event-loop (main) thread: see _build_client.
                    new = self._client_factory(self._api_key, feed, sorted(want - rejected))
                    new.start()
                    self._clients[feed] = new
                    # Fresh client, fresh grace period for the liveness check.
                    self._last_tick[feed] = self._clock()
                    break
                except Exception as exc:  # noqa: BLE001 -- feed stays down, app stays up
                    bad = _INVALID_SYMBOL.fullmatch(str(exc))
                    if bad and bad.group(1) in want - rejected:
                        self._reject(feed, bad.group(1), str(exc))
                        continue
                    log.warning(
                        "failed to start EODHD %s feed for %s: %s", feed, sorted(want), exc
                    )
                    want = frozenset()
                    break
            self._active[feed] = want

    def _reject(self, feed: str, sym: str, why: str) -> None:
        self._rejected[feed].add(sym)
        log.warning("EODHD %s feed: leaving out %s (%s); the rest of the feed starts", feed, sym, why)


    def drain_pending(self) -> None:
        """Apply queued SDK ticks on the owning event loop before publication.

        Reuse the periodic drain's recording and dirty notifications, without
        waiting for its next timer or any recorder I/O. Empty publishers do no
        parsing; the periodic loop still owns flushing and feed maintenance.
        """
        if any(getattr(client, "data_list", None) for client in self._clients.values()):
            self._drain_all()

    def _drain_all(self) -> None:
        """Parse new SDK buffer entries, apply to quotes, mark subscribers dirty."""
        for feed, client in list(self._clients.items()):
            self._check_refusal(feed, client)
            buf = getattr(client, "data_list", None)
            if not buf:
                continue
            # SDK thread appends at the tail; only we delete from the head.
            n = len(buf)
            raw = buf[:n]
            del buf[:n]
            # Buffer activity is connection-level liveness, parseable or not.
            self._last_tick[feed] = self._clock()
            changed: set[str] = set()
            try:
                for item in raw:
                    try:
                        msg = json.loads(item) if isinstance(item, str) else item
                    except (TypeError, ValueError):
                        continue
                    if not isinstance(msg, dict):
                        continue
                    try:
                        sym = self.quotes.apply_tick(feed, msg)
                    except Exception:  # noqa: BLE001 -- L4: one bad message must not kill run()
                        self.bad_messages += 1
                        if self.bad_messages == 1:
                            log.warning("could not apply a %s feed message; skipping (counted in "
                                        "/health feeds_bad_messages): %.200r", feed, msg, exc_info=True)
                        continue
                    if sym:
                        changed.add(sym)
            finally:
                # Every tick reaches quote arithmetic/recording above. Only dirty
                # notifications coalesce, including progress before a later error.
                for sym in changed:
                    self.mark_dirty(sym, feed=feed)

    def _check_refusal(self, feed: str, client) -> None:
        """Track the vendor's refusal of a feed's subscription (EODHD, or Massive via its client).

        The SDK keeps control frames ({"status_code": ...}, and the {"status": ...} auth
        refusal) out of data_list, but every raw frame lands in client.message. A refused
        subscription gets no ticks after it, so the refusal stays the last frame. A 200 ack is
        neither: a rebuilt client's connect ack must not end a refusal it is about to repeat.
        """
        try:
            frame = json.loads(getattr(client, "message", None))
        except (TypeError, ValueError):
            return
        if not isinstance(frame, dict):
            return
        code = frame.get("status_code", frame.get("status"))
        if code is None:
            if self._refused[feed] is not None:
                self._refused[feed] = None
                log.info("%s feed recovered: the vendor accepted the connection again or a trade arrived", feed)
        elif code != 200:
            message = str(frame.get("message") or f"status {code}")[:200]
            if message != self._refused[feed]:
                self._refused[feed] = message
                # Massive: terminal (see _check_liveness) unless this stack owns the key's socket,
                # in which case the client sets no stopped_reason and reconnects by itself.
                if code == "max_connections" and getattr(client, "stopped_reason", None) == code:
                    log.warning("%s feed refused: %s; another connection holds this key's socket, so it "
                                "is not retried: restart live-grid or change the watchlist", feed, message)
                elif code == "max_connections":
                    log.warning("%s feed refused: %s; another connection took this key's socket and this "
                                "stack owns it (LIVE_GRID_MASSIVE_OWNER), so it reconnects", feed, message)
                else:
                    log.warning("%s feed refused: %s; keeping its %d symbols, retrying every %.0fs",
                                feed, message, len(self._active.get(feed, ())), STALE_AFTER)

    async def _check_liveness(self, when: datetime | None = None) -> None:
        """Detect a zombie feed: connected, 'running', delivering nothing.

        Observed 2026-09-01: a second consumer on the same EODHD key left the
        us feed connected but silent for ~20 hours while status() reported
        running=True. The SDK's flag also survives its own "Max reconnect
        attempts reached" give-up. A feed with no buffer activity for
        STALE_AFTER during expected market activity is stopped and dropped
        here directly -- _sync_feeds is the only other place that mutates
        _active, and it no-ops when `want` already equals `_active` (e.g. the
        feed's last subscriber unregistered between detection and the next
        sync), which would otherwise strand the zombie client in _clients
        forever. Dropping it here means _sync_feeds sees the feed as absent
        and rebuilds only if there is still a non-empty `want`. Resetting
        _last_tick bounds the churn to one rebuild per STALE_AFTER even if
        the feed stays silent.
        """
        now = self._clock()
        if now - self._last_liveness < LIVENESS_INTERVAL:
            return
        self._last_liveness = now
        # An always-on feed that failed to start has no client to find silent: ask for it again.
        if any(feed not in self._clients for feed in self._always_on):
            self._rebuild_pending = True
        for feed in list(self._clients):
            # Another connection holds the key's one socket (Massive): a retry would only fight it.
            # An owner (LIVE_GRID_MASSIVE_OWNER) never sets this; its client reconnects by itself.
            if getattr(self._clients[feed], "stopped_reason", None) == "max_connections":
                continue
            # A refused feed is retried at any hour: the refusal, not the market, keeps it silent.
            whole_tape = getattr(self._clients[feed], "covers_all", False) is True
            if not (_expect_ticks(feed, when, whole_tape=whole_tape) or self._refused[feed]):
                continue
            age = now - self._last_tick.get(feed, now)
            if age < STALE_AFTER:
                continue
            log.warning(
                "%s feed silent for %.0fs during expected activity -- rebuilding", feed, age
            )
            client = self._clients.pop(feed, None)
            if client is not None:
                # stop() joins the SDK's reader thread -- offload it like
                # _sync_feeds does. A wedged SDK is exactly the case this
                # feature exists for; blocking the event loop here would
                # stall tick draining and syncs for every other feed.
                await asyncio.to_thread(_stop_quietly, client)
            self._active.pop(feed, None)
            self._last_tick[feed] = now
            self._rebuild_pending = True

    async def stop_all(self) -> None:
        for feed in list(self._clients):
            client = self._clients.pop(feed)
            await asyncio.to_thread(_stop_quietly, client)
        self._active = {}
        # The registrations still stand: a run() restarted after a crash (L4, main.supervise)
        # must rebuild what this stopped.
        self._rebuild_pending = True

    async def run(self) -> None:
        """Drain ticks and apply pending subscription changes until cancelled."""
        try:
            while True:
                await asyncio.sleep(self._drain_interval)
                if self._rebuild_pending:
                    now = asyncio.get_running_loop().time()
                    if now - self._last_rebuild >= self._rebuild_delay:
                        self._rebuild_pending = False
                        self._last_rebuild = now
                        await self._sync_feeds()
                self._drain_all()
                await self._check_liveness()
                if self.recorder is not None:
                    try:
                        # to_thread keeps the event loop free; the recorder's store
                        # marshals the actual PyKX call onto its own owner thread.
                        await asyncio.to_thread(self.recorder.flush)
                        now = asyncio.get_running_loop().time()
                        if now - self._last_prune >= PRUNE_INTERVAL:
                            self._last_prune = now
                            await asyncio.to_thread(self.recorder.prune)
                    except Exception:  # noqa: BLE001 - recording must never break the feed
                        log.debug("tick recorder flush/prune failed", exc_info=True)
        finally:
            await self.stop_all()
