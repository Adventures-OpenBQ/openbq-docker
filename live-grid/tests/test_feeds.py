# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Tests for app.feeds.FeedManager (SDK client mocked via factory)."""

import asyncio
import json
from unittest.mock import MagicMock

import pytest

import app.feeds as feeds_mod
from app.feeds import FeedManager
from app.quotes import QuoteTable


def make_manager(factory) -> FeedManager:
    return FeedManager("test_key", QuoteTable(), client_factory=factory, rebuild_delay=0.0)


class TestSyncFeeds:
    def test_builds_one_client_per_feed(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["BRK-B", "BF-B", "AAPL", "BTC-USD", "EURUSD"])
        asyncio.run(m._sync_feeds())
        by_feed = {c.feed: c.symbols for c in fake_ws_client_factory.built}
        assert by_feed == {"us": ["AAPL", "BF-B", "BRK-B"], "crypto": ["BTC-USD"], "forex": ["EURUSD"]}
        for c in fake_ws_client_factory.built:
            c.start.assert_called_once()

    def test_no_rebuild_when_union_unchanged(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m.register("c2", ["AAPL"])  # same union
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1

    def test_an_every_symbol_client_is_not_rebuilt_for_a_new_symbol(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].covers_all = True  # Massive T.*
        m.register("c2", ["PLTR"])
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1
        fake_ws_client_factory.built[0].stop.assert_not_called()
        assert m.status()["us"]["symbols"] == ["AAPL", "PLTR"]

    def test_an_always_on_feed_is_built_with_no_symbol_wanted(self, fake_ws_client_factory):
        m = FeedManager("k", QuoteTable(), client_factory=fake_ws_client_factory, rebuild_delay=0.0,
                        always_on=frozenset({"us"}))
        assert m._rebuild_pending  # nothing registers, so the first sync is asked for at once
        asyncio.run(m._sync_feeds())
        assert [(c.feed, c.symbols) for c in fake_ws_client_factory.built] == [("us", [])]
        fake_ws_client_factory.built[0].start.assert_called_once()
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1

    def test_an_always_on_every_symbol_client_outlives_its_last_symbol(self, fake_ws_client_factory):
        m = FeedManager("k", QuoteTable(), client_factory=fake_ws_client_factory, rebuild_delay=0.0,
                        always_on=frozenset({"us"}))
        asyncio.run(m._sync_feeds())
        client = fake_ws_client_factory.built[0]
        client.covers_all = True  # Massive T.*
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m.unregister("c1")
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1 and m._clients["us"] is client
        client.stop.assert_not_called()
        assert m.status()["us"]["symbols"] == []

    def test_an_always_on_feed_that_failed_to_start_is_asked_for_again(self, fake_ws_client_factory):
        calls = {"n": 0}

        def flaky(api_key, feed, symbols):
            calls["n"] += 1
            if calls["n"] == 1:
                raise KeyError("MASSIVE_API_KEY")
            return fake_ws_client_factory(api_key, feed, symbols)

        t = {"now": 1000.0}
        m = FeedManager("k", QuoteTable(), client_factory=flaky, rebuild_delay=0.0,
                        always_on=frozenset({"us"}), clock=lambda: t["now"])
        asyncio.run(m._sync_feeds())
        assert "us" not in m._clients
        m._rebuild_pending = False
        asyncio.run(m._check_liveness())
        assert m._rebuild_pending
        asyncio.run(m._sync_feeds())
        assert "us" in m._clients and calls["n"] == 2

    def test_a_feed_that_is_not_always_on_still_waits_for_a_symbol(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        assert not m._rebuild_pending
        asyncio.run(m._sync_feeds())
        assert fake_ws_client_factory.built == []

    def test_union_shrinks_on_unregister(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL", "MSFT"])
        m.register("c2", ["AAPL"])
        asyncio.run(m._sync_feeds())
        assert fake_ws_client_factory.built[0].symbols == ["AAPL", "MSFT"]
        m.unregister("c1")
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].stop.assert_called_once()
        assert fake_ws_client_factory.built[1].symbols == ["AAPL"]

    def test_empty_union_stops_client(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m.unregister("c1")
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].stop.assert_called_once()
        assert m.status()["us"]["symbols"] == []

    def test_factory_failure_keeps_manager_alive(self, fake_ws_client_factory):
        def broken(api_key, feed, symbols):
            raise RuntimeError("bad key")

        m = FeedManager("k", QuoteTable(), client_factory=broken, rebuild_delay=0.0)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())  # must not raise
        assert m.status()["us"]["running"] is False


class TestDrain:
    def test_ticks_update_quotes_and_route_dirty(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        m.register("c2", ["MSFT"])
        asyncio.run(m._sync_feeds())
        us = next(c for c in fake_ws_client_factory.built if c.feed == "us")
        us.data_list.append(json.dumps({"s": "AAPL", "p": 190.5, "q": 10, "t": 1700000000000}))
        m._drain_all()
        assert m.quotes.rows["AAPL"]["price"] == 190.5
        assert m.pop_dirty("c1") == {"AAPL"}
        assert m.pop_dirty("c2") == set()
        assert us.data_list == []  # consumed prefix trimmed

    def test_pop_dirty_clears(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        us = fake_ws_client_factory.built[0]
        us.data_list.append(json.dumps({"s": "AAPL", "p": 1.0}))
        m._drain_all()
        assert m.pop_dirty("c1") == {"AAPL"}
        assert m.pop_dirty("c1") == set()

    def test_garbage_messages_skipped(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        us = fake_ws_client_factory.built[0]
        us.data_list.extend(["not json", json.dumps({"status": "ok"})])
        m._drain_all()  # must not raise
        assert m.pop_dirty("c1") == set()


async def _wait_until(condition, timeout: float = 5.0, poll_interval: float = 0.005) -> None:
    """Poll `condition` until it's true; raise (never silently pass) if `timeout` expires.

    `timeout` is a backstop against a genuine hang, not the success signal --
    it exists so a broken condition fails loudly instead of hanging the suite.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not condition():
        if loop.time() >= deadline:
            raise asyncio.TimeoutError(f"condition not met within {timeout}s: {condition!r}")
        await asyncio.sleep(poll_interval)


async def _run_until(manager: FeedManager, condition, timeout: float = 5.0) -> None:
    """Run manager.run() until `condition()` holds, then cancel it cleanly.

    Bounds progress by an observable condition instead of wall clock: real
    cycle duration is unbounded under thread-pool contention (each cycle can
    do up to two asyncio.to_thread round-trips for the recorder), so a fixed
    sleep can't reliably guarantee even one cycle completed.
    """
    task = asyncio.create_task(manager.run())
    try:
        await _wait_until(condition, timeout=timeout)
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


class TestRecorderIntegration:
    def test_flush_runs_every_drain_cycle_when_a_recorder_is_present(self, fake_ws_client_factory):
        recorder = MagicMock()
        m = FeedManager(
            "k", QuoteTable(), client_factory=fake_ws_client_factory,
            drain_interval=0.01, rebuild_delay=0.0, recorder=recorder,
        )
        asyncio.run(_run_until(m, lambda: recorder.flush.called))
        assert recorder.flush.called

    def test_no_recorder_means_no_flush_calls(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)  # recorder=None by default
        # No recorder means nothing to observe recorder-side, so watch the
        # drain cycle itself: wait for a couple of cycles to prove the manager
        # actually ran for a while with no recorder attached, without raising.
        calls = {"n": 0}
        real_drain_all = m._drain_all

        def counting_drain_all():
            calls["n"] += 1
            real_drain_all()

        m._drain_all = counting_drain_all
        asyncio.run(_run_until(m, lambda: calls["n"] >= 2))  # must not raise

    def test_prune_only_fires_once_per_interval(self, fake_ws_client_factory):
        # _last_prune starts at -inf, so the first drain cycle always clears
        # the interval check and the first prune is effectively "on startup".
        # (It used to start at 0.0, which only cleared on a host whose
        # CLOCK_MONOTONIC had already passed PRUNE_INTERVAL -- see
        # test_the_first_prune_does_not_depend_on_host_uptime.) What the
        # interval must still guarantee is that prune does NOT re-fire on every
        # one of the several cycles that fit inside this test's short run
        # (default PRUNE_INTERVAL is 60s).
        recorder = MagicMock()
        m = FeedManager(
            "k", QuoteTable(), client_factory=fake_ws_client_factory,
            drain_interval=0.01, rebuild_delay=0.0, recorder=recorder,
        )
        # Wait for positive evidence that SEVERAL drain cycles elapsed (flush
        # is called every cycle) before checking prune only fired once --
        # asserting after just one cycle would prove nothing about the interval.
        asyncio.run(_run_until(m, lambda: recorder.flush.call_count >= 2))
        assert recorder.flush.called
        assert recorder.prune.call_count == 1

    def test_the_first_prune_does_not_depend_on_host_uptime(
        self, fake_ws_client_factory, monkeypatch
    ):
        """The startup prune must fire on any host, however recently it booted.

        `loop.time()` is CLOCK_MONOTONIC -- time since boot. Initialising
        `_last_prune` to 0.0 and comparing `now - 0.0 >= PRUNE_INTERVAL` only
        clears on a host that has been up longer than the interval, so on a
        freshly-booted machine (a CI runner is exactly that) the first prune
        was silently skipped. That made this suite flaky and, worse, made
        production behaviour a function of machine uptime.

        Setting the interval above any reachable monotonic value isolates the
        property: no elapsed-time comparison can ever satisfy it, so a prune
        here proves the first one is driven by "never pruned yet" rather than
        by where the clock happens to start.
        """
        monkeypatch.setattr(feeds_mod, "PRUNE_INTERVAL", 1e9)  # ~31 years of uptime
        recorder = MagicMock()
        m = FeedManager(
            "k", QuoteTable(), client_factory=fake_ws_client_factory,
            drain_interval=0.01, rebuild_delay=0.0, recorder=recorder,
        )
        asyncio.run(_run_until(m, lambda: recorder.flush.call_count >= 2))
        assert recorder.prune.call_count == 1

    def test_prune_runs_once_the_interval_elapses(self, fake_ws_client_factory, monkeypatch):
        monkeypatch.setattr(feeds_mod, "PRUNE_INTERVAL", 0.0)
        recorder = MagicMock()
        m = FeedManager(
            "k", QuoteTable(), client_factory=fake_ws_client_factory,
            drain_interval=0.01, rebuild_delay=0.0, recorder=recorder,
        )
        asyncio.run(_run_until(m, lambda: recorder.prune.called))
        assert recorder.prune.called

    def test_a_failing_recorder_never_breaks_the_feed_loop(self, fake_ws_client_factory):
        """Episode 8's feature must survive anything the cache does."""
        recorder = MagicMock()
        recorder.flush.side_effect = RuntimeError("kdb exploded")
        m = FeedManager(
            "k", QuoteTable(), client_factory=fake_ws_client_factory,
            drain_interval=0.01, rebuild_delay=0.0, recorder=recorder,
        )
        m.register("c1", ["AAPL"])

        async def go():
            task = asyncio.create_task(m.run())
            try:
                await _wait_until(
                    lambda: any(c.feed == "us" for c in fake_ws_client_factory.built)
                )
                us = next(c for c in fake_ws_client_factory.built if c.feed == "us")
                us.data_list.append(json.dumps({"s": "AAPL", "p": 190.5, "q": 10}))
                await _wait_until(lambda: m.quotes.rows.get("AAPL", {}).get("price") == 190.5)
            finally:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

        asyncio.run(go())
        assert m.quotes.rows["AAPL"]["price"] == 190.5


class TestLifecycle:
    def test_stop_all_stops_every_client(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL", "BTC-USD"])
        asyncio.run(m._sync_feeds())
        asyncio.run(m.stop_all())
        for c in fake_ws_client_factory.built:
            c.stop.assert_called_once()

    def test_status_shape(self, fake_ws_client_factory):
        m = make_manager(fake_ws_client_factory)
        status = m.status()
        assert set(status.keys()) == {"us", "crypto", "forex"}
        assert status["us"] == {
            "symbols": [], "running": False, "stopped_reason": None, "last_tick_age_s": None,
            "refused": None,
        }


class TestLiveness:
    """_check_liveness: zombie feeds (connected, silent) get rebuilt."""

    MARKET_OPEN = __import__("datetime").datetime(2026, 9, 2, 15, 0, tzinfo=__import__("datetime").timezone.utc)
    MARKET_CLOSED = __import__("datetime").datetime(2026, 9, 2, 2, 0, tzinfo=__import__("datetime").timezone.utc)
    # 2026-09-05 is a Saturday -- same time-of-day as MARKET_OPEN, so this
    # isolates the weekday gate from the hour-of-day gate.
    MARKET_SATURDAY = __import__("datetime").datetime(2026, 9, 5, 15, 0, tzinfo=__import__("datetime").timezone.utc)

    def make(self, factory):
        t = {"now": 1000.0}
        m = FeedManager(
            "k", QuoteTable(), client_factory=factory, rebuild_delay=0.0,
            clock=lambda: t["now"],
        )
        return m, t

    def test_silent_us_feed_rebuilds_during_market_hours(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        assert m._rebuild_pending
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].stop.assert_called_once()
        assert len(fake_ws_client_factory.built) == 2  # fresh client constructed

    def test_buffer_activity_prevents_rebuild(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m._rebuild_pending = False  # register() set it; setup noise, not the signal
        t["now"] += feeds_mod.STALE_AFTER + 1
        fake_ws_client_factory.built[0].data_list.append(json.dumps({"s": "AAPL", "p": 1.0}))
        m._drain_all()  # stamps _last_tick
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        assert not m._rebuild_pending

    def test_no_rebuild_outside_market_hours(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m._rebuild_pending = False  # register() set it; setup noise, not the signal
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_CLOSED))
        assert not m._rebuild_pending

    def test_crypto_expected_around_the_clock(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["BTC-USD"])
        asyncio.run(m._sync_feeds())
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_CLOSED))
        assert m._rebuild_pending

    def test_rebuild_rate_limited_to_one_per_stale_period(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["BTC-USD"])
        asyncio.run(m._sync_feeds())
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        assert m._rebuild_pending
        m._rebuild_pending = False
        t["now"] += feeds_mod.LIVENESS_INTERVAL + 1  # next check window, still silent
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        assert not m._rebuild_pending  # _last_tick was reset; not stale again yet

    def test_status_exposes_last_tick_age(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        assert m.status()["us"]["last_tick_age_s"] is None
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        t["now"] += 12.5
        assert m.status()["us"]["last_tick_age_s"] == 12.5

    def test_zombie_dropped_when_last_subscriber_unregisters_before_sync(
        self, fake_ws_client_factory
    ):
        """A zombie whose only subscriber leaves between detection and the
        next _sync_feeds must not get stranded in _clients forever.

        _sync_feeds only acts when `want != _active`; if _check_liveness only
        cleared _active (not _clients) and `want` is now also empty, both
        sides read empty and _sync_feeds no-ops, leaving the stopped-in-name-
        only client in _clients to be re-detected as stale on every future
        pass. _check_liveness must stop and drop it itself.
        """
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].data_list.append(json.dumps({"s": "AAPL", "p": 1.0}))
        m._drain_all()  # stamps _last_tick
        t["now"] += feeds_mod.STALE_AFTER + 1
        m.unregister("c1")  # last subscriber gone before the next sync
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].stop.assert_called_once()
        assert "us" not in m._clients

    def test_status_reports_stopped_reason(self, fake_ws_client_factory):
        m, _ = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        fake_ws_client_factory.built[0].running = False
        fake_ws_client_factory.built[0].stopped_reason = "max_connections"
        assert m.status()["us"]["stopped_reason"] == "max_connections"
        assert m.status()["crypto"]["stopped_reason"] is None

    @pytest.mark.parametrize("reason", ["auth_failed", "reconnect_limit"])
    def test_liveness_rebuilds_a_stopped_feed_after_stale_after(self, fake_ws_client_factory, reason):
        """A client stopped by its vendor (stopped_reason) is rebuilt once per STALE_AFTER like any
        silent feed: the refusal tracking bounds the retries."""
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        client = fake_ws_client_factory.built[0]
        client.running = False
        client.stopped_reason = reason
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 2
        client.stop.assert_called_once()

    def test_liveness_leaves_a_max_connections_feed_stopped(self, fake_ws_client_factory):
        """Another connection holds the key's one socket: retrying would only fight it."""
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        client = fake_ws_client_factory.built[0]
        client.running = False
        client.stopped_reason = "max_connections"
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1 and m._clients["us"] is client
        client.stop.assert_not_called()

    def test_watchlist_change_rebuilds_terminally_stopped_feed(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        client = fake_ws_client_factory.built[0]
        client.running = False
        client.stopped_reason = "max_connections"
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_OPEN))
        m.register("c2", ["MSFT"])  # watchlist change retries the feed
        asyncio.run(m._sync_feeds())
        client.stop.assert_called_once()
        assert len(fake_ws_client_factory.built) == 2
        assert fake_ws_client_factory.built[1].symbols == ["AAPL", "MSFT"]

    def test_the_whole_tape_is_expected_through_the_extended_hours(self):
        from datetime import datetime, timezone
        at = lambda day, hour, minute=0: datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)  # noqa: E731
        # Wednesday 2026-12-16 (EST): pre-market from 09:00 UTC, after-hours until 01:00 UTC.
        assert feeds_mod._expect_ticks("us", at(16, 9), whole_tape=True)
        assert feeds_mod._expect_ticks("us", at(16, 23, 59), whole_tape=True)
        assert not feeds_mod._expect_ticks("us", at(16, 8, 59), whole_tape=True)
        assert not feeds_mod._expect_ticks("us", at(19, 15), whole_tape=True)  # Saturday
        # Per-symbol feeds keep the regular-hours window.
        assert not feeds_mod._expect_ticks("us", at(16, 9))
        assert feeds_mod._expect_ticks("us", at(16, 15))

    def test_a_silent_whole_tape_client_is_rebuilt_before_the_bell(self, fake_ws_client_factory):
        t = {"now": 1000.0}
        m = FeedManager("k", QuoteTable(), client_factory=fake_ws_client_factory, rebuild_delay=0.0,
                        clock=lambda: t["now"], always_on=frozenset({"us"}))
        asyncio.run(m._sync_feeds())
        client = fake_ws_client_factory.built[0]
        client.covers_all = True
        m._rebuild_pending = False
        t["now"] += feeds_mod.STALE_AFTER + 1
        premarket = self.MARKET_OPEN.replace(hour=10)  # 06:00 New York: no per-symbol feed is expected yet
        assert not feeds_mod._expect_ticks("us", premarket)
        asyncio.run(m._check_liveness(when=premarket))
        client.stop.assert_called_once()
        assert m._rebuild_pending
        asyncio.run(m._sync_feeds())  # no symbol is wanted, and it is built again all the same
        assert len(fake_ws_client_factory.built) == 2 and m._clients["us"] is fake_ws_client_factory.built[1]

    def test_weekday_gate_excludes_saturday_within_market_hours(self, fake_ws_client_factory):
        assert not feeds_mod._expect_ticks("us", self.MARKET_SATURDAY)
        m, t = self.make(fake_ws_client_factory)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        m._rebuild_pending = False  # register() set it; setup noise, not the signal
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.MARKET_SATURDAY))
        assert not m._rebuild_pending


class TestInvalidSymbols:
    """L1 (NAS, 2026-10-16): one symbol the EODHD SDK refuses ("Symbol is invalid: AAPL.US")
    kept the whole `us` feed down, and every sync retried the same poisoned set."""

    def test_one_invalid_symbol_drops_only_itself_with_one_warning(self, fake_ws_client_factory, caplog):
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL", "AAPL.US", "BTC-USD"])
        with caplog.at_level("WARNING"):
            asyncio.run(m._sync_feeds())
            m.register("c2", ["MSFT"])  # a later rebuild of the same feed
            asyncio.run(m._sync_feeds())
            asyncio.run(m._sync_feeds())
        us = [c.symbols for c in fake_ws_client_factory.built if c.feed == "us"]
        assert us == [["AAPL"], ["AAPL", "MSFT"]]
        assert m.status()["us"]["symbols"] == ["AAPL", "MSFT"]
        warned = [r for r in caplog.records if "AAPL.US" in r.getMessage()]
        assert len(warned) == 1

    def test_a_symbol_the_sdk_refuses_is_dropped_and_the_rest_start(self, fake_ws_client_factory):
        def picky(api_key, feed, symbols):
            if "ODD$" in symbols:
                raise ValueError("Symbol is invalid: ODD$")
            return fake_ws_client_factory(api_key, feed, symbols)

        m = make_manager(picky)
        m.register("c1", ["AAPL", "ODD$"])
        asyncio.run(m._sync_feeds())
        assert [c.symbols for c in fake_ws_client_factory.built] == [["AAPL"]]
        assert m.status()["us"]["symbols"] == ["AAPL"]
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 1  # not retried every sync

    def test_any_other_factory_failure_still_keeps_the_feed_down_and_retries(self, fake_ws_client_factory):
        calls = []

        def broken(api_key, feed, symbols):
            calls.append(symbols)
            raise RuntimeError("bad key")

        m = make_manager(broken)
        m.register("c1", ["AAPL"])
        asyncio.run(m._sync_feeds())
        asyncio.run(m._sync_feeds())
        assert calls == [["AAPL"], ["AAPL"]]


class TestBadMessages:
    def test_a_message_that_cannot_be_applied_is_skipped_and_counted(self, fake_ws_client_factory, caplog):
        """L4 (NAS, 2026-10-16): one message apply_tick raised on propagated out of _drain_all
        and killed manager.run(). It is now skipped, counted, and warned about once."""
        m = make_manager(fake_ws_client_factory)
        m.register("c1", ["AAPL", "MSFT"])
        asyncio.run(m._sync_feeds())
        real = m.quotes.apply_tick

        def picky(feed, msg):
            if msg.get("s") == "MSFT":
                raise ValueError("year 56794849 is out of range")
            return real(feed, msg)

        m.quotes.apply_tick = picky
        us = next(c for c in fake_ws_client_factory.built if c.feed == "us")
        for sym in ("MSFT", "AAPL", "MSFT"):
            us.data_list.append(json.dumps({"s": sym, "p": 1.0, "q": 1, "t": 1700000000000}))
        with caplog.at_level("WARNING"):
            m._drain_all()
        assert m.bad_messages == 2
        assert m.quotes.rows["AAPL"]["price"] == 1.0
        assert len([r for r in caplog.records if "could not apply" in r.getMessage()]) == 1


def test_a_restarted_run_rebuilds_the_feeds_its_crash_stopped(fake_ws_client_factory):
    """L4: run()'s finally stops every client (stop_all), so a run() the supervisor restarts
    must rebuild them, not wait for the next subscription change."""
    m = FeedManager("k", QuoteTable(), client_factory=fake_ws_client_factory,
                    rebuild_delay=0.0, drain_interval=0.01)
    m.register("c1", ["AAPL"])

    async def scenario():
        calls = {"n": 0}
        real = m._drain_all

        def crash_once():
            calls["n"] += 1
            if calls["n"] == 1:
                raise RuntimeError("boom")
            real()

        m._drain_all = crash_once
        try:
            await m.run()
        except RuntimeError:
            pass
        assert m.status()["us"]["symbols"] == []  # stop_all ran
        task = asyncio.create_task(m.run())
        await asyncio.sleep(0.1)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    asyncio.run(scenario())
    assert [c.symbols for c in fake_ws_client_factory.built] == [["AAPL"], ["AAPL"]]


class TestRefusal:
    """EODHD refuses a subscription with a control frame. The pinned SDK keeps control frames
    out of data_list but leaves each raw frame in client.message, as this fake does."""

    KEY = "synthetic_refusal_key_only_for_tests"
    LIMIT = json.dumps({"status_code": 422, "message": "Symbols limit reached"})
    AUTHORIZED = json.dumps({"status_code": 200, "message": "Authorized"})

    def make(self, factory, symbols=("AAPL",)):
        t = {"now": 1000.0}
        m = FeedManager(self.KEY, QuoteTable(), client_factory=factory, rebuild_delay=0.0,
                        clock=lambda: t["now"])
        m.register("c1", list(symbols))
        asyncio.run(m._sync_feeds())
        return m, t

    @staticmethod
    def control(client, frame):
        client.message = frame

    @staticmethod
    def tick(client, msg):
        client.message = json.dumps(msg)
        client.data_list.append(client.message)

    def test_a_422_marks_the_feed_refused_with_one_warning_and_no_key(self, fake_ws_client_factory, caplog):
        m, _ = self.make(fake_ws_client_factory)
        self.control(fake_ws_client_factory.built[0], self.LIMIT)
        with caplog.at_level("INFO", logger="live-grid"):
            for _ in range(3):
                m._drain_all()
        assert m.status()["us"]["refused"] == "Symbols limit reached"
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 1 and "Symbols limit reached" in warnings[0].getMessage()
        assert self.KEY not in caplog.text and "wss://" not in caplog.text

    def test_the_status_shaped_auth_refusal_is_a_refusal_too(self, fake_ws_client_factory):
        m, _ = self.make(fake_ws_client_factory)
        self.control(fake_ws_client_factory.built[0], json.dumps({"status": 403, "message": "Server error"}))
        m._drain_all()
        assert m.status()["us"]["refused"] == "Server error"

    def test_authorized_then_nothing_is_not_refused(self, fake_ws_client_factory, caplog):
        m, _ = self.make(fake_ws_client_factory)
        self.control(fake_ws_client_factory.built[0], self.AUTHORIZED)
        with caplog.at_level("INFO", logger="live-grid"):
            m._drain_all()
        assert m.status()["us"]["refused"] is None
        assert not caplog.records

    def test_a_tick_after_a_refusal_clears_it_and_logs_recovered(self, fake_ws_client_factory, caplog):
        m, _ = self.make(fake_ws_client_factory)
        client = fake_ws_client_factory.built[0]
        self.control(client, self.LIMIT)
        m._drain_all()
        self.tick(client, {"s": "AAPL", "p": 1.0, "t": 1})
        caplog.clear()
        with caplog.at_level("INFO", logger="live-grid"):
            m._drain_all()
        assert m.status()["us"]["refused"] is None
        assert [r.levelname for r in caplog.records] == ["INFO"] and "recovered" in caplog.text

    def test_an_unreadable_last_frame_is_not_a_refusal_and_never_raises(self, fake_ws_client_factory):
        m, _ = self.make(fake_ws_client_factory)
        client = fake_ws_client_factory.built[0]
        for frame in (None, "not json", b"\xff", 42, "[1]", "null", MagicMock(),
                      json.dumps({"status_code": 422, "message": None})):
            client.message = frame
            m._drain_all()
        del client.message
        m._drain_all()
        assert m.status()["us"]["refused"] in (None, "status 422")

    def test_a_refused_feed_is_rebuilt_outside_market_hours(self, fake_ws_client_factory):
        m, t = self.make(fake_ws_client_factory)
        self.control(fake_ws_client_factory.built[0], self.LIMIT)
        m._drain_all()
        m._rebuild_pending = False
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=TestLiveness.MARKET_CLOSED))
        assert m._rebuild_pending
        asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 2

    def test_the_same_refusal_across_two_rebuilds_warns_once(self, fake_ws_client_factory, caplog):
        m, t = self.make(fake_ws_client_factory)
        with caplog.at_level("INFO", logger="live-grid"):
            for cycle in range(2):
                client = fake_ws_client_factory.built[cycle]
                self.control(client, self.AUTHORIZED)  # the connect ack comes first ...
                m._drain_all()
                self.control(client, self.LIMIT)  # ... then the subscribe is refused
                m._drain_all()
                t["now"] += feeds_mod.STALE_AFTER + 1
                asyncio.run(m._check_liveness(when=TestLiveness.MARKET_CLOSED))
                asyncio.run(m._sync_feeds())
        assert len(fake_ws_client_factory.built) == 3
        assert [r.levelname for r in caplog.records if "refused" in r.getMessage()] == ["WARNING"]
        assert "recovered" not in caplog.text
