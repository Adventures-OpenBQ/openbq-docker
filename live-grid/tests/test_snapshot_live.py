# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.quotes import QuoteTable
from tests.test_snapshot_sharing import BlockingRest


@pytest.mark.parametrize("tick_during_fetch", [False, True])
def test_delayed_seed_preserves_live_tick_and_updates_baseline(tick_during_fetch):
    seen = []
    table, rest = QuoteTable(on_tick=lambda *args: seen.append(args)), BlockingRest()

    def tick():
        table.apply_tick("us", {"s": "AAPL", "p": 120, "v": 7, "t": 1700000000000})

    if not tick_during_fetch:
        tick()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(table.seed, ["AAPL"], rest)
        try:
            assert rest.entered.wait(5)
            if tick_during_fetch:
                tick()
        finally:
            rest.release.set()
        row = pending.result(5)[0]
    assert row["price"] == 120
    assert row["last_size"] == 7 and row["updated_at"] == "22:13:20"
    assert row["change"] == 40 and row["change_percent"] == 0.5
    assert row["day_high"] == row["day_low"] == 120
    assert row["volume"] == 5
    assert len(seen) == 1


def test_seed_never_shrinks_live_range_or_overwrites_forex_sides():
    class Rest:
        def get_live_stock_prices(self, ticker):
            return {"close": 1.0, "previousClose": 1.0, "high": 1.2, "low": 0.9}

    table = QuoteTable()
    table.apply_tick("forex", {"s": "EURUSD", "b": 1.3, "a": 1.5, "t": 1700000000000})
    row = table.seed(["EURUSD"], Rest())[0]
    assert row["price"] == 1.4 and row["bid"] == 1.3 and row["ask"] == 1.5
    assert row["day_high"] == 1.4 and row["day_low"] == 0.9


def test_snapshot_route_returns_delayed_data_without_modifying_live_table(monkeypatch):
    from tests.test_main import make_client
    client = make_client(monkeypatch)
    table = client.app.state.quotes
    table.apply_tick("us", {"s": "AAPL", "p": 150, "v": 7, "t": 1700000000000})
    before = dict(table.rows["AAPL"])
    body = client.get("/snapshot?symbol=AAPL").json()
    assert body == {"symbol": "AAPL", "price": 100.0, "prev_close": 90.0, "delayed": True}
    assert table.rows["AAPL"] == before


def test_empty_snapshot_does_not_mislabel_an_existing_live_price(monkeypatch):
    from tests.test_main import make_client

    class Empty:
        def get_live_stock_prices(self, ticker):
            return None

    client = make_client(monkeypatch, seed_client=Empty())
    client.app.state.quotes.apply_tick("us", {"s": "AAPL", "p": 150})
    assert client.get("/snapshot?symbol=AAPL").status_code == 404


@pytest.mark.parametrize("live", [False, True])
def test_old_completed_seed_cannot_overwrite_a_newer_merge(monkeypatch, live):
    from threading import Event

    class Rest:
        def __init__(self, price, prev, volume):
            self.values = {"close": price, "previousClose": prev, "volume": volume}

        def get_live_stock_prices(self, ticker):
            return self.values

    table = QuoteTable()
    if live:
        table.apply_tick("us", {"s": "AAPL", "p": 120})
    old, new = Rest(100, 80, 1), Rest(110, 90, 2)
    completed, release = Event(), Event()
    original = table._shared_seed

    def delayed_merge(sym, client):
        result = original(sym, client)
        if client is old:
            completed.set()
            assert release.wait(5)
        return result

    monkeypatch.setattr(table, "_shared_seed", delayed_merge)
    with ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(table.seed, ["AAPL"], old)
        try:
            assert completed.wait(5)
            table.seed(["AAPL"], new)
        finally:
            release.set()
        row = first.result(5)[0]
    assert table._prev_close["AAPL"] == 90
    assert row["volume"] == 2
    assert row["price"] == (120 if live else 110)
    assert row["change"] == (30 if live else 20)
