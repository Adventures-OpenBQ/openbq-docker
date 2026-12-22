# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
import asyncio
import json
from types import SimpleNamespace

import pytest
from app.feeds import FeedManager
from app.quotes import QuoteTable
from app.quote_fanout import QuoteFanout


def manager():
    return FeedManager("synthetic", QuoteTable())


def drain(m, *ticks):
    m._clients["us"] = SimpleNamespace(data_list=list(ticks))
    m._drain_all()


async def until(predicate):
    async with asyncio.timeout(2):
        while not predicate():
            await asyncio.sleep(.001)


class Sink:
    def __init__(self, release=None):
        self.rows, self.completed, self.entered = [], [], asyncio.Event()
        self.release = release

    async def send_text(self, text):
        self.entered.set()
        if self.release is not None:
            await self.release.wait()
        self.rows.append(json.loads(text))
        self.completed.append(asyncio.get_running_loop().time())

    async def send_json(self, row):
        await self.send_text(json.dumps(row))


@pytest.mark.asyncio
async def test_dirty_before_wait_and_new_marks_wake_only_affected_connections():
    m = manager()
    m.register("a", ["AAPL"])
    m.register("b", ["MSFT"])
    # A pinned/candle consumer should not allocate a publisher event.
    m.register("pin", ["AAPL"])
    drain(m, {"s": "AAPL", "p": 100})
    assert await asyncio.wait_for(m.wait_dirty("a"), .2)
    assert m.pop_dirty("a") == {"AAPL"}
    a, b = asyncio.create_task(m.wait_dirty("a")), asyncio.create_task(m.wait_dirty("b"))
    await asyncio.sleep(0)
    assert not a.done() and not b.done()
    drain(m, {"s": "AAPL", "p": 101})
    assert await asyncio.wait_for(a, .2)
    assert not b.done()
    assert m.delivery_stats()["waiters"] == 2
    m.unregister("b")
    assert await asyncio.wait_for(b, .2) is False
    m.unregister("a")
    m.unregister("pin")
    assert m.delivery_stats()["waiters"] == 0


def test_replacing_subscription_drops_retired_pending_symbols():
    m = manager()
    m.register("a", ["AAPL", "MSFT"])
    drain(m, {"s": "AAPL", "p": 100}, {"s": "MSFT", "p": 200})
    m.register("a", ["MSFT"])
    assert m.pop_dirty("a") == {"MSFT"}


@pytest.mark.asyncio
async def test_idle_publisher_does_no_empty_flush_and_sends_first_dirty_without_periodic_wait():
    from app.quote_delivery import publish_quotes
    m, fanout, sink = manager(), QuoteFanout(), Sink()
    m.register("a", ["AAPL"])
    fanout.connect()
    calls, original = [], m.pop_dirty

    def pop(conn):
        calls.append(conn)
        return original(conn)
    m.pop_dirty = pop
    stop = asyncio.Event()
    task = asyncio.create_task(publish_quotes(sink, "a", m, m.quotes, fanout, stop, interval=.25))
    try:
        await asyncio.sleep(.03)
        assert calls == []
        drain(m, {"s": "AAPL", "p": 100})
        await asyncio.wait_for(sink.entered.wait(), .1)
        assert sink.rows[0]["price"] == 100 and calls == ["a"]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister("a")
        fanout.disconnect()
    assert m.delivery_stats()["waiters"] == 0


@pytest.mark.asyncio
async def test_hot_marks_coalesce_with_cooldown_and_slow_sender_does_not_block_fast():
    from app.quote_delivery import publish_quotes
    m, fanout = manager(), QuoteFanout()
    release = asyncio.Event()
    slow, fast = Sink(release), Sink()
    for conn in ("slow", "fast"):
        m.register(conn, ["AAPL"])
        fanout.connect()
    stop = asyncio.Event()
    tasks = [asyncio.create_task(publish_quotes(sink, conn, m, m.quotes, fanout, stop, interval=.05))
             for sink, conn in ((slow, "slow"), (fast, "fast"))]
    try:
        drain(m, {"s": "AAPL", "p": 100})
        await until(lambda: len(fast.rows) == 1 and slow.entered.is_set())
        drain(m, {"s": "AAPL", "p": 101}, {"s": "AAPL", "p": 102})
        await asyncio.sleep(.02)
        assert len(fast.rows) == 1 and slow.rows == []
        await until(lambda: len(fast.rows) == 2)
        assert [r["price"] for r in fast.rows] == [100, 102]
        assert fast.completed[1]-fast.completed[0] >= .05
        release.set()
        await until(lambda: len(slow.rows) == 2)
        assert [r["price"] for r in slow.rows] == [100, 102]
        assert slow.completed[1]-slow.completed[0] >= .05
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for conn in ("slow", "fast"):
            m.unregister(conn)
            fanout.disconnect()
    assert m.delivery_stats()["waiters"] == 0


@pytest.mark.asyncio
async def test_subscription_change_during_send_suppresses_unsent_retired_rows():
    from app.quote_delivery import publish_quotes
    m, fanout, release = manager(), QuoteFanout(), asyncio.Event()
    sink = Sink(release)
    m.register("a", ["AAPL", "MSFT"])
    fanout.connect()
    task = asyncio.create_task(publish_quotes(sink, "a", m, m.quotes, fanout, asyncio.Event(), interval=.01))
    try:
        drain(m, {"s": "AAPL", "p": 100}, {"s": "MSFT", "p": 200})
        await asyncio.wait_for(sink.entered.wait(), 1)
        m.register("a", ["AAPL"])
        release.set()
        await until(lambda: len(sink.rows) == 1)
        await asyncio.sleep(.03)
        assert [r["symbol"] for r in sink.rows] == ["AAPL"]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister("a")
        fanout.disconnect()


@pytest.mark.asyncio
async def test_unregister_during_cooldown_exits_without_recreating_a_waiter():
    from app.quote_delivery import publish_quotes
    m, fanout, sink = manager(), QuoteFanout(), Sink()
    m.register("a", ["AAPL"])
    fanout.connect()
    task = asyncio.create_task(publish_quotes(sink, "a", m, m.quotes, fanout, asyncio.Event(), interval=.03))
    try:
        drain(m, {"s": "AAPL", "p": 100})
        await until(lambda: len(sink.rows) == 1)
        drain(m, {"s": "AAPL", "p": 101})
        await asyncio.sleep(.005)
        m.unregister("a")
        await asyncio.wait_for(asyncio.shield(task), .2)
        assert m.delivery_stats()["waiters"] == 0
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister("a")
        fanout.disconnect()


@pytest.mark.asyncio
async def test_successful_partial_drain_still_wakes_publisher_after_bad_message():
    m = manager()
    m.register("a", ["AAPL"])
    pending = asyncio.create_task(m.wait_dirty("a"))
    await asyncio.sleep(0)
    try:
        drain(m, {"s": "AAPL", "p": 100, "t": 1700000000000}, {"s": ["bad"], "p": 101})
        assert m.bad_messages == 1
        assert await asyncio.wait_for(pending, .2)
        assert m.pop_dirty("a") == {"AAPL"}
    finally:
        pending.cancel()
        await asyncio.gather(pending, return_exceptions=True)
        m.unregister("a")


def test_quote_disconnect_before_params_releases_waiter(monkeypatch):
    from tests.test_main import make_client
    with make_client(monkeypatch) as client:
        with client.websocket_connect("/live_grid_ws"):
            pass
        assert client.app.state.manager.delivery_stats()["waiters"] == 0
        assert client.app.state.quote_fanout.stats()["active_sockets"] == 0


@pytest.mark.asyncio
async def test_unregister_during_blocked_send_exits_without_recreating_a_waiter():
    from app.quote_delivery import publish_quotes
    m, fanout, release = manager(), QuoteFanout(), asyncio.Event()
    sink = Sink(release)
    m.register("a", ["AAPL"])
    fanout.connect()
    task = asyncio.create_task(publish_quotes(sink, "a", m, m.quotes, fanout, asyncio.Event(), interval=.01))
    try:
        drain(m, {"s": "AAPL", "p": 100})
        await asyncio.wait_for(sink.entered.wait(), 1)
        m.unregister("a")
        release.set()
        await asyncio.wait_for(asyncio.shield(task), .2)
        assert m.delivery_stats()["waiters"] == 0
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister("a")
        fanout.disconnect()


def test_invalid_json_releases_idle_publisher_and_subscription_state(monkeypatch):
    import time
    from tests.test_main import make_client
    with make_client(monkeypatch) as client:
        with client.websocket_connect("/live_grid_ws") as ws:
            ws.send_text("{")
            deadline = time.monotonic()+.3
            while client.app.state.quote_fanout.stats()["active_sockets"] and time.monotonic() < deadline:
                time.sleep(.005)
            assert client.app.state.quote_fanout.stats()["active_sockets"] == 0
            assert client.app.state.manager.delivery_stats()["waiters"] == 0


def test_live_seed_changes_notify_but_pure_delayed_or_identical_seeds_do_not():
    notices, recorded = [], []
    quotes = QuoteTable(on_tick=lambda *tick: recorded.append(tick), on_seed=notices.append)

    class Rest:
        payload = {"close": 95, "previousClose": 100, "volume": 500, "open": 90, "high": 105, "low": 80}

        def get_live_stock_prices(self, ticker):
            return self.payload
    rest = Rest()
    quotes.seed(["AAPL"], rest)
    assert notices == []
    quotes.apply_tick("us", {"s": "AAPL", "p": 110, "v": 2, "t": 1700000000000})
    rest.payload = {**rest.payload, "previousClose": 90, "volume": 600}
    quotes.seed(["AAPL"], rest)
    quotes.seed(["AAPL"], rest)
    assert notices == ["AAPL"]
    assert quotes.rows["AAPL"]["price"] == 110 and quotes.rows["AAPL"]["change"] == 20
    assert len(recorded) == 1  # metadata correction is not a trade


def test_delayed_seed_then_http_refresh_publish_live_metadata_without_another_tick(monkeypatch):
    import threading
    import time
    from tests.test_main import make_client, _receive_json

    class Rest:
        def __init__(self):
            self.entered, self.release = threading.Event(), threading.Event()
            self.payload = {"close": 95, "previousClose": 100, "volume": 500, "open": 90, "high": 105, "low": 80}

        def get_live_stock_prices(self, ticker):
            self.entered.set()
            assert self.release.wait(3)
            return dict(self.payload)
    rest, recorded = Rest(), []
    try:
        with make_client(monkeypatch, seed_client=rest) as client:
            m = client.app.state.manager
            m._rebuild_delay = 0
            m.quotes._on_tick = lambda *tick: recorded.append(tick)
            with client.websocket_connect("/live_grid_ws") as ws:
                ws.send_json({"params": {"symbol": "AAPL"}})
                assert rest.entered.wait(1)
                deadline = time.monotonic()+1
                while "us" not in m._clients and time.monotonic() < deadline:
                    time.sleep(.005)
                m._clients["us"].data_list.append({"s": "AAPL", "p": 110, "v": 2, "t": 1700000000000})
                first = _receive_json(ws, timeout=1)
                assert first["price"] == 110 and first["change"] is None
                rest.release.set()
                corrected = _receive_json(ws, timeout=1)
                assert corrected["price"] == 110 and corrected["change"] == 10
                assert corrected["day_high"] == 110 and corrected["day_low"] == 80
                assert corrected["day_open"] == 90 and corrected["volume"] == 500
                rest.payload = {**rest.payload, "previousClose": 90, "volume": 600}
                response = client.get("/live_grid", params={"symbol": "AAPL"})
                assert response.status_code == 200
                refreshed = _receive_json(ws, timeout=1)
                assert refreshed["price"] == 110 and refreshed["change"] == 20
                assert refreshed["volume"] == 600 and len(recorded) == 1
    finally:
        rest.release.set()


def test_unexpected_publisher_error_is_logged_and_releases_state(monkeypatch, caplog):
    import time
    from tests.test_main import make_client
    with make_client(monkeypatch) as client:
        async def failed(*args):
            raise ValueError("synthetic encoding failure")
        client.app.state.quote_fanout.send = failed
        with client.websocket_connect("/live_grid_ws") as ws:
            ws.send_json({"params": {"symbol": "AAPL"}})
            m = client.app.state.manager
            deadline = time.monotonic()+1
            while "us" not in m._clients and time.monotonic() < deadline:
                time.sleep(.005)
            m._clients["us"].data_list.append({"s": "AAPL", "p": 110})
            while client.app.state.quote_fanout.stats()["active_sockets"] and time.monotonic() < deadline:
                time.sleep(.005)
            assert client.app.state.quote_fanout.stats()["active_sockets"] == 0
            assert m.delivery_stats()["waiters"] == 0
            assert "quote publisher failed" in caplog.text and "synthetic encoding failure" in caplog.text


@pytest.mark.asyncio
async def test_ready_publisher_applies_newer_buffered_ticks_before_reading_quote():
    from app.quote_delivery import publish_quotes
    m, fanout, sink = manager(), QuoteFanout(), Sink()
    recorded = []
    m.quotes._on_tick = lambda *tick: recorded.append(tick)
    m.register('a', ['AAPL'])
    fanout.connect()
    task = asyncio.create_task(publish_quotes(sink, 'a', m, m.quotes, fanout, asyncio.Event(), interval=.03))
    try:
        drain(m, {'s': 'AAPL', 'p': 100, 'v': 1, 't': 1700000000000})
        await until(lambda: len(sink.rows) == 1)
        drain(m, {'s': 'AAPL', 'p': 101, 'v': 1, 't': 1700000001000})
        m._clients['us'].data_list.extend([
            {'s': 'AAPL', 'p': 102, 'v': 1, 't': 1700000002000},
            {'s': 'AAPL', 'p': 103, 'v': 1, 't': 1700000003000},
        ])
        await until(lambda: len(sink.rows) == 2)
        assert [r['price'] for r in sink.rows] == [100, 103]
        assert sink.completed[1]-sink.completed[0] >= .03
        assert [r[1] for r in recorded] == [100, 101, 102, 103]
        assert m._clients['us'].data_list == []
        m._drain_all()
        assert [r[1] for r in recorded] == [100, 101, 102, 103]
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister('a')
        fanout.disconnect()


@pytest.mark.asyncio
async def test_buffered_quote_can_publish_while_prior_recorder_flush_is_blocked():
    import threading
    from app.recorder import TickRecorder
    from app.quote_delivery import publish_quotes
    entered, release = threading.Event(), threading.Event()

    class Store:
        def __init__(self):
            self.rows = []

        def write_ticks(self, frame):
            if not self.rows:
                entered.set()
                assert release.wait(2)
            self.rows.extend(frame['price'].tolist())
            return len(frame)

    store = Store()
    recorder = TickRecorder(store)
    m, fanout, sink = manager(), QuoteFanout(), Sink()
    m.recorder, m.quotes._on_tick = recorder, recorder.record
    m.register('a', ['AAPL'])
    fanout.connect()
    task = asyncio.create_task(publish_quotes(sink, 'a', m, m.quotes, fanout, asyncio.Event(), interval=.03))
    flush = None
    try:
        drain(m, {'s': 'AAPL', 'p': 100, 'v': 1, 't': 1700000000000})
        await until(lambda: len(sink.rows) == 1)
        flush = asyncio.create_task(asyncio.to_thread(recorder.flush))
        await until(entered.is_set)
        drain(m, {'s': 'AAPL', 'p': 101, 'v': 1, 't': 1700000001000})
        m._clients['us'].data_list.append({'s': 'AAPL', 'p': 102, 'v': 1, 't': 1700000002000})
        await until(lambda: len(sink.rows) == 2)
        assert sink.rows[-1]['price'] == 102
        assert not flush.done() and recorder.buffered == 2
        release.set()
        await flush
        await asyncio.to_thread(recorder.flush)
        assert store.rows == [100, 101, 102] and recorder.written == 3 and recorder.dropped == 0
    finally:
        release.set()
        if flush is not None:
            await asyncio.gather(flush, return_exceptions=True)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        m.unregister('a')
        fanout.disconnect()


def test_paced_grid_uses_credits_without_reseeding_or_losing_ticks(monkeypatch):
    import time
    from tests.test_main import FakeRest, make_client, _receive_json
    rest = FakeRest()
    with make_client(monkeypatch, seed_client=rest) as client:
        assert client.get("/widgets.json").json()["live_grid"]["extra_metadata"]["display_pacing_v1"]
        m = client.app.state.manager
        recorded = []
        m.quotes._on_tick = lambda *tick: recorded.append(tick)
        with client.websocket_connect("/live_grid_ws") as ws:
            ws.send_json({"params": {"symbol": "AAPL,TSLA", "paced": True}})
            deadline = time.monotonic() + 2
            while ("us" not in m._clients or len(rest.calls) != 2) and time.monotonic() < deadline:
                time.sleep(.005)
            buf = m._clients["us"].data_list
            buf.extend([{"s": "AAPL", "p": 101}, {"s": "TSLA", "p": 102}])
            assert [r["price"] for r in _receive_json(ws)] == [101, 102]
            buf.append({"s": "AAPL", "p": 103})
            time.sleep(.04)
            buf.append({"s": "AAPL", "p": 104})
            ws.send_json({"quoteHz": 120})
            assert [r["price"] for r in _receive_json(ws)] == [104]
            ws.send_json({"quoteHz": 60})
            buf.append({"s": "TSLA", "p": 105})
            assert [r["price"] for r in _receive_json(ws)] == [105]
            assert len(rest.calls) == 2
            assert [r[1] for r in recorded] == [101, 102, 103, 104, 105]
        assert not m._display_clients and m._display_timer is None


def test_display_credit_limit_and_invalid_rates():
    from app.quote_delivery import DisplayCredits
    c = DisplayCredits()
    for hz in (True, 60.0, 61, -1, 240, "120", None):
        assert not c.grant(hz)
    assert c.count == 1
    for _ in range(11):
        assert c.grant(60)
    assert not c.grant(120)
    for _ in range(12):
        c.spend()
    assert not c.ready.is_set()
    assert c.grant(120) and c.ready.is_set()
