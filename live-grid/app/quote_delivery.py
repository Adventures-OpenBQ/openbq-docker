# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Wake coalesced quote publication from dirty data, retaining a per-socket rate cap."""
import asyncio
import math


async def publish_quotes(ws, conn_id, manager, quotes, fanout, stop, *, interval=.25):
    if not math.isfinite(interval) or interval <= 0:
        raise ValueError("quote interval must be finite and positive")
    loop, next_ready = asyncio.get_running_loop(), 0.0
    while not stop.is_set():
        if not await manager.wait_dirty(conn_id):
            return
        # Keep marks coalesced while waiting; read the latest rows afterward.
        while (remaining := next_ready-loop.time()) > 0:
            await asyncio.sleep(remaining)
        if not manager.is_registered(conn_id):
            return  # unregister during cooldown must not recreate an idle waiter
        # A newer tick may still be queued behind the periodic feed timer.
        manager.drain_pending()
        sent = False
        for symbol in sorted(manager.pop_dirty(conn_id)):
            # A param change while an earlier row awaited send must not publish
            # later rows from the retired subscription. In-flight sends remain.
            if not manager.is_subscribed(conn_id, symbol):
                continue
            row = quotes.rows.get(symbol)
            if row is not None:
                await fanout.send(ws, symbol, row)
                sent = True
        if not manager.is_registered(conn_id):
            return  # unregister while a send was blocked owns teardown too
        if sent:
            next_ready = loop.time()+interval


class DisplayCredits:
    """Bound the number of batches a client can request ahead of display."""

    def __init__(self):
        self.hz = 60
        self.count = 1  # first batch starts the browser's frame loop
        self.ready = asyncio.Event()
        self.ready.set()

    def grant(self, hz):
        if type(hz) is not int or hz not in (60, 120) or self.count >= 12:
            return False
        self.hz = hz
        self.count += 1
        self.ready.set()
        return True

    def spend(self):
        self.count -= 1
        if not self.count:
            self.ready.clear()


async def publish_display(ws, conn_id, manager, quotes, fanout, credits):
    """One changed-row array per credit. Backpressure leaves marks coalescing."""
    loop = asyncio.get_running_loop()
    deadline = 0.
    while manager.is_registered(conn_id):
        await credits.ready.wait()
        if not await manager.wait_dirty(conn_id):
            break
        while (left := deadline - loop.time()) > 0:
            await asyncio.sleep(left)
        manager.drain_pending()
        rows = [quotes.rows[s] for s in sorted(manager.pop_dirty(conn_id))
                if manager.is_subscribed(conn_id, s) and s in quotes.rows]
        if not rows:
            continue
        credits.spend()
        if not credits.count:
            manager.disable_display(conn_id)
        # Preserve phase across timer rounding. Do not catch up after a stall.
        period = 1 / credits.hz
        now = loop.time()
        deadline = deadline + period if deadline and now < deadline + period else now + period
        await fanout.send_batch(ws, rows)
