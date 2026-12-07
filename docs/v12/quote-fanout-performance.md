# v12 live-grid quote fanout

2026-12-01. Local backend change on `codex/v12-chart-api`; not deployed or repinned.

## Behavior

`/live_grid_ws` now shares immutable JSON text when at least two quote sockets are active.
Each connection keeps its own subscription, dirty-symbol set, 250 ms producer cadence and
send task. A slow socket does not hold a global lock or queue that blocks another socket.
Identical rows still produce all the same sends; only repeated JSON encoding is removed.

The sender snapshots a flat row and compares ordered, typed scalar fields before reuse.
All fields matter: unchanged price with changed volume, bid/ask, timestamps or any other
value must encode again. Numeric types, signed zero and dictionary key order preserve the
exact text Starlette would emit. Unicode and nonfinite handling match the existing encoder;
this does not introduce a new numeric policy. Nested values or nonstring keys are encoded
fresh and never retained. Failed encoding cannot overwrite a good retained entry.

The default LRU retains at most 2,048 symbol entries and 2 MiB of UTF-8 encoded payload.
The byte limit describes encoded payload, not total Python heap or process RSS; the entry
limit also bounds fingerprint/dictionary overhead. Retention is cleared when fewer than two
quote sockets remain. The one-socket path calls the original `send_json` directly.

Subscription filtering, feed union/rebuild behavior, quote arithmetic, tick recording,
authentication and the accepted-candle/chart-stream protocol are unchanged. The optional
Python `create_app(quote_fanout=...)` argument is a benchmark injection seam, not an HTTP
route, deployment switch or authentication bypass.

## Diagnostics

`GET /health` adds `quote_fanout` aggregate counters:

- `encode_attempts`: JSON encoding operations attempted, including ones that fail.
- `cache_hits`: encodings avoided by reusing matching immutable text.
- `sent_rows`: sends completed at the ASGI interface; not client acknowledgments.
- `active_sockets`: active quote socket handlers, including handlers awaiting subscriptions.
- `retained_rows`, `retained_bytes`, `evictions`: bounded cache state.

No quote values, symbols, credentials or connection IDs are exposed by these counters.

## Reproduce

With a Python 3.12 development environment containing the local backend packages:

```sh
uv venv --python 3.12 /tmp/live-grid-bench-venv
uv pip install --python /tmp/live-grid-bench-venv/bin/python \
  -e ./v10/kdb/source -e ./live-grid/openbq-ta -e './live-grid[dev]'
/tmp/live-grid-bench-venv/bin/python scripts/quote-fanout-replay.py
```

`--network-updates 0` runs only the encoding/ASGI layer. `--updates` controls that layer
(default 5,000); `--network-updates` controls the real socket layer (default eight after
warmup). `--output` overrides `/tmp/live-grid-quote-fanout.json`.

For each 1/8/32-subscriber case, run order is legacy/shared/shared/legacy. The legacy sender
uses the previous production `send_json` operation without snapshot/fingerprint overhead.

**Encoding/ASGI layer:** uses actual Starlette WebSockets and captures ASGI messages. Quote
mutation and correctness checks are outside timed sections. CPU includes encoding, sender
dispatch and ASGI capture/UTF-8 payload counting, without network transport. Every row's text
is compared with the original encoder, and total rows/UTF-8 payload bytes must match.

**Loopback layer:** runs the production FastAPI app on Uvicorn with real WebSocket clients,
the production feed-drain and 250 ms quote-flush cadence, deterministic fake feeds and fake
REST snapshots. Runtime files are temporary, auth is disabled only in the benchmark's own
loopback process, and there is no real provider traffic or q process. Each update must reach
every client within a bounded wait and match the full current quote row. Send/receive counts
and payload bytes must match. CPU combines server and clients in the same process and is
reported separately from the isolated encoding layer.

## Observed result

The table below summarizes the recorded balanced replay in `quote-fanout-replay.json`.

| Subscribers | Legacy CPU / 5,000 updates | Shared CPU | Encoding attempts, legacy → shared |
| --- | --- | --- | --- |
| 1 | 12.56 ms | 12.60 ms | 5,000 → 5,000 |
| 8 | 78.17 ms | 57.81 ms | 40,000 → 5,000 |
| 32 | 303.25 ms | 191.83 ms | 160,000 → 5,000 |

For the eight-update real loopback trial, encoding attempts were 8 → 8 at one subscriber,
64 → 8 at eight subscribers, and 256 → 8 at 32 subscribers. All rows and payload bytes matched.

JSON encoding work falls from one encode per subscriber/update to one per distinct row
state observed across subscribers. Staggered producers can observe different states and
legitimately encode more often; the cache does not delay updates to force a shared batch.
Rows and UTF-8 JSON payload bytes delivered are unchanged. Network bandwidth and transport
compression are not reduced by this change.

Loopback tick-to-receive p95 remains near the 250 ms flush cadence. Combined client/server
CPU is small and variable in this short trial; it is not a clean server-only speedup or a
production connection-capacity claim. These results support reducing duplicate encoding
work, not promising lower latency at an unchanged cadence.

Quote fanout performs no candle aggregation. Real provider reads and bar aggregations are
zero in this replay, so no improvement to those paths is claimed. Fake REST snapshot counts
cover connection seeding only and are reported separately.

## Verification

Tests cover byte parity, all-field invalidation, mutations, nonflat fallback, retention limits,
encoding failures, send independence, distinct subscriptions and disconnect cleanup. The
full live-grid suite excludes tests marked `network` by its existing default configuration.
The real loopback replay uses synthetic data, independent of that external-provider suite.
