# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Concurrent cache misses share work, without retaining stale snapshot results."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

import pytest

from app.quotes import QuoteTable


class BlockingRest:
    def __init__(self, fail=False):
        self.entered, self.release = Event(), Event()
        self.calls = []
        self.lock = Lock()
        self.fail = fail

    def get_live_stock_prices(self, ticker):
        with self.lock:
            self.calls.append(ticker)
        self.entered.set()
        assert self.release.wait(5), "test did not release vendor request"
        if self.fail:
            raise RuntimeError("provider unavailable")
        return {"close": "100", "previousClose": "80", "volume": "5"}


def test_simultaneous_cache_misses_make_one_vendor_request(monkeypatch):
    table, rest = QuoteTable(), BlockingRest()
    # A follower observed waiting on a Future is positive synchronization that
    # it joined the owner; it avoids depending on sleeps or thread scheduling.
    from concurrent.futures import Future
    original_result = Future.result
    joined = Event()

    def waiting(future, *args, **kwargs):
        if not future.done():
            joined.set()
        return original_result(future, *args, **kwargs)

    monkeypatch.setattr(Future, "result", waiting)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(table.seed, ["AAPL"], rest)
        assert rest.entered.wait(5)
        second = pool.submit(table.seed, ["AAPL"], rest)
        try:
            assert joined.wait(5), "second request did not join the in-flight snapshot"
        finally:
            rest.release.set()
        rows = original_result(first, 5), original_result(second, 5)
    assert rest.calls == ["AAPL.US"]
    assert rows[0] == rows[1]
    assert rows[0][0]["price"] == 100 and rows[0][0]["change"] == 20
    # Completion does not silently install a second cache or retain the job.
    table.seed(["AAPL"], rest)
    assert rest.calls == ["AAPL.US", "AAPL.US"]


def test_failed_seed_releases_waiters_and_allows_retry(monkeypatch):
    table, rest = QuoteTable(), BlockingRest(fail=True)
    from concurrent.futures import Future
    original_result = Future.result
    joined = Event()

    def waiting(future, *args, **kwargs):
        if not future.done():
            joined.set()
        return original_result(future, *args, **kwargs)

    monkeypatch.setattr(Future, "result", waiting)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(table.seed, ["AAPL"], rest)
        assert rest.entered.wait(5)
        second = pool.submit(table.seed, ["AAPL"], rest)
        try:
            assert joined.wait(5)
        finally:
            rest.release.set()
        assert original_result(first, 5)[0]["price"] is None
        assert original_result(second, 5)[0]["price"] is None
    rest.fail = False
    assert table.seed(["AAPL"], rest)[0]["price"] == 100
    assert len(rest.calls) == 2


def test_other_symbols_and_client_identities_can_fetch_independently():
    table, blocked = QuoteTable(), BlockingRest()

    class Independent:
        def get_live_stock_prices(self, ticker):
            return {"close": 200, "previousClose": 100}

    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(table.seed, ["AAPL"], blocked)
        assert blocked.entered.wait(5)
        try:
            other_symbol = pool.submit(table.seed, ["MSFT"], Independent())
            other_client = pool.submit(table.seed, ["AAPL"], Independent())
            assert other_symbol.result(2)[0]["price"] == 200
            assert other_client.result(2)[0]["price"] == 200
        finally:
            blocked.release.set()
        # The older fetch cannot undo the newer client result after it merges.
        assert first.result(5)[0]["price"] == 200


def test_cache_and_request_order_preserve_existing_behavior():
    class Cache:
        def __init__(self):
            self.reads, self.writes = [], []

        def read_snapshot(self, symbol, max_age):
            self.reads.append((symbol, max_age))
            return {"close": 42} if symbol == "CACHED" else None

        def write_snapshot(self, symbol, payload):
            self.writes.append(symbol)

    rest, cache = BlockingRest(), Cache()
    rest.release.set()
    table = QuoteTable(snapshots=cache)
    rows = table.seed(["AAPL", "CACHED", "AAPL"], rest)
    assert [r["symbol"] for r in rows] == ["AAPL", "CACHED", "AAPL"]
    assert [r["price"] for r in rows] == [100, 42, 100]
    assert cache.reads == [("AAPL", 60), ("CACHED", 60), ("AAPL", 60)]
    assert cache.writes == ["AAPL", "AAPL"]
    assert rest.calls == ["AAPL.US", "AAPL.US"]


def test_unexpected_seed_error_allows_retry(monkeypatch):
    # Inject a row-application error, outside the vendor/cache fallback handlers.
    # An unexpected failure must remove the job rather than poison retries.
    import app.quotes as module
    table, rest = QuoteTable(), BlockingRest()
    real = module._f

    def fail(value):
        if value == "100":
            raise ValueError("conversion failed")
        return real(value)

    monkeypatch.setattr(module, "_f", fail)
    rest.release.set()
    with pytest.raises(ValueError, match="conversion failed"):
        table.seed(["AAPL"], rest)
    monkeypatch.setattr(module, "_f", real)
    assert table.seed(["AAPL"], rest)[0]["price"] == 100


@pytest.mark.asyncio
async def test_cancelling_async_caller_does_not_cancel_shared_worker(monkeypatch):
    import asyncio
    from concurrent.futures import Future
    table, rest = QuoteTable(), BlockingRest()
    original_result = Future.result
    joined = Event()

    def waiting(future, *args, **kwargs):
        if not future.done():
            joined.set()
        return original_result(future, *args, **kwargs)

    monkeypatch.setattr(Future, "result", waiting)
    owner = asyncio.create_task(asyncio.to_thread(table.seed, ["AAPL"], rest))
    try:
        assert await asyncio.to_thread(rest.entered.wait, 5)
        owner.cancel()
        with pytest.raises(asyncio.CancelledError):
            await owner
        follower = asyncio.create_task(asyncio.to_thread(table.seed, ["AAPL"], rest))
        try:
            assert await asyncio.to_thread(joined.wait, 5)
        finally:
            rest.release.set()
        assert (await asyncio.wait_for(follower, 5))[0]["price"] == 100
        assert rest.calls == ["AAPL.US"]
    finally:
        rest.release.set()


def test_simultaneous_cache_hit_reads_once_and_skips_vendor(monkeypatch):
    from concurrent.futures import Future
    original_result = Future.result
    entered, release, joined = Event(), Event(), Event()

    class Cache:
        reads = 0

        def read_snapshot(self, symbol, max_age):
            self.reads += 1
            entered.set()
            assert release.wait(5)
            return {"close": 42}

        def write_snapshot(self, symbol, payload):
            raise AssertionError("cache hit must not write")

    def waiting(future, *args, **kwargs):
        if not future.done():
            joined.set()
        return original_result(future, *args, **kwargs)

    monkeypatch.setattr(Future, "result", waiting)
    cache, rest = Cache(), BlockingRest()
    table = QuoteTable(snapshots=cache)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(table.seed, ["AAPL"], rest)
        assert entered.wait(5)
        second = pool.submit(table.seed, ["AAPL"], rest)
        try:
            assert joined.wait(5)
        finally:
            release.set()
        assert original_result(first, 5)[0]["price"] == 42
        assert original_result(second, 5)[0]["price"] == 42
    assert cache.reads == 1 and rest.calls == []
