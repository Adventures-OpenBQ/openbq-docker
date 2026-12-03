# Live-grid quote fanout implementation plan

> **For agentic workers:** Use superpowers:executing-plans task by task.

**Goal:** Measure 1/8/32-subscriber quote fanout and remove redundant JSON encoding when useful.
**Architecture:** App-owned bounded immutable-row serializer; existing per-socket producer
and dirty tracking stay in place. Single-socket path keeps original send_json behavior.
**Tech Stack:** Python, FastAPI/Starlette, asyncio, pytest, Uvicorn, WebSockets.
**Spec:** ../specs/2026-12-01-live-grid-fanout-design.md

## Global Constraints

- Existing v12 backend worktree; leave untracked live-grid/openbq-ta/uv.lock untouched.
- No tick loss, financial formula changes, subscription/auth changes or shared send queue.
- Preserve exact text encoding and latest-row semantics, bounded retained data only.
- No real provider traffic, q process, deployment, image build or source repin.

## Review Focus

- Same price with different volume/bid/ask/time must invalidate cached text.
- Mutable rows, nested values, signed zero, numeric types and Unicode preserve output bytes.
- Subscription changes and disconnects must clean up socket counts and filtering.
- A slow or failed send cannot block other sockets or poison retained text.
- Report CPU/encoding gains separately from cadence/network delivery latency.

### Task 1: Serialization and integration

Files: live-grid/app/quote_fanout.py; live-grid/app/main.py;
live-grid/tests/test_quote_fanout.py; live-grid/tests/test_main.py.

- [x] Run existing quote/socket baseline tests.
- [x] Write failing tests for byte parity, row changes, bounded retention, lifecycle and send independence.
- [x] Add sender with one-socket bypass and multi-socket row reuse, wire it into producer,
      expose aggregate counters and retain dependency injection for benchmark baseline.
- [x] Run focused unit/socket/filtering tests.

### Task 2: Fanout evidence and regression checks

Files: scripts/quote-fanout-replay.py; docs/v12/quote-fanout-performance.md and results.

- [x] Compare original send_json with shared encoding through real Starlette send calls
      for 1/8/32 subscribers, including exact output checks and encoding counts.
- [x] Drive real loopback production WebSockets with fake feeds; verify delivered rows,
      filtering and latency, with temporary files and bounded waits.
- [x] Run full live-grid suite/lint/diff checks and obtain fresh review.
- [x] Fix actionable findings with reproducing tests and commit scoped local changes.
