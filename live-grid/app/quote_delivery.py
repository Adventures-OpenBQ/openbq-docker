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
