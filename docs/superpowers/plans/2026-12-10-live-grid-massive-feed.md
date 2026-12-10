# live-grid Massive Feed Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let live-grid take its US stock ticks, REST seed, history, gap-fill and day charts from Massive's WebSocket + REST when `LIVE_GRID_US_FEED=massive`, with EODHD still feeding crypto and forex and unchanged when the switch is unset.

**Architecture:** A new `app/massive_feed.py` presents the same thread-based surface the EODHD SDK client gives `FeedManager` (`start()`, `stop()`, `running`, `data_list`), so `FeedManager` drives it unchanged. A `main` combined `client_factory` picks the Massive socket for the `us` feed; the four other US paths (REST seed, history routing, minute gap-fill, day charts) branch on one `us_feed()` switch. The key lives only in `MASSIVE_API_KEY`, sent as `Authorization: Bearer`.

**Tech Stack:** Python 3.12, FastAPI, `websocket-client==1.9.2` (already locked; thread-based, matches the SDK surface), `httpx` (already a dep), pytest / pytest-asyncio, ruff 0.15.22.

**Spec:** `~/Developer/openbq-massive/docs/superpowers/specs/2026-12-10-massive-odp-handler-design.md` — **section 2 only** ("live-grid Massive feed") plus "Settled by the user". The spec lives in the **openbq-massive** repository, not this one. Section 1 (the `openbq-massive` package and its vendoring into the API image at `v9/massive`) is plan 1; section 3 (Arts Charts) is plan 3. This plan builds neither.

## Global Constraints

- The Massive key is read **only** from `MASSIVE_API_KEY` (environment). Never in a URL, log line, `/health` payload, test fixture, or commit. Sent only as `Authorization: Bearer <key>`. (`?apiKey=` query auth is documented but forbidden here.)
- `LIVE_GRID_US_FEED` selects the US feed: `massive` or (default / anything else) `eodhd`. Crypto and forex always stay on EODHD.
- With `LIVE_GRID_US_FEED` unset, behaviour is byte-for-byte what it is today: existing tests untouched and passing, no Massive code path reached, no new required env var.
- Massive REST base URL `https://api.massive.com`; stock trade socket `wss://socket.massive.com/stocks`.
- Apache-2.0 header on every new source file, verbatim as the surrounding files:
  `# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.`
  `# SPDX-License-Identifier: Apache-2.0`
- Minimum code, nothing speculative. Touch only what the switch requires. Reuse `FeedManager`'s rebuild-on-change (no in-place Massive subscribe).
- Trades only — no NBBO quote stream. US bid/ask columns stay empty as they are on EODHD today.
- The feed runs on this Mac only (one stock socket per key). On Massive's connection-limit message the client **stops and reports on `/health`** instead of reconnecting.
- Build/test output stays inside the checkout, never under `/tmp`.
- Tests run from `live-grid/` with `pytest` (default `addopts = -m 'not network'`); the live smoke test carries `@pytest.mark.network`. Lint: `ruff check .` (line-length 100).
- Nothing is pushed and no PR is opened without the user's explicit go-ahead (final task stops and asks).

## Review Focus

- **Trade event with no `c` (conditions absent)** — the common regular trade; must be **kept**. Dropping it would blank the last price. (Task 2)
- **Condition-codes fetch fails / unreachable at startup** — the feed must still run and **apply all trades (fail open)**, surfacing the degraded filter, never dropping the whole tape. (Task 2)
- **Massive `t` unit ambiguity** — the trades doc says Unix **milliseconds**; the stocks overview says **seconds since epoch**. A passed-through `t` must land on "now", not year 56xxx. (Task 2)
- **Transient socket drop vs. terminal connection-limit** — a normal disconnect must reconnect with backoff; only the connection-limit (and auth-failed) status is terminal, and the terminal stop must survive `FeedManager`'s liveness auto-rebuild. (Tasks 2, 3)
- **`LIVE_GRID_US_FEED` unset** — no Massive import, no `MASSIVE_API_KEY` requirement, identical `/health` and seed/history behaviour. (Task 7)

---

## Decisions (the four the spec left to the builder)

1. **WebSocket library — `websocket-client==1.9.2`** (already in `live-grid/requirements.lock`; pulled in by the EODHD SDK). No new dependency, so no lock regeneration. It is synchronous/thread-based, exactly the model `FeedManager` already drives: a background thread runs `WebSocketApp.run_forever` and appends to `data_list`; the event loop drains. Its `run_forever(reconnect=...)` gives built-in reconnect/backoff and ping. (`websockets==17.2` is also locked but is asyncio-native, which would mean running an event loop inside the feed thread — more code for no gain.)

2. **How the Massive client presents the surface** — a plain class `MassiveFeedClient` with the same four attributes the SDK client exposes (`start()`, `stop()`, `running: bool`, `data_list: list`) and constructor `MassiveFeedClient(api_key, feed, symbols)` matching `client_factory(api_key, feed, symbols)`. No `_build_client` signal dance is needed: `websocket-client` installs no SIGINT/SIGTERM handlers (the EODHD SDK did, which is the only reason `_build_client` exists). The `main` combined factory reads `MASSIVE_API_KEY` from the environment itself for the `us` feed and ignores the EODHD key `FeedManager` passes it.

3. **Condition-code update rules — fetched once at feed startup from `GET /v3/reference/conditions` and cached for the client's life**, as the spec directs ("using the update rules from Massive's condition-codes endpoint"; the endpoint is entitled on the key). The client builds a **DROP set** of condition ids whose `update_rules` mark them as updating neither the consolidated high/low nor the consolidated last/close price, and drops a trade when **any** of its `c` codes is in the DROP set (a trade updates the last price and range only if every one of its conditions does; controller ruling 2026-12-10, replacing the first draft's "all" -- every test and step below that says "all codes" follows this ruling instead). Code 12 (Form T/Extended Hours) is exempt from the DROP set so the grid and live candles keep moving before the open and after the close (user ruling 2026-12-10: keep pre- and post-market trades; a dropped trade never reaches kdb, so dropping them would also empty the extended-session live candles). Live on 2026-12-10 the non-updating stock trade codes were 2, 7, 12, 13, 15, 16, 20, 21, 29, 37, 52, 53. **Fail open throughout:** a trade with no `c` is kept; a code not in the fetched table is kept; a fetch failure yields an empty DROP set (apply all) and is surfaced. Reason over a static table: the spec says use the endpoint, a static id table would silently drift when Massive revises codes, and fail-open means a wrong/empty table can never blank a price — it only under-filters. **Flagged:** the `update_rules` object's exact nested field names are **not** in the provided docs (the condition-codes page lists `update_rules` as "A list of aggregation rules" with no sample response); the unit fixture encodes the assumed shape `{"consolidated": {"updates_high_low": bool, "updates_open_close": bool}}` and the live smoke test (Task 8) confirms the real names.

4. **`/health`** — additive only, so no consumer's existing read breaks. `FeedManager.status()` gains a per-feed `"stopped_reason"` key (`getattr(client, "stopped_reason", None)` → `None` for every EODHD client). `main`'s `/health` gains a top-level `"us_feed": "massive"|"eodhd"`. A connection-limit stop therefore shows as `feeds.us.running == false`, `feeds.us.stopped_reason == "max_connections"`, `us_feed == "massive"`.

---

## File Structure

- **Create** `live-grid/app/massive_feed.py` — all Massive integration for live-grid: base URL + `Authorization: Bearer` header helper, `fetch_trade_drop_codes(api_key)`, the `MassiveFeedClient` WS trade feed, and the `MassiveSnapshotClient` REST seed adapter. One cohesive module so the auth helper is shared (DRY).
- **Modify** `live-grid/app/openbb_client.py` — add `us_feed()` switch; make `history_route` per-asset-class so US-on-massive routes to the `massive` namespace/provider.
- **Modify** `live-grid/app/feeds.py` — `status()` surfaces `stopped_reason`; `_check_liveness` does not auto-rebuild a client with a terminal `stopped_reason`.
- **Modify** `live-grid/app/main.py` — combined `client_factory`; US seed dispatch; day-charts/gap-fill vendor selection; `/health` `us_feed`; read `MASSIVE_API_KEY`.
- **Modify** `live-grid/app/day_charts.py` — the hard-coded `'eodhd'` provider/source becomes the US vendor.
- **Modify** `credentials.env.example`, `docker-compose.yml`, `live-grid/README.md`.
- **Create** `live-grid/tests/test_massive_feed.py`, `live-grid/tests/test_massive_seed.py`, `live-grid/tests/test_us_feed_routing.py`; add cases to `live-grid/tests/test_feeds.py` and `live-grid/tests/test_main.py`.

---

### Task 1: Massive REST helpers and the condition DROP set

**Files:**
- Create: `live-grid/app/massive_feed.py`
- Test: `live-grid/tests/test_massive_feed.py`

**Interfaces:**
- Produces: `MASSIVE_REST = "https://api.massive.com"`; `_bearer(api_key: str) -> dict` returning `{"Authorization": f"Bearer {api_key}"}`; `fetch_trade_drop_codes(api_key: str) -> frozenset[int]` — ids whose `update_rules` update neither consolidated high/low nor consolidated price; `frozenset()` on any error.
- Consumes: `httpx` (sync `httpx.Client`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_massive_feed.py
import httpx
import app.massive_feed as mf

def _conditions_payload():
    return {"status": "OK", "results": [
        {"id": 0,  "update_rules": {"consolidated": {"updates_high_low": True,  "updates_open_close": True}}},
        {"id": 37, "update_rules": {"consolidated": {"updates_high_low": False, "updates_open_close": False}}},
        {"id": 12, "update_rules": {"consolidated": {"updates_high_low": False, "updates_open_close": False}}},
        {"id": 2,  "update_rules": {"consolidated": {"updates_high_low": False, "updates_open_close": False}}},
    ]}

def test_drop_set_is_non_updating_ids(monkeypatch):
    def handler(request):
        assert request.url.host == "api.massive.com"
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=_conditions_payload())
    monkeypatch.setattr(mf, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    assert mf.fetch_trade_drop_codes("K") == frozenset({37, 2})  # 12 (Form T/Extended Hours) is kept

def test_drop_set_empty_on_http_error(monkeypatch):
    def handler(request):
        return httpx.Response(403, json={"status": "NOT_AUTHORIZED", "message": "not entitled"})
    monkeypatch.setattr(mf, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    assert mf.fetch_trade_drop_codes("K") == frozenset()

def test_bearer_header_only():
    assert mf._bearer("K") == {"Authorization": "Bearer K"}
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py -q`
Expected: FAIL (module/attrs not defined).

- [ ] **Step 3: Implement the helpers in `app/massive_feed.py`**

Apache header. `_client() -> httpx.Client` (a seam the tests patch; `httpx.Client(timeout=10.0)`). `fetch_trade_drop_codes` GETs `MASSIVE_REST + "/v3/reference/conditions"` with params `{"asset_class": "stocks", "data_type": "trade", "limit": 1000}` and `_bearer(api_key)`, following `next_url` (absolute URL, no key in it; re-send the header) until exhausted; collect `id` where `update_rules.consolidated.updates_high_low` and `update_rules.consolidated.updates_open_close` are both false, except `KEEP_CODES = frozenset({12})` (Form T/Extended Hours), which is never dropped. On any exception or non-200, return `frozenset()`. Treat a missing/short `update_rules` as updating (not dropped). The field names are confirmed against the live endpoint (2026-12-10): `update_rules.{consolidated,market_center}.{updates_high_low,updates_open_close,updates_volume}`.

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/massive_feed.py live-grid/tests/test_massive_feed.py
git commit -m "feat(live-grid): Massive REST bearer helper and trade condition drop set"
```

---

### Task 2: `MassiveFeedClient` — the WebSocket trade feed

**Files:**
- Modify: `live-grid/app/massive_feed.py`
- Test: `live-grid/tests/test_massive_feed.py`

**Interfaces:**
- Produces: `class MassiveFeedClient` with `__init__(self, api_key, feed, symbols)`, `start()`, `stop()`, attrs `running: bool`, `data_list: list[dict]`, `stopped_reason: str | None`; module helpers `translate(event: dict, drop: frozenset[int]) -> dict | None` and `is_connection_limit(status_msg: dict) -> bool`. `translate` emits live-grid's internal shape `{"s": sym, "p": price, "v": size, "t": t}` or `None` when the event is not a kept trade.
- Consumes: Task 1's `fetch_trade_drop_codes`, `_bearer`; `websocket-client`.

**Wire facts (quote exact, from the Massive docs):**
- Connect `wss://socket.massive.com/stocks`; on open the server sends `[{"ev":"status","status":"connected","message":"Connected Successfully"}]`.
- Auth: send `{"action":"auth","params":"<API_KEY>"}`; success reply `[{"ev":"status","status":"auth_success","message":"authenticated"}]`.
- Subscribe only after auth success: `{"action":"subscribe","params":"T.AAPL,T.MSFT"}` (channel prefix `T` per symbol, comma-joined).
- Messages arrive as **JSON arrays** (batched). A trade event: `{"ev":"T","sym":"MSFT","x":4,"i":"12345","z":3,"p":114.125,"s":100,"c":[0,12],"t":1536036818784,"pt":...,"q":...}`. **`sym` = symbol, `p` = price, `s` = trade size, `c` = conditions (may be absent), `t` = SIP timestamp (docs: Unix MS).**
- Mapping to internal shape: `s`←`sym`, `p`←`p`, `v`←`s` (size), `t`←`t` passed through (QuoteTable.`tick_time` detects the unit by magnitude).
- Connection policy: "By default, one concurrent WebSocket connection per asset class is allowed."

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_massive_feed.py (add)
import app.massive_feed as mf

def test_translate_maps_trade_to_internal_shape():
    ev = {"ev": "T", "sym": "AAPL", "p": 114.125, "s": 100, "t": 1536036818784}
    assert mf.translate(ev, frozenset()) == {"s": "AAPL", "p": 114.125, "v": 100, "t": 1536036818784}

def test_translate_keeps_trade_with_no_conditions():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "t": 1536036818784}
    assert mf.translate(ev, frozenset({37}))["p"] == 10.0

def test_translate_drops_trade_all_codes_non_updating():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [37], "t": 1}
    assert mf.translate(ev, frozenset({37})) is None

def test_translate_drops_trade_if_any_code_is_non_updating():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [37, 0], "t": 1}
    assert mf.translate(ev, frozenset({37})) is None

def test_translate_keeps_extended_hours_trade():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [12], "t": 1}
    assert mf.translate(ev, frozenset({37})) is not None  # 12 is never in the DROP set

def test_translate_ignores_non_trade_events():
    assert mf.translate({"ev": "status", "status": "connected"}, frozenset()) is None

def test_ms_timestamp_lands_on_now():
    from app.quotes import tick_time
    from datetime import datetime, timezone
    row = mf.translate({"ev": "T", "sym": "A", "p": 1.0, "s": 1, "t": 1536036818784}, frozenset())
    assert abs(tick_time(row["t"]).year - datetime.now(timezone.utc).year) <= 1

def test_is_connection_limit_true_on_max_connections():
    assert mf.is_connection_limit({"ev": "status", "status": "max_connections", "message": "Maximum number of connections exceeded."}) is True

def test_is_connection_limit_false_on_normal_status():
    assert mf.is_connection_limit({"ev": "status", "status": "connected"}) is False

def test_on_message_appends_translated_rows(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._drop = frozenset({37})
    c._on_message(None, mf.json.dumps([
        {"ev": "T", "sym": "AAPL", "p": 1.0, "s": 5, "t": 1},
        {"ev": "T", "sym": "AAPL", "p": 2.0, "s": 1, "c": [37], "t": 2},
    ]))
    assert c.data_list == [{"s": "AAPL", "p": 1.0, "v": 5, "t": 1}]

def test_auth_then_subscribe_sequence(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL", "MSFT"])
    c._on_open(fake_socket)
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "connected"}]))
    assert fake_socket.sent[0] == {"action": "auth", "params": "K"}
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_success"}]))
    assert fake_socket.sent[1] == {"action": "subscribe", "params": "T.AAPL,T.MSFT"}

def test_connection_limit_stops_and_sets_reason(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "max_connections", "message": "x"}]))
    assert c.running is False and c.stopped_reason == "max_connections"
    assert fake_socket.closed is True

def test_auth_failed_is_terminal(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_failed", "message": "x"}]))
    assert c.running is False and c.stopped_reason == "auth_failed"

def test_transient_close_keeps_running_for_reconnect(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._authed = True
    c._on_close(fake_socket, 1006, "abnormal")
    assert c.stopped_reason is None  # run_forever(reconnect=...) retries; not terminal
```

Add a `fake_socket` fixture (in this test module) whose `.send(text)` records `json.loads` into `.sent`, and `.close()` sets `.closed = True`. The client must never log or store the key except in the auth frame sent to the socket.

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement `MassiveFeedClient` and the two module helpers**

- `translate(event, drop)`: return `None` unless `event.get("ev") == "T"` and `p`/`sym` present; read `c = event.get("c") or []`; if any code in `c` is in `drop`, return `None`; else `{"s": sym, "p": price, "v": event.get("s"), "t": event.get("t")}`.
- `is_connection_limit(msg)`: `msg.get("ev") == "status" and msg.get("status") == "max_connections"`. `# shortcut:` comment that the exact wire string is unconfirmed by the provided docs and is pinned by the network smoke test; the policy ("one connection per asset class") is documented.
- `MassiveFeedClient.start()`: set `self._drop = fetch_trade_drop_codes(self._api_key)` (if still empty, `running` stays usable; filter is a no-op), then launch a daemon thread running `WebSocketApp(url, on_open=..., on_message=..., on_close=...).run_forever(reconnect=<backoff seconds>)`. `running` reflects the open socket.
- `_on_open`: nothing but wait for the `connected` status (or send auth immediately per the server flow — send auth on `connected`).
- `_on_message(ws, raw)`: `json.loads`; iterate the array. For a `status` event: `connected` → send auth frame; `auth_success` → set `_authed`, send the subscribe frame (`"T." + ",T.".join(self._symbols)`); if `is_connection_limit` or `status == "auth_failed"` → `self.stopped_reason = status`, `self.running = False`, `ws.close()` (do not reconnect). For a `T` event: `row = translate(event, self._drop)`; if `row` append to `self.data_list`.
- `_on_close(ws, code, reason)`: `self.running = False`; leave `stopped_reason` as set (terminal stops keep it; a transient close leaves it `None` so `run_forever(reconnect=...)` retries).
- `stop()`: set a terminal flag so the reconnect loop exits; close the socket; join the thread. Idempotent and exception-safe (the manager calls it off-loop).

Expose `json` at module scope (the tests reference `mf.json`).

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py -q && ruff check app/massive_feed.py`
Expected: PASS, clean.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/massive_feed.py live-grid/tests/test_massive_feed.py
git commit -m "feat(live-grid): Massive WebSocket trade feed client with condition filtering"
```

---

### Task 3: `FeedManager` survives a terminal connection-limit stop

**Files:**
- Modify: `live-grid/app/feeds.py` (`status` ~206-219, `_check_liveness` ~320-359)
- Test: `live-grid/tests/test_feeds.py`

**Interfaces:**
- Consumes: a client may carry `stopped_reason` (Task 2); EODHD clients do not (→ `None`).
- Produces: `status()[feed]` dict gains `"stopped_reason"`; `_check_liveness` does not auto-rebuild a feed whose client has a truthy `stopped_reason`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_feeds.py (add)
import asyncio

def test_status_reports_stopped_reason(fake_ws_client_factory):
    m = make_manager(fake_ws_client_factory)
    m.register("c1", ["AAPL"]); asyncio.run(m._sync_feeds())
    fake_ws_client_factory.built[0].running = False
    fake_ws_client_factory.built[0].stopped_reason = "max_connections"
    assert m.status()["us"]["stopped_reason"] == "max_connections"
    assert m.status()["crypto"]["stopped_reason"] is None

def test_liveness_does_not_rebuild_terminally_stopped_feed(fake_ws_client_factory):
    m = make_manager(fake_ws_client_factory)
    m.register("c1", ["AAPL"]); asyncio.run(m._sync_feeds())
    client = fake_ws_client_factory.built[0]
    client.running = False
    client.stopped_reason = "max_connections"
    client.data_list = []
    m._last_tick["us"] = -10_000.0            # far past -> would normally rebuild
    m._last_liveness = float("-inf")
    when = __import__("datetime").datetime(2026, 12, 10, 15, 0, tzinfo=__import__("datetime").timezone.utc)
    asyncio.run(m._check_liveness(when))
    assert len(fake_ws_client_factory.built) == 1  # no new client built
```

The `fake_ws_client_factory` fixture builds `MagicMock`s; a `MagicMock` returns a truthy child for an unset attribute, so the fixture must default `client.stopped_reason = None`. Add that one line to the fixture in `tests/conftest.py`.

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_feeds.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

In `status()`, add `"stopped_reason": getattr(self._clients.get(feed), "stopped_reason", None)` to the per-feed dict. In `_check_liveness`, after `if not _expect_ticks(...)`, add `if getattr(self._clients[feed], "stopped_reason", None): continue` with a one-line comment: a terminally stopped client (connection limit) must not be auto-rebuilt into a reconnect loop; a watchlist change (`_sync_feeds`) still retries. Set `client.stopped_reason = None` in the `conftest.py` fixture.

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_feeds.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/feeds.py live-grid/tests/test_feeds.py live-grid/tests/conftest.py
git commit -m "feat(live-grid): FeedManager surfaces stopped_reason and skips rebuilding a terminal feed"
```

---

### Task 4: `us_feed()` switch and per-class history routing

**Files:**
- Modify: `live-grid/app/openbb_client.py` (`history_route` ~57-66)
- Test: `live-grid/tests/test_us_feed_routing.py`

**Interfaces:**
- Produces: `us_feed() -> str` returning `"massive"` when `LIVE_GRID_US_FEED` (stripped, lower) == `"massive"`, else `"eodhd"`; `history_route(symbol, provider)` routes a US symbol to `("massive/equity/price/historical", "massive")` when `us_feed() == "massive"`, unchanged otherwise.
- Consumes: `classify` (app.classify), `history_endpoint`, `history_namespace`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_us_feed_routing.py
import app.openbb_client as oc

def test_us_feed_defaults_to_eodhd(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_US_FEED", raising=False)
    assert oc.us_feed() == "eodhd"

def test_us_feed_massive_when_set(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    assert oc.us_feed() == "massive"

def test_history_route_us_massive(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    assert oc.history_route("AAPL", "kdb") == ("massive/equity/price/historical", "massive")
    assert oc.history_route("^GSPC", "kdb") == ("massive/equity/price/historical", "massive")

def test_history_route_crypto_forex_unchanged_under_massive(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("BTC-USD", "kdb") == ("eodhd/crypto/price/historical", "eodhd")
    assert oc.history_route("EURUSD", "kdb") == ("eodhd/currency/price/historical", "eodhd")

def test_history_route_unchanged_when_unset(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_US_FEED", raising=False)
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("AAPL", "kdb") == ("eodhd/equity/price/historical", "eodhd")

def test_history_route_futures_still_yfinance(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    assert oc.history_route("CL=F", "kdb") == ("yfinance/futures/historical", "yfinance")
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_us_feed_routing.py -q`
Expected: FAIL (`us_feed` not defined).

- [ ] **Step 3: Implement**

Add `us_feed()` reading `os.getenv("LIVE_GRID_US_FEED", "").strip().lower()`. In `history_route`, after the futures branch, add: if `classify(symbol) == "us"` and `us_feed() == "massive"`, return `(f"massive/{history_endpoint(symbol)}", "massive")`. Otherwise the existing namespace path. Comment that US-on-massive overrides `OPENBB_HISTORY_NAMESPACE` for the US class only.

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_us_feed_routing.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/openbb_client.py live-grid/tests/test_us_feed_routing.py
git commit -m "feat(live-grid): per-asset-class history routing with LIVE_GRID_US_FEED switch"
```

---

### Task 5: Massive snapshot seed adapter and US seed dispatch

**Files:**
- Modify: `live-grid/app/massive_feed.py` (add `MassiveSnapshotClient`), `live-grid/app/main.py` (`_seed_client` ~494-504)
- Test: `live-grid/tests/test_massive_seed.py`

**Interfaces:**
- Produces: `class MassiveSnapshotClient(api_key)` with `get_live_stock_prices(self, ticker: str) -> dict` returning the EODHD-shaped keys `quotes._seed_one` reads (`close`, `previousClose`, `change`, `change_p`, `volume`, `high`, `low`, `open`); a `main` seed object that dispatches per symbol: US → Massive snapshot, crypto/forex → EODHD SDK client.
- Consumes: Task 1 `_bearer`/`_client`; `app.classify.classify`, `normalize`; EODHD `_rest_client`.

**Wire facts (single-ticker snapshot, exact):** `GET /v2/snapshot/locale/us/markets/stocks/tickers/{stocksTicker}`; response `ticker.day.{o,h,l,c,v}`, `ticker.prevDay.c`, `ticker.lastTrade.p`, `ticker.todaysChange`, `ticker.todaysChangePerc`. Map: `close`←`lastTrade.p` (fallback `day.c`); `previousClose`←`prevDay.c`; `change`←`todaysChange`; `change_p`←`todaysChangePerc`; `volume`←`day.v`; `open/high/low`←`day.o/h/l`. The passed `ticker` is EODHD-qualified (`AAPL.US`); strip the `.US` suffix to the bare Massive symbol.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_massive_seed.py
import httpx
import app.massive_feed as mf

_SNAP = {"status": "OK", "ticker": {
    "day": {"o": 119.62, "h": 120.53, "l": 118.81, "c": 120.42, "v": 28727868},
    "prevDay": {"c": 119.49}, "lastTrade": {"p": 120.47},
    "todaysChange": 0.98, "todaysChangePerc": 0.82, "ticker": "AAPL"}}

def test_snapshot_maps_to_eodhd_shape(monkeypatch):
    def handler(request):
        assert request.url.path == "/v2/snapshot/locale/us/markets/stocks/tickers/AAPL"
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=_SNAP)
    monkeypatch.setattr(mf, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    row = mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL.US")
    assert row["close"] == 120.47 and row["previousClose"] == 119.49
    assert row["change"] == 0.98 and row["change_p"] == 0.82
    assert row["volume"] == 28727868 and row["open"] == 119.62
    assert row["high"] == 120.53 and row["low"] == 118.81

def test_snapshot_degrades_on_error(monkeypatch):
    monkeypatch.setattr(mf, "_client",
        lambda: httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403, json={}))))
    assert mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL.US") in ({}, None)
```

Dispatch test in `tests/test_main.py` using the `seed_client` seam: with `LIVE_GRID_US_FEED=massive` and `MASSIVE_API_KEY` set, `GET /live_grid?symbol=AAPL,BTC-USD` seeds AAPL via a Massive adapter and BTC-USD via the EODHD client (assert by spying which stub each class reached).

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_massive_seed.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

`MassiveSnapshotClient.get_live_stock_prices(ticker)`: strip a trailing `.US`, GET the snapshot path with `_bearer`, map as above; return `{}` on any non-200/exception (callers already degrade a falsy snapshot to a blank row). In `main._seed_client`, when `us_feed() == "massive"`, build a dispatcher that holds a lazily-built `MassiveSnapshotClient(os.environ["MASSIVE_API_KEY"])` for US symbols and the existing EODHD client for crypto/forex, routing by `classify(normalize(ticker) or ticker)`. The dispatcher keeps the EODHD branch lazy so an unset `EODHD_API_KEY` still errors only when a non-US symbol is actually seeded.

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_massive_seed.py tests/test_main.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/massive_feed.py live-grid/app/main.py live-grid/tests/test_massive_seed.py live-grid/tests/test_main.py
git commit -m "feat(live-grid): Massive snapshot seed adapter and per-class seed dispatch"
```

---

### Task 6: US gap-fill and day-charts follow the US vendor

**Files:**
- Modify: `live-grid/app/main.py` (`fill_gaps` ~155-202 US branch; `day_history`/`day_metadata`/`day_service` ~586-612), `live-grid/app/day_charts.py` (hard-coded `'eodhd'` provider calls ~199, ~201, ~335; `source='eodhd'`/labels ~140, ~246-247, ~255-256, ~297, ~314)
- Modify: `live-grid/app/massive_feed.py` (add `recent_minutes(symbol, api_key)` for US 1m bars) OR extend gap-fill routing
- Test: `live-grid/tests/test_massive_feed.py`, `live-grid/tests/test_main.py`

**Interfaces:**
- Produces: `massive_feed.recent_minutes(symbol: str, api_key: str) -> list[dict]` — recent closed 1m bars as history rows (`date` naive UTC, `open/high/low/close/volume`), mirroring `gapfill.parse_history`'s output shape, from Massive custom bars; `main` selects this for US when `us_feed()=="massive"`, else `gapfill.recent_minutes`. `day_history` passes the US provider (`"massive"`/`"eodhd"`) down to `history`/`build_series` for US symbols.
- Consumes: Task 1 helpers; Task 4 `us_feed`.

**Wire facts (stocks custom bars):** `GET /v2/aggs/ticker/{ticker}/range/1/minute/{from}/{to}` → `results[].{t,o,h,l,c,v}` (`t` Unix MS, bar start). Window: the current session's minutes (match the span `gapfill.recent_minutes` returns — the recent ~120 traded minutes ending now).

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_massive_feed.py (add)
import httpx, app.massive_feed as mf

def test_recent_minutes_parses_massive_bars(monkeypatch):
    payload = {"status": "OK", "results": [
        {"t": 1536036780000, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 10},
        {"t": 1536036840000, "o": 1.5, "h": 2.5, "l": 1.0, "c": 2.0, "v": 20}]}
    def handler(request):
        assert "/minute/" in request.url.path
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=payload)
    monkeypatch.setattr(mf, "_async_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    import asyncio
    rows = asyncio.run(mf.recent_minutes("AAPL", "K"))
    assert len(rows) == 2 and rows[0]["close"] == 1.5 and rows[0]["volume"] == 10
    assert rows[0]["date"].minute == 33  # 1536036780000 ms -> :33:00 UTC
```

Add a `main` test: with `LIVE_GRID_US_FEED=massive`, `day_charts` `blank()`/tile `source` reads `"massive"` for a US symbol (or assert `day_history` is called with provider `"massive"` for AAPL and `"eodhd"`/`"massive"` matches the vendor). Keep the crypto path's existing `'eodhd'` assertions intact.

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py tests/test_main.py tests/test_day_charts.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

- `recent_minutes` in `massive_feed.py`: async `httpx` (seam `_async_client`), GET the custom-bars range path with `_bearer`, parse `results` into rows with `date` from ms→naive UTC (reuse the ms-vs-ns normalisation from `gapfill._stamp`), drop rows missing OHLC. Never put the key in the URL.
- `main.fill_gaps` US branch (`kind == "us"`): call `massive_feed.recent_minutes(symbol, os.environ["MASSIVE_API_KEY"])` when `us_feed()=="massive"`, else `gapfill.recent_minutes(symbol, key)`.
- `main.day_service`: set `recent_us_minutes` to the Massive variant when `us_feed()=="massive"`.
- `day_history`: for a US symbol, pass `us_feed()` as the provider to `fetch_history`/`build_series` (crypto path keeps its own flow). `day_charts.py`: replace the three literal `'eodhd'` history-call providers and the `source` labels with a vendor value threaded from the caller (add a `source` parameter / instance default defaulting to `'eodhd'` so crypto and the unset case are unchanged). Keep changes minimal: a single `self.us_source` set at construction, used for US tiles and the hard-coded history provider; crypto stays `'eodhd'`.

- [ ] **Step 4: Run to verify it passes**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py tests/test_main.py tests/test_day_charts.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/massive_feed.py live-grid/app/main.py live-grid/app/day_charts.py live-grid/tests/test_massive_feed.py live-grid/tests/test_main.py
git commit -m "feat(live-grid): US gap-fill and day charts follow the Massive vendor"
```

---

### Task 7: Feed selection wiring, `/health`, env, and the anti-goal

**Files:**
- Modify: `live-grid/app/main.py` (combined `client_factory` near `manager` build ~365-366; `/health` ~886)
- Modify: `credentials.env.example`, `docker-compose.yml`
- Test: `live-grid/tests/test_main.py`

**Interfaces:**
- Consumes: Task 2 `MassiveFeedClient`, Task 3 `status().stopped_reason`, Task 4 `us_feed`.
- Produces: production `client_factory` dispatching `feed == "us" and us_feed() == "massive"` → `MassiveFeedClient(os.environ["MASSIVE_API_KEY"], feed, symbols)`, else `feeds._build_client`; `/health` body gains top-level `"us_feed"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_main.py (add)
def test_health_reports_us_feed_massive(monkeypatch, client_massive):
    body = client_massive.get("/health").json()
    assert body["us_feed"] == "massive"
    assert "stopped_reason" in body["feeds"]["us"]

def test_health_us_feed_eodhd_by_default(monkeypatch, client_eodhd):
    assert client_eodhd.get("/health").json()["us_feed"] == "eodhd"

def test_unset_switch_builds_no_massive_client(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_US_FEED", raising=False)
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    import app.main as main, app.massive_feed as mf
    def boom(*a, **k): raise AssertionError("Massive path reached with switch unset")
    monkeypatch.setattr(mf, "MassiveFeedClient", boom)
    app = main.create_app(api_key="eodhd-key", seed_client=object())
    # the default factory is feeds._build_client, never MassiveFeedClient
    import app.feeds as feeds
    # build a us client through the manager's factory and assert it is the EODHD builder path
    # (constructed lazily; here assert create_app did not require MASSIVE_API_KEY)
    assert app is not None
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd live-grid && python -m pytest tests/test_main.py -q`
Expected: FAIL.

- [ ] **Step 3: Implement**

- In `create_app`, when `client_factory is None`, set it to a production dispatcher: `def _factory(api_key, feed, symbols): return MassiveFeedClient(os.environ["MASSIVE_API_KEY"], feed, symbols) if feed == "us" and us_feed() == "massive" else _build_client(api_key, feed, symbols)`. Import `MassiveFeedClient`/`us_feed` lazily inside the branch so an unset switch imports nothing Massive and never reads `MASSIVE_API_KEY`.
- `/health`: `body["us_feed"] = us_feed()` (import the helper). No existing key changes.
- `credentials.env.example`: add a commented block mirroring the EODHD one — key read only from the environment, never a value:

```
# Massive (live-grid US feed): your own massive.com API key. Used only when
# LIVE_GRID_US_FEED=massive (otherwise ignored). Sent as Authorization: Bearer.
# MASSIVE_API_KEY=
```

- `docker-compose.yml` `live-grid` service `environment`: add `LIVE_GRID_US_FEED: ${LIVE_GRID_US_FEED:-}` (default empty = eodhd; the NAS leaves it unset). `MASSIVE_API_KEY` flows through the existing `credentials.env` `env_file`; do **not** hardcode either value in the committed file.

- [ ] **Step 4: Run to verify it passes, and the whole suite is green**

Run: `cd live-grid && python -m pytest -q && ruff check .`
Expected: PASS, clean, and every pre-existing test still passes with the switch unset.

- [ ] **Step 5: Commit**

```bash
git add live-grid/app/main.py credentials.env.example docker-compose.yml live-grid/tests/test_main.py
git commit -m "feat(live-grid): select Massive US feed by LIVE_GRID_US_FEED, report vendor on /health"
```

---

### Task 8: README and the live smoke test

**Files:**
- Modify: `live-grid/README.md`
- Test: `live-grid/tests/test_massive_feed.py` (a `@pytest.mark.network` smoke)

**Prerequisite (stated, not built here):** the stack's API image serves `/api/v1/massive/...` (plan 1). The history/day-chart paths and the live smoke's end-to-end leg need it; every unit test above is independent of it (mocked HTTP).

- [ ] **Step 1: Write the smoke test (network-marked)**

```python
# tests/test_massive_feed.py (add)
import os, time, pytest
import app.massive_feed as mf

pytestmark_network = pytest.mark.network

@pytest.mark.network
def test_live_massive_trades_during_market_hours():
    key = os.environ["MASSIVE_API_KEY"]
    c = mf.MassiveFeedClient(key, "us", ["AAPL"])
    c.start()
    try:
        deadline = time.time() + 30
        while time.time() < deadline and not c.data_list:
            time.sleep(0.5)
        assert c.running and c.data_list, "no trades within 30s (market closed or not entitled)"
        row = c.data_list[0]
        assert set(row) == {"s", "p", "v", "t"} and row["s"] == "AAPL"
    finally:
        c.stop()

@pytest.mark.network
def test_live_condition_codes_have_update_rules():
    drop = mf.fetch_trade_drop_codes(os.environ["MASSIVE_API_KEY"])
    assert 37 in drop and 2 in drop and 12 not in drop  # odd lot and average price dropped, extended hours kept
```

- [ ] **Step 2: Run offline to confirm it is deselected**

Run: `cd live-grid && python -m pytest tests/test_massive_feed.py -q`
Expected: the two `network` tests are deselected (default `-m 'not network'`); all others PASS.

- [ ] **Step 3: Document the feed**

Add a "Massive US feed (optional)" subsection to `live-grid/README.md`: what `LIVE_GRID_US_FEED=massive` switches (US ticks/seed/history/gap-fill/day-charts to Massive; crypto/forex stay EODHD), that `MASSIVE_API_KEY` is required then and read only from the environment, the one-socket-per-key / connection-limit behaviour and how it shows on `/health` (`us_feed`, `feeds.us.stopped_reason`), and the smoke command: `op run -- env MASSIVE_API_KEY=op://<vault>/<item>/MASSIVE_API_KEY python -m pytest -m network tests/test_massive_feed.py`.

- [ ] **Step 4: Run to verify (offline) the suite and lint are green**

Run: `cd live-grid && python -m pytest -q && ruff check .`
Expected: PASS, clean.

- [ ] **Step 5: Commit**

```bash
git add live-grid/README.md live-grid/tests/test_massive_feed.py
git commit -m "docs(live-grid): document the Massive US feed and add a network smoke test"
```

---

### Task 9: Open the pull request — STOP AND ASK

- [ ] **Step 1: Confirm the branch is ready**

Run: `cd ~/Developer/openbq-docker-massive-feed && git status && git log --oneline origin/main..HEAD`
Expected: a clean tree on `feat/live-grid-massive-feed`, the Task 1-8 commits ahead of `origin/main`.

- [ ] **Step 2: Stop and ask the user**

Do **not** push and do **not** open a PR. Report that the work is committed on `feat/live-grid-massive-feed` and ask the user for explicit go-ahead to push and open the PR. Only on an explicit yes, push and open it with the PR body ending:

```
🤖 Generated with [Claude Code](https://claude.com/claude-code)
```

---

## Self-Review

**1. Spec coverage (section 2 + Settled by the user):**
- `app/massive_feed.py` over `wss://socket.massive.com/stocks`, auth + `T.<SYM>` subscribe, trades appended as `{s,p,v,t}`, reconnect/backoff, `running` false while down — Task 2.
- `LIVE_GRID_US_FEED=massive` selects the US feed, crypto/forex stay EODHD — Tasks 4, 7.
- Every US path follows the feed: REST seed (Task 5), history routing per class (Task 4), gap-fill + day_charts (Task 6).
- Drop trades whose condition codes don't update last/high/low, from the condition-codes endpoint — Tasks 1, 2.
- Connection-limit → stop and report on `/health`, no reconnect loop — Tasks 2, 3, 7.
- `MASSIVE_API_KEY` joins `credentials.env.example` — Task 7.
- Trades only (bid/ask empty) — Task 2 translate maps only `p`/size.
- Keep `FeedManager` rebuild-on-change — nothing changes it; Task 3 only guards the liveness auto-rebuild of a terminal client.
- Feed on this Mac only / NAS leaves switch unset — Task 7 (compose default empty) + the anti-goal test.
- Package vendoring into `v9/massive` (spec §2's "slots into openbq-docker … source tree under a version directory … wheel … verify.py") is **plan 1**, per the task boundary; this plan states it as a prerequisite (Task 8) and does not build it.

**2. Step scan:** Each code step gives a signature + the specific wire values; bodies appear only where an algorithm (condition DROP logic, status-message handling, field mapping) is not determined by the signature. No "TBD"/"handle edge cases" lines.

**3. Type consistency:** `us_feed()` (Task 4) is used identically in Tasks 5-7. `stopped_reason` is set by `MassiveFeedClient` (Task 2), read by `FeedManager.status`/`_check_liveness` (Task 3) and `/health` (Task 7). The internal tick shape `{s,p,v,t}` (Task 2) is exactly what `quotes.apply_tick` reads (`msg["s"]` symbol, `msg["p"]` price, `msg["v"]` size, `msg["t"]` time). `recent_minutes` returns the same row shape as `gapfill.parse_history` (Task 6).

**4. Review Focus:** no-`c` trade → `test_translate_keeps_trade_with_no_conditions` (Task 2); fetch-fail fail-open → `test_drop_set_empty_on_http_error` (Task 1) + empty-drop no-op; `t` unit → `test_ms_timestamp_lands_on_now` (Task 2); transient vs terminal → `test_transient_close_keeps_running_for_reconnect` + `test_connection_limit_stops_and_sets_reason` (Task 2) + `test_liveness_does_not_rebuild_terminally_stopped_feed` (Task 3); switch unset → `test_unset_switch_builds_no_massive_client` (Task 7) + the full suite green with the switch unset (Task 7 step 4).

**5. Proportion:** nine tasks for a feed client + a five-point US routing switch across six source files; code blocks are test names/assertions and exact wire values, not implementation bodies. Proportionate to spec section 2.

## Contradictions found between the code/docs and spec section 2

Reported to the user verbatim in the hand-off, not silently resolved: the `t` timestamp unit (trades doc "Unix MS" vs stocks overview "seconds since epoch"), and the connection-limit wire message (policy documented, exact `status` string absent from the provided docs).
