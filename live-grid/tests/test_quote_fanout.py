# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
import asyncio
import json

import pytest
from starlette.websockets import WebSocket

from app.quote_fanout import QuoteFanout


async def socket():
    messages = []

    async def receive():
        return {"type": "websocket.connect"}

    async def send(message):
        messages.append(message)

    ws = WebSocket({"type": "websocket"}, receive, send)
    await ws.accept()
    return ws, messages


@pytest.mark.asyncio
async def test_reuses_identical_text_with_starlette_byte_parity_and_full_row_invalidation():
    fanout = QuoteFanout()
    fanout.connect()
    fanout.connect()
    original, expected = await socket()
    target, actual = await socket()
    row = {"symbol": "AAPL", "name": "München 📈", "price": 100.0, "volume": 1,
           "bid": None, "updated_at": "10:00:00"}
    variants = [dict(row), dict(row), {**row, "volume": 2}, {**row, "bid": 99.0},
                {**row, "updated_at": "10:00:01"}, {**row, "price": -0.0},
                {**row, "price": 0.0}, {**row, "price": 1}, {**row, "price": 1.0},
                {**row, "price": True}, dict(reversed(list(row.items())))]
    for current in variants:
        await original.send_json(current)
        await fanout.send(target, "AAPL", current)
        assert actual[-1] == expected[-1]
    assert fanout.stats()["encode_attempts"] == len(variants) - 1
    assert fanout.stats()["cache_hits"] == 1


@pytest.mark.asyncio
async def test_single_socket_uses_original_json_send_and_releases_retained_data():
    fanout = QuoteFanout()
    fanout.connect()
    ws, _ = await socket()
    for _ in range(2):
        await fanout.send(ws, "AAPL", {"symbol": "AAPL", "price": 1.0})
    assert fanout.stats()["encode_attempts"] == 2 and fanout.stats()["retained_rows"] == 0
    fanout.connect()
    await fanout.send(ws, "AAPL", {"symbol": "AAPL", "price": 1.0})
    assert fanout.stats()["retained_rows"] == 1
    fanout.disconnect()
    assert fanout.stats()["retained_rows"] == 0 and fanout.stats()["retained_bytes"] == 0
    fanout.disconnect()
    assert fanout.stats()["active_sockets"] == 0


@pytest.mark.asyncio
async def test_mutable_rows_and_nested_values_never_reuse_stale_text():
    fanout = QuoteFanout()
    fanout.connect()
    fanout.connect()
    ws, messages = await socket()
    row = {"symbol": "AAPL", "price": 1.0}
    await fanout.send(ws, "AAPL", row)
    before = messages[-1]["text"]
    row["price"] = 2.0
    await fanout.send(ws, "AAPL", row)
    assert json.loads(before)["price"] == 1 and json.loads(messages[-1]["text"])["price"] == 2
    row["extra"] = [1]
    await fanout.send(ws, "AAPL", row)
    row["extra"].append(2)
    await fanout.send(ws, "AAPL", row)
    assert json.loads(messages[-1]["text"])["extra"] == [1, 2]


@pytest.mark.asyncio
async def test_entry_byte_limits_and_failed_encoding_do_not_poison_retained_rows():
    fanout = QuoteFanout(max_entries=1, max_bytes=128)
    fanout.connect()
    fanout.connect()
    ws, _ = await socket()
    await fanout.send(ws, "AAPL", {"price": 1})
    with pytest.raises(TypeError):
        await fanout.send(ws, "AAPL", {"price": object()})
    await fanout.send(ws, "AAPL", {"price": 1})
    assert fanout.stats()["cache_hits"] == 1
    await fanout.send(ws, "MSFT", {"price": 2})
    assert fanout.stats()["retained_rows"] == 1 and fanout.stats()["evictions"] == 1
    await fanout.send(ws, "BIG", {"text": "x" * 1000})
    assert fanout.stats()["retained_bytes"] <= 128


@pytest.mark.asyncio
async def test_slow_or_failed_socket_does_not_block_other_sends():
    fanout = QuoteFanout()
    fanout.connect()
    fanout.connect()
    started, release = asyncio.Event(), asyncio.Event()

    class Slow:
        async def send_text(self, _text):
            started.set()
            await release.wait()
            raise RuntimeError("closed")

    slow = asyncio.create_task(fanout.send(Slow(), "AAPL", {"price": 1}))
    await started.wait()
    fast, messages = await socket()
    await asyncio.wait_for(fanout.send(fast, "AAPL", {"price": 1}), 1)
    assert json.loads(messages[-1]["text"]) == {"price": 1}
    release.set()
    with pytest.raises(RuntimeError, match="closed"):
        await slow
    assert fanout.stats()["cache_hits"] == 1


@pytest.mark.asyncio
async def test_nonstring_keys_and_nonfinite_numbers_preserve_starlette_encoding():
    fanout = QuoteFanout()
    fanout.connect()
    fanout.connect()
    original, expected = await socket()
    target, actual = await socket()
    for row in ({1: 2}, {1.0: 2}, {True: 2}, {"price": float("nan")},
                {"price": float("inf")}, {"price": float("-inf")}):
        await original.send_json(row)
        await fanout.send(target, "test", row)
        assert actual[-1] == expected[-1]
