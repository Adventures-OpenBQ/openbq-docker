# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Notification work may coalesce; quote arithmetic and recorded ticks may not."""
import asyncio
from types import SimpleNamespace


from app.feeds import FeedManager
from app.quotes import QuoteTable
from app.recorder import TickRecorder


class DirtyMarks(set):
    def __init__(self):
        super().__init__()
        self.additions = 0

    def add(self, symbol):
        self.additions += 1
        super().add(symbol)


class Connections(dict):
    def __init__(self, other):
        super().__init__(other)
        self.visits = 0

    def items(self):
        for entry in super().items():
            self.visits += 1
            yield entry


class TickStore:
    def __init__(self):
        self.rows = []

    def write_ticks(self, frame):
        self.rows.extend(frame.itertuples(index=False, name=None))
        return len(frame)


def manager():
    store = TickStore()
    recorder = TickRecorder(store)
    quotes = QuoteTable(on_tick=recorder.record)
    return FeedManager("test-key", quotes, recorder=recorder), store


def drain(m, ticks, feed="us"):
    m._clients[feed] = SimpleNamespace(data_list=list(ticks))
    m._drain_all()


def test_burst_marks_each_interested_client_once_without_scanning_other_connections():
    m, store = manager()
    m.register("a", ["AAPL"])
    m.register("b", ["AAPL"])
    m.register("other", ["MSFT"])
    m._conns = Connections(m._conns)
    for conn in m._conns:
        m._dirty[conn] = DirtyMarks()
    ticks = [{"s": "AAPL", "p": 100, "v": n, "t": 1700000000000 + n * 1000}
             for n in range(1, 101)]
    drain(m, ticks)
    assert [m._dirty[c].additions for c in ("a", "b", "other")] == [1, 1, 0]
    assert m._conns.visits == 0
    assert m.pop_dirty("a") == m.pop_dirty("b") == {"AAPL"}
    assert m.pop_dirty("other") == set()
    assert m.recorder.flush() == 100
    assert [row[3] for row in store.rows] == list(range(1, 101))
    assert m.quotes.rows["AAPL"]["last_size"] == 100
    assert m.quotes.rows["AAPL"]["updated_at"] == "22:15:00"


def test_subscription_replacement_empty_and_disconnect_keep_routing_and_union_correct():
    m, _ = manager()
    m.register("a", [" aapl ", "AAPL", "BTC-USD"])
    m.register("b", ["AAPL"])
    m.register("a", ["MSFT", "EURUSD"])
    assert m._union("us") == frozenset({"MSFT", "AAPL"})
    assert m._union("crypto") == frozenset()
    assert m._union("forex") == frozenset({"EURUSD"})
    drain(m, [{"s": "AAPL", "p": 1}, {"s": "MSFT", "p": 2}])
    assert m.pop_dirty("a") == {"MSFT"}
    assert m.pop_dirty("b") == {"AAPL"}
    m.register("a", [])
    m.unregister("b")
    m.unregister("b")
    drain(m, [{"s": "AAPL", "p": 3}, {"s": "MSFT", "p": 4}])
    assert m.pop_dirty("a") == m.pop_dirty("b") == set()
    assert all(not m._union(feed) for feed in ("us", "crypto", "forex"))


def test_feed_separation_pending_marks_and_late_sdk_appends():
    m, _ = manager()
    m.register("a", ["AAPL", "BTC-USD"])
    m._dirty["a"].add("PENDING")
    # Misrouted symbols still affect the quote table as before, but not routing.
    drain(m, [{"s": "BTC-USD", "p": 1}], feed="us")
    assert m.pop_dirty("a") == {"PENDING"}
    buf = [{"s": "AAPL", "p": 2, "t": 1700000000000}]
    m._clients = {"us": SimpleNamespace(data_list=buf)}
    apply = m.quotes.apply_tick

    def append_during_apply(feed, tick):
        buf.append({"s": "AAPL", "p": 3, "t": 1700000001000})
        return apply(feed, tick)

    m.quotes.apply_tick = append_during_apply
    m._drain_all()
    assert m.quotes.rows["AAPL"]["price"] == 2
    assert m.pop_dirty("a") == {"AAPL"}
    assert len(buf) == 1
    m.quotes.apply_tick = apply
    m._drain_all()
    assert m.quotes.rows["AAPL"]["price"] == 3
    assert m.pop_dirty("a") == {"AAPL"}
    assert buf == []


def test_successful_ticks_still_notify_if_a_later_tick_raises():
    m, _ = manager()
    m.register("a", ["AAPL"])
    drain(m, [{"s": "AAPL", "p": 1, "t": 1700000000000}, {"s": ["bad"], "p": 2}])
    assert m.bad_messages == 1
    assert m.pop_dirty("a") == {"AAPL"}
    assert m.recorder.buffered == 1


def test_real_feed_rebuild_after_replacement_keeps_only_wanted_symbols(fake_ws_client_factory):
    m = FeedManager("test-key", QuoteTable(), client_factory=fake_ws_client_factory)
    m.register("a", ["AAPL", "BTC-USD"])
    asyncio.run(m._sync_feeds())
    m.register("a", ["MSFT"])
    asyncio.run(m._sync_feeds())
    assert m._active.get("us") == frozenset({"MSFT"})
    assert not m._active.get("crypto") and not m._active.get("forex")
    m._clients["us"].data_list.extend(["bad json", "[]", '{"s":"MSFT","p":2}'])
    m._drain_all()
    assert m.pop_dirty("a") == {"MSFT"}
