# Measure and reduce live-grid quote fanout work

The user authorized continuing with the proposed 1/8/32 subscriber benchmark. Measure
the quote path first, then reuse serialized rows if measured savings justify it. This
scope does not change financial calculations, provider reads, aggregation or chart cursors.

Retain per-connection dirty sets, subscription filtering, 250 ms flush cadence, independent
send tasks and authentication. A slow socket must not hold up another. Reuse immutable JSON
text only for identical complete flat quote rows, not connection-specific envelopes. Detect
same-price changes to volume, bid/ask, timestamps or any other field. Match Starlette JSON
encoding exactly, including Unicode, numeric types and signed zero. Freeze the row before
encoding in the multi-client path so later quote/seed changes cannot mutate cached text.

Use a bounded latest-row LRU with entry and encoded-byte limits. Non-flat rows use uncached
serialization. Disable retention and use the original send_json path while fewer than two
quote sockets are active. A failed encode cannot replace a good cache entry. Expose only
aggregate encoding/cache counters, with no rows, symbols, credentials or connection IDs.

Benchmark two layers: real Starlette/ASGI serialization+fanout without network overhead,
and actual loopback WebSockets through the production app with deterministic fake feeds.
Compare 1/8/32 subscribers, CPU, JSON encoding count, delivered bytes/rows and tick-to-receive
latency. Quote traffic has no candle aggregation; do not claim improvements to q reads or
bar calculations. Separate transport savings from serialization savings. Use synthetic data,
temporary runtime files, no providers/credentials/q, and no production deployment.
