# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Measure real Starlette encoding and optional loopback live-grid quote fanout."""
import argparse
import asyncio
import json
import math
import os
import socket
import sys
import tempfile
import time
from contextlib import AsyncExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "live-grid"))

from starlette.websockets import WebSocket  # noqa: E402
from app.quote_fanout import QuoteFanout  # noqa: E402
from app.quotes import QuoteTable  # noqa: E402


class LegacyFanout(QuoteFanout):
    """The previous production operation; no snapshot/fingerprint overhead in baseline."""
    async def send(self, ws, symbol, row):
        self._counts["encode_attempts"] += 1
        await ws.send_json(row)
        self._counts["sent_rows"] += 1


class Sink:
    def __init__(self):
        self.last, self.rows, self.bytes = None, 0, 0

    async def send(self, message):
        if message["type"] == "websocket.send":
            self.last = message["text"]
            self.rows += 1
            self.bytes += len(self.last.encode("utf-8"))


async def make_socket():
    sink = Sink()

    async def receive():
        return {"type": "websocket.connect"}

    ws = WebSocket({"type": "websocket"}, receive, sink.send)
    await ws.accept()
    return ws, sink


def tick(index):
    return {"s": "AAPL", "p": 100 + index / 1000, "v": 1,
            "t": 1704205800000 + index * 250}


async def micro(mode, subscribers, updates):
    sender = LegacyFanout() if mode == "legacy" else QuoteFanout()
    sockets = [await make_socket() for _ in range(subscribers)]
    for _ in sockets:
        sender.connect()
    quotes = QuoteTable()
    cpu = wall = 0.0
    for index in range(updates):
        quotes.apply_tick("us", tick(index))
        row = quotes.rows["AAPL"]
        start_cpu, start_wall = time.process_time(), time.perf_counter()
        for ws, _ in sockets:
            await sender.send(ws, "AAPL", row)
        cpu += time.process_time() - start_cpu
        wall += time.perf_counter() - start_wall
        # Correctness work is excluded from measured encoding/send time.
        expected = json.dumps(row, separators=(",", ":"), ensure_ascii=False)
        assert all(sink.last == expected for _, sink in sockets)
    stats = sender.stats()
    assert stats["sent_rows"] == updates * subscribers
    assert stats["encode_attempts"] == updates * (subscribers if mode == "legacy" else 1)
    return dict(mode=mode, subscribers=subscribers, updates=updates, processCpuMs=cpu * 1000,
                wallMs=wall * 1000, deliveredRows=sum(s.rows for _, s in sockets),
                deliveredBytes=sum(s.bytes for _, s in sockets), encoding=stats,
                providerReads=0, barAggregations=0)


class FakeFeed:
    def __init__(self):
        self.data_list, self.running = [], False

    def start(self):
        self.running = True

    def stop(self):
        self.running = False


class FakeRest:
    def __init__(self):
        self.calls = 0

    def get_live_stock_prices(self, ticker):
        self.calls += 1
        return {"close": "100", "previousClose": "99", "volume": "5"}


def percentile(values, fraction):
    return sorted(values)[math.ceil(len(values) * fraction) - 1]


async def network(mode, subscribers, updates):
    import uvicorn
    from websockets.asyncio.client import connect
    from app.main import create_app

    sender = LegacyFanout() if mode == "legacy" else QuoteFanout()
    rest = FakeRest()
    app = create_app(api_key="synthetic-no-provider", seed_client=rest,
                     client_factory=lambda *_args, **_kwargs: FakeFeed(), quote_fanout=sender)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False,
                                         ws_per_message_deflate=False))
    server_task = asyncio.create_task(server.serve(sockets=[listener]))
    latencies, delivered_bytes = [], 0

    async def wait_until(predicate):
        async with asyncio.timeout(10):
            while not predicate():
                await asyncio.sleep(0.005)

    try:
        await wait_until(lambda: server.started)
        async with AsyncExitStack() as stack:
            clients = [await stack.enter_async_context(connect(
                f"ws://127.0.0.1:{port}/live_grid_ws", compression=None, ping_interval=None))
                for _ in range(subscribers)]
            for client in clients:
                await client.send(json.dumps({"params": {"symbol": "AAPL"}}))
            manager = app.state.manager
            await wait_until(lambda: len(manager._conns) == subscribers and manager._clients.get("us") is not None)

            async def publish(index):
                nonlocal delivered_bytes
                message = tick(index)
                began = time.perf_counter()
                manager._clients["us"].data_list.append(message)

                async def read(client):
                    nonlocal delivered_bytes
                    async with asyncio.timeout(5):
                        while True:
                            text = await client.recv()
                            row = json.loads(text)
                            assert row["symbol"] == "AAPL"
                            if row["price"] == message["p"]:
                                assert row == dict(app.state.quotes.rows["AAPL"])
                                delivered_bytes += len(text.encode("utf-8"))
                                return (time.perf_counter() - began) * 1000

                return await asyncio.gather(*(read(c) for c in clients))

            await publish(1)  # finish baseline seeding/feed startup outside measurements
            delivered_bytes = 0
            before = sender.stats()
            start_cpu, start_wall = time.process_time(), time.perf_counter()
            for index in range(2, updates + 2):
                latencies.extend(await publish(index))
            cpu, wall = time.process_time() - start_cpu, time.perf_counter() - start_wall
            after = sender.stats()
            assert len(latencies) == subscribers * updates
            assert after["sent_rows"] - before["sent_rows"] == subscribers * updates
        await wait_until(lambda: sender.stats()["active_sockets"] == 0 and not manager._conns)
        return dict(mode=mode, subscribers=subscribers, updates=updates,
                    combinedClientServerCpuMs=cpu * 1000, wallMs=wall * 1000,
                    receiveP50Ms=percentile(latencies, 0.5), receiveP95Ms=percentile(latencies, 0.95),
                    receiveMaxMs=max(latencies), deliveredRows=len(latencies), deliveredBytes=delivered_bytes,
                    encodeAttempts=after["encode_attempts"] - before["encode_attempts"],
                    cacheHits=after["cache_hits"] - before["cache_hits"],
                    fakeSnapshotReads=rest.calls, providerReads=0, barAggregations=0)
    finally:
        server.should_exit = True
        await asyncio.wait_for(server_task, 10)
        listener.close()


async def replay(updates, network_updates):
    micro_runs, network_runs = [], []
    for subscribers in (1, 8, 32):
        for mode in ("legacy", "shared", "shared", "legacy"):
            micro_runs.append(await micro(mode, subscribers, updates))
    if network_updates:
        for subscribers in (1, 8, 32):
            for mode in ("legacy", "shared", "shared", "legacy"):
                network_runs.append(await network(mode, subscribers, network_updates))
    for subscribers in (1, 8, 32):
        sizes = {r["deliveredBytes"] for r in micro_runs if r["subscribers"] == subscribers}
        assert len(sizes) == 1, "wire bytes changed across modes"
        network_sizes = {r["deliveredBytes"] for r in network_runs if r["subscribers"] == subscribers}
        assert len(network_sizes) <= 1, "loopback quote payload bytes changed across modes"
    return {"microScope": "Real Starlette serialization and ASGI sends; excludes quote mutation and oracle checks",
            "networkScope": "Real loopback app WebSockets, fake feeds; CPU combines server and client",
            "micro": micro_runs, "network": network_runs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--updates", type=int, default=5000)
    parser.add_argument("--network-updates", type=int, default=8, help="0 skips real loopback")
    parser.add_argument("--output", type=Path, default=Path("/tmp/live-grid-quote-fanout.json"))
    args = parser.parse_args()
    if not (100 <= args.updates <= 20000 and 0 <= args.network_updates <= 40):
        parser.error("use 100–20000 updates and 0–40 network updates")
    with tempfile.TemporaryDirectory(prefix="quote-fanout-") as runtime:
        # Configure the benchmark's own process before importing app.main's default app.
        os.environ.update(OPENBB_API_AUTH="false", LIVE_GRID_CHART="false", LIVE_GRID_CHART_STREAM="false",
                          LIVE_GRID_WATCHLIST=str(Path(runtime) / "watchlist.json"),
                          LIVE_GRID_SPOOL_DIR=str(Path(runtime) / "spool"), TA_STUDIES_DIR="")
        result = asyncio.run(replay(args.updates, args.network_updates))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
