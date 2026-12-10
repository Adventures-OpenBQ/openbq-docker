# openbq-massive Package + openbq-docker Slot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the `openbq-massive` OpenBB provider extension (Massive, formerly Polygon.io) as its own repo at `~/Developer/openbq-massive`, covering every ETF Global and Stocks REST endpoint as typed ODP standard fetchers plus basic bars/snapshots/reference for the other asset classes, and vendor it into the `openbq-docker` API image exactly as `openbq-eodhd` is vendored.

**Architecture:** Mirror `openbq-eodhd`'s layout. One async GET helper (`_client.py`) over `openbb_core.provider.utils.helpers.amake_request`, Bearer-header auth, `next_url` pagination. Each Massive endpoint that has an OpenBB standard model is a typed `Fetcher` for that model; endpoints with no standard get a Massive-specific model that still follows ODP naming. A generated mirror router registers every standard-routable fetcher under `/api/v1/massive/...` (and `obb.massive.*`) via the FINRA dual-key pattern. The package is built as a wheel in the Dockerfile's `extensions-build` stage and installed `--no-deps` in the `api` stage, with `verify.py` + tests gating the build.

**Tech Stack:** Python >=3.10, `openbb-core>=2.0.1,<3`, pydantic v2, pandas (bars), pytest. No vendored SDK (Massive has no Python SDK; we call REST directly through openbb-core's async HTTP helpers, so the only runtime dependency is openbb-core + its already-present transitive deps).

**Spec:** `docs/superpowers/specs/2026-12-10-massive-odp-handler-design.md` (moved there by Task 1; original at the scratch path this plan was written from). This plan implements **design section 1 only** (the package + its openbq-docker slot). Sections 2 (live-grid feed) and 3 (Arts Charts) are separate plans — see the closing note.

## Global Constraints

- **API key handling.** The key is read ONLY from `MASSIVE_API_KEY` (OpenBB credential `massive_api_key`), sent ONLY as an `Authorization: Bearer <key>` header, NEVER in a URL, query string, log line, committed file, fixture, or chat. No step may print or write the value.
- **Live tests under 1Password.** The `network` suite runs under `op run` with `MASSIVE_API_KEY=op://<vault>/<item>/MASSIVE_API_KEY`; no step echoes or persists the value.
- **Entitlements.** The key is entitled to Stocks (all REST) and ETF Global constituents/fund-flows/profiles/taxonomies. It returns 403 on: ETF Global analytics, options snapshot, indices bars + snapshot, crypto trades, forex quotes. Live tests for those routes MUST assert data OR the entitlement (403-class) error — never skip silently. Crypto/forex previous-day bars are entitled (200).
- **GitHub: the new repo only.** The user approved creating `Adventures-OpenBQ/openbq-massive` as a PUBLIC repo and pushing `main` to it when the package is ready (2026-12-10). That approval covers nothing else: no pull request against `openbq-docker` and no push to any other repository without asking.
- **License.** Apache-2.0, same copyright header as openbq-eodhd on every source file:
  ```
  # Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
  # SPDX-License-Identifier: Apache-2.0
  ```
  Do NOT copy code from OpenBB's old AGPL-era polygon provider. Write fresh code from the Massive docs and the standard models.
- **Minimum code, nothing speculative.** No abstractions, options, or endpoints beyond what the spec's goals name. Non-goals (flat files, WebSockets, options analytics/exposure, non-stock technical indicators/tick history, BDOBB dashboards, kdb/TemporalDB, PyPI/GHCR publishing) stay out.
- **Build output stays inside the checkout** (`~/Developer/openbq-massive`, the vendoring worktree), never under `/tmp` or `$TMPDIR`.
- **Provider names.** Both entry points (`openbb_provider_extension`, `openbb_core_extension`) are named `massive`; credential field `massive_api_key` (env `MASSIVE_API_KEY`).
- **Symbols are bare** as in live-grid (`AAPL`, `BTC-USD`, `EURUSD`, `^GSPC`); fetchers add Massive's `X:`/`C:`/`I:` prefixes. `^`-prefixed symbols on the equity route map to `I:`.

## Review Focus

- **Non-entitled route returns a bare 500 instead of a 403-class error.** A user calling an options/indices/crypto-trades/forex-quotes route on an entitled-elsewhere key expects Massive's "not entitled" message surfaced as `UnauthorizedError`, not a stack trace. Pinned in Task 2 (client) and re-asserted in the live suite (Task 14).
- **API key leaks into a URL or log.** A reasonable user expects the key only in the `Authorization` header. Task 2's test asserts the key is absent from the request URL/params and present only in the header.
- **`next_url` pagination overruns or ignores the caller's `limit`.** A user asking for N rows expects the client to stop at N, not to walk every page. Pinned in Task 2.
- **A daily bar shifts by a day when the provider changes.** Equity/ETF/index daily+ bars must be stamped with the New York session date; crypto/forex with the UTC date — so an Arts Charts series does not jump when switching from eodhd to massive. Pinned in Task 3.
- **A `^`/crypto/forex symbol is sent to Massive unprefixed and 404s.** `^GSPC`→`I:GSPC`, `BTC-USD`→`X:BTC-USD`, `EURUSD`→`C:EURUSD`. Pinned in Task 3 (bars) and Task 5 (reference).

---

### Task 1: Repository bootstrap + package skeleton

**Files:**
- Create repo root: `~/Developer/openbq-massive/` (new git repo, `git init`, branch `main`)
- Move into it: `docs/superpowers/2026-12-10-massive-odp-handler-design.md` (the spec) and `docs/superpowers/2026-12-10-openbq-massive-package-plan.md` (this plan)
- Create: `pyproject.toml`, `LICENSE` (Apache-2.0 full text), `NOTICE`, `README.md`, `.gitignore`, `.env.example`
- Create: `openbq_massive/__init__.py`, `openbq_massive/py.typed`, `openbq_massive/models/__init__.py`
- Create: `tests/__init__.py`, `tests/conftest.py`
- Test: `tests/test_provider_registration.py`

**Interfaces:**
- Produces: `openbq_massive.massive_provider` (`openbb_core.provider.abstract.provider.Provider`, `name="massive"`, `credentials=["api_key"]`, `fetcher_dict` filled incrementally by later tasks). `pyproject.toml` entry points `openbb_provider_extension.massive = "openbq_massive:massive_provider"` and `openbb_core_extension.massive = "openbq_massive.massive_router:router"` (router added in Task 12).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_provider_registration.py
def test_provider_identity():
    from openbq_massive import massive_provider
    assert massive_provider.name == "massive"
    # credentials=["api_key"] becomes the field massive_api_key
    assert "api_key" in massive_provider.credentials

def test_entry_points_declared():
    import tomllib, pathlib
    cfg = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
    eps = cfg["project"]["entry-points"]
    assert eps["openbb_provider_extension"]["massive"] == "openbq_massive:massive_provider"
    assert eps["openbb_core_extension"]["massive"] == "openbq_massive.massive_router:router"
```

- [ ] **Step 2: Run test to verify it fails** — `pytest tests/test_provider_registration.py -v` → FAIL (module/pyproject missing).

- [ ] **Step 3: Write the skeleton.** `pyproject.toml` modeled on `openbq-eodhd/pyproject.toml`: `name = "openbq-massive"`, `version = "0.1.0"`, `requires-python = ">=3.10"`, `license = {text="Apache-2.0"}`, `dependencies = ["openbb-core>=2.0.1,<3", "pandas>=2.1.0"]`, both entry points named `massive`, `[tool.setuptools.packages.find] include=["openbq_massive*"]`, ruff config copied, `package-data` for `assets/*.json` (apps.json added later only if needed — omit for now, YAGNI). `__init__.py` builds `massive_provider = Provider(name="massive", website="https://massive.com", description=<one paragraph>, credentials=["api_key"], fetcher_dict={}, repr_name="Massive")`. Leave the `fetcher_dict` empty here; later tasks add imports + keys. `massive_router` import is NOT referenced from `__init__` (the entry point loads it directly), so the empty `fetcher_dict` still imports clean.

- [ ] **Step 4: Install and run** — `cd ~/Developer/openbq-massive && pip install -e . && pytest tests/test_provider_registration.py -v` → PASS.

- [ ] **Step 5: Commit**
```bash
git add -A && git commit -m "feat: openbq-massive package skeleton and provider registration"
```

---

### Task 2: Async REST client (`_client.py`)

**Files:**
- Create: `openbq_massive/models/_client.py`
- Test: `tests/test_client.py`

**Interfaces:**
- Produces:
  - `get_api_key(credentials: dict[str, str] | None) -> str` — reads `massive_api_key`, raises `UnauthorizedError("Missing Massive credential. Set MASSIVE_API_KEY.")` when absent.
  - `async def massive_get(credentials, path: str, params: dict | None = None, *, limit: int | None = None, results_key: str = "results") -> list[dict]` — GET `https://api.massive.com{path}`, `Authorization: Bearer` header, drops `None` params, follows `next_url` until `limit` rows (or no `next_url`), returns the concatenated `results` list. Maps HTTP 401/402/403 → `UnauthorizedError` (message includes Massive's `error`/`message` body text and the path), 429 → `OpenBBError` ("Massive rate limit"), other non-2xx → `OpenBBError`. Empty results raise `EmptyDataError`.
- Consumes: `openbb_core.provider.utils.helpers.amake_request` (or `get_async_requests_session`), `openbb_core.provider.utils.errors.{UnauthorizedError, EmptyDataError}`, `openbb_core.app.model.abstract.error.OpenBBError`.

- [ ] **Step 1: Write the failing tests** (mock the HTTP layer; patch `amake_request` in `_client`):

```python
def test_key_only_in_header_never_in_url():
    captured = {}
    async def fake(url, **kw):
        captured["url"] = url; captured["headers"] = kw.get("headers", {})
        return {"results": [{"x": 1}], "status": "OK"}
    rows = run_async(massive_get, {"massive_api_key": "PLACEHOLDER"}, "/v3/reference/tickers",
                     {"market": "stocks"}, patch_request=fake)  # see conftest patch helper
    assert "SECRET" not in captured["url"]
    assert captured["headers"]["Authorization"] == "Bearer SECRET"
    assert rows == [{"x": 1}]

def test_pagination_stops_at_limit():
    # page 1 has next_url, page 2 would too; limit=3 must stop after 3 rows / not fetch page 3
    ...
    assert len(rows) == 3

def test_403_maps_to_unauthorized_with_message():
    # a 403 body {"error":"NOT_ENTITLED ..."} must raise UnauthorizedError carrying that text
    with pytest.raises(UnauthorizedError) as e:
        run_async(massive_get, creds, "/v3/snapshot/indices", ...)
    assert "NOT_ENTITLED" in str(e.value)

def test_missing_key_raises_unauthorized():
    with pytest.raises(UnauthorizedError):
        run_async(massive_get, {}, "/v3/reference/tickers", {})

def test_empty_results_raises_empty_data():
    with pytest.raises(EmptyDataError):
        run_async(massive_get, creds, "/v3/reference/tickers", {}, response={"results": [], "status": "OK"})
```

- [ ] **Step 2: Run tests to verify they fail** — `pytest tests/test_client.py -v` → FAIL.

- [ ] **Step 3: Implement `_client.py`.** Build the URL as `https://api.massive.com` + path, headers `{"Authorization": f"Bearer {key}"}`, params with `None` dropped. Loop: request, collect `body[results_key]`, if `limit` reached slice and stop, else follow `body.get("next_url")` (which already carries its own cursor — pass the header again, strip any `apiKey` query param Massive may append to `next_url` so the key stays header-only). Error mapping keyed on the response status code. Add `tests/conftest.py` with `run_async` (copy from eodhd conftest) and a `massive_credentials` fixture `{"massive_api_key": "PLACEHOLDER"}` plus a patch helper for the HTTP layer.

- [ ] **Step 4: Run tests** → PASS.

- [ ] **Step 5: Commit** — `feat: async Massive REST client with bearer auth, pagination, error mapping`.

---

### Task 3: Bars family (historical OHLCV)

**Files:**
- Create: `openbq_massive/models/_bars.py` (shared aggregates helper), `openbq_massive/models/equity_historical.py`, `crypto_historical.py`, `currency_historical.py`, `index_historical.py`, `futures_historical.py`, `aggregates_extra.py` (previous-day bar + daily summaries, Massive-specific)
- Test: `tests/test_bars.py`

**Interfaces:**
- Consumes: `massive_get` (Task 2).
- Produces: fetchers `MassiveEquityHistoricalFetcher` (also serves `EtfHistorical`), `MassiveCryptoHistoricalFetcher`, `MassiveCurrencyHistoricalFetcher`, `MassiveIndexHistoricalFetcher`, `MassiveFuturesHistoricalFetcher`; helper `aggs_bars(credentials, ticker, interval, start, end, limit) -> list[dict]` and `interval_to_mult_timespan(interval) -> tuple[int, str]`. Plus Massive-specific `MassivePreviousDayBar`, `MassiveDailyMarketSummary`, `MassiveDailyTickerSummary` fetchers (one each, taking a `market` query param so a single model serves every class; no ODP standard exists for these).

**Decisions:**
- All classes except futures use `GET /v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` (docs: `rest/stocks/aggregates/custom-bars.md`; identical for crypto/forex/indices/options). Interval map: `1m→(1,"minute")`, `5m→(5,"minute")`, `1h→(1,"hour")`, `1d→(1,"day")`, `1W→(1,"week")`, `1M→(1,"month")`. Response rows use `t` (ms epoch), `o/h/l/c/v` (and `vw`, `n`).
- **Futures bars use a different endpoint:** `GET /futures/v1/aggs/{ticker}` (docs: `rest/futures/aggregates.md`) — a flat aggregates endpoint, NOT the `/v2/aggs/.../range/...` shape. `MassiveFuturesHistoricalFetcher` builds its own request; it does not go through `aggs_bars`.
- **Symbol prefixing** (`_qualify` per class): equity/etf → bare, but a leading `^` → `I:` (indices share the equity route in live-grid/Arts Charts); crypto `BTC-USD` → `X:BTCUSD` (strip the dash per Massive's crypto ticker form — confirm exact form in `rest/crypto/aggregates/custom-bars.md`); forex `EURUSD` → `C:EURUSD`; index `^GSPC` → `I:GSPC`.
- **Date stamping:** daily+ bars for equity/etf/index are stamped with the New York session date (convert `t` from ms-epoch to `America/New_York`, take `.date()`); crypto/forex daily+ bars use the UTC date; intraday bars stay tz-aware UTC datetimes. `adjusted=true` query param for split-adjusted equity/etf closes.
- Standard models: `EquityHistoricalData/QueryParams`, `EtfHistoricalData`, `CryptoHistoricalData`, `CurrencyHistoricalData`, `IndexHistoricalData`, `FuturesHistoricalData` (openbb_core standard_models; `FuturesHistorical` adds optional `expiration`).
- **Previous-day bar + daily summaries (Massive-specific, Goal 2).** `MassivePreviousDayBar` → `/v2/aggs/ticker/{t}/prev` (stocks, options, indices, forex, crypto — NOT futures); `MassiveDailyMarketSummary` → `/v2/aggs/grouped/locale/{locale}/market/{market}/{date}` (stocks, forex, crypto only); `MassiveDailyTickerSummary` → `/v1/open-close/{t}/{date}` (stocks, crypto, indices, options — NOT forex). These applicability limits come from the spec's Goal-2 narrowing and the docs listing (futures has neither; forex has no ticker summary; indices/options have no market summary) — the fetchers accept a `market` param and reject an out-of-range class with a clear error rather than calling a 404 endpoint.

- [ ] **Step 1: Write failing tests** against mocked `massive_get` returning a two-row aggregates payload:

```python
def test_equity_daily_bar_stamped_ny_session_date():
    # t = ms epoch for 2024-01-02 21:00 UTC (NY close) -> date must be 2024-01-02
    rows = extract_and_transform(MassiveEquityHistoricalFetcher, "AAPL", "1d", payload)
    assert rows[0].date.isoformat() == "2024-01-02"

def test_caret_symbol_prefixed_index_on_equity_route():
    captured = capture_ticker(MassiveEquityHistoricalFetcher, "^GSPC")
    assert captured == "I:GSPC"

def test_crypto_and_forex_prefixes():
    assert capture_ticker(MassiveCryptoHistoricalFetcher, "BTC-USD").startswith("X:")
    assert capture_ticker(MassiveCurrencyHistoricalFetcher, "EURUSD") == "C:EURUSD"

def test_crypto_daily_bar_uses_utc_date():
    ...

def test_futures_uses_flat_aggs_path():
    path = capture_path(MassiveFuturesHistoricalFetcher, "ESZ4")
    assert path.startswith("/futures/v1/aggs/")

def test_interval_mapping():
    assert interval_to_mult_timespan("5m") == (5, "minute")
    assert interval_to_mult_timespan("1W") == (1, "week")

def test_previous_day_bar_path():
    assert capture_path(MassivePreviousDayBar, "AAPL").endswith("/prev")

def test_daily_ticker_summary_rejects_forex():
    with pytest.raises(OpenBBError):
        extract(MassiveDailyTickerSummary, symbol="EURUSD", market="fx")
```

- [ ] **Step 2: Run tests to verify they fail** → FAIL.
- [ ] **Step 3: Implement `_bars.py` + the five historical fetchers + the three aggregate-extra fetchers.** Each historical fetcher: `transform_query` defaults a 1-year window (copy eodhd's relativedelta default), `__json_schema_extra__` interval choices; `aextract_data` qualifies the symbol and calls `aggs_bars` (or the futures path); `transform_data` maps `o/h/l/c/v/t` to standard fields with the date rule above. The three aggregate-extra fetchers reuse `aggs_bars`'s row-mapping and reject an out-of-range `market`. Register the five historical keys + `EtfHistorical`→equity fetcher + `MassivePreviousDayBar`/`MassiveDailyMarketSummary`/`MassiveDailyTickerSummary` in `__init__.py` `fetcher_dict`.
- [ ] **Step 4: Run tests** → PASS.
- [ ] **Step 5: Commit** — `feat: bars fetchers for equity/etf/crypto/forex/index/futures`.

---

### Task 4: Snapshots, quotes & trades family

**Files:**
- Create: `openbq_massive/models/quote.py`, `snapshots.py`, `movers.py`, `nbbo.py`, `trades.py`
- Test: `tests/test_snapshots.py`

**Interfaces:** Produces `MassiveEquityQuoteFetcher`, `MassiveMarketSnapshotsFetcher`, `MassiveMarketMoversFetcher`, `MassiveEquityNBBOFetcher`, `MassiveTradesFetcher`, `MassiveLastTradeFetcher`.

**Fetcher → standard model → Massive endpoint (paths from docs):**
| Fetcher | Std model | Endpoint |
|---|---|---|
| EquityQuote | `EquityQuote` | `/v2/last/nbbo/{t}` (last-quote) + `/v2/snapshot/locale/us/markets/stocks/tickers/{t}` (single-ticker-snapshot) for OHLC/prev-close/change |
| MarketSnapshots | `MarketSnapshots` | `/v2/snapshot/locale/us/markets/stocks/tickers` (full-market-snapshot) |
| MarketMovers | `MarketMovers` | `/v2/snapshot/locale/us/markets/stocks/{direction}` (top-market-movers; `direction` ∈ gainers/losers from a query param) |
| EquityNBBO | `EquityNBBO` | `/v3/quotes/{t}` (quotes) |
| Trades / LastTrade (Massive-specific) | none | `/v3/trades/{t}`, `/v2/last/trade/{t}` |
| CryptoSnapshot (Massive-specific) | none | `/v2/snapshot/locale/global/markets/crypto/tickers` (Goal 2 crypto snapshot; no ODP `CryptoSnapshots` model exists) |

**Decisions:** `MarketMovers` standard fields `symbol, name, price, change, change_percent` are all required and present in Massive's movers payload. `MarketSnapshots` optional OHLC/prev_close/change map from the snapshot `day`/`prevDay`/`lastTrade` blocks. Trades/LastTrade/CryptoSnapshot have no ODP standard → Massive-specific Data classes using ODP naming (`symbol, price, size, timestamp, conditions, exchange`). (Forex and index snapshots are covered by Task 5's `CurrencySnapshots`/`IndexSnapshots`.)

- [ ] **Step 1: Write failing tests** — one per fetcher asserting the standard (or Massive-specific) fields populate from a recorded-shape payload; `MarketMovers` asserts `change_percent` present; EquityQuote asserts `last_price` + `prev_close` filled from the two merged calls.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement the fetchers**; register `EquityQuote, MarketSnapshots, MarketMovers, EquityNBBO` + the Massive-specific keys (`MassiveTrades`, `MassiveLastTrade`, `MassiveCryptoSnapshot`) in `fetcher_dict`.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: snapshot, movers, NBBO, quote and trade fetchers`.

---

### Task 5: Reference family (tickers, search, pairs, indices, market operations)

**Files:**
- Create: `openbq_massive/models/reference.py` (EquityInfo/Search/Peers, ticker-types, ticker-events), `currency.py` (CurrencyPairs, CurrencySnapshots), `index.py` (AvailableIndices, IndexSearch, IndexSnapshots), `crypto_search.py`, `market_operations.py` (market-status, holidays, exchanges, condition-codes)
- Test: `tests/test_reference.py`

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint |
|---|---|---|
| EquityInfo | `EquityInfo` | `/v3/reference/tickers/{ticker}` |
| EquitySearch | `EquitySearch` | `/v3/reference/tickers?market=stocks` |
| EquityPeers | `EquityPeers` | `/v1/related-companies/{ticker}` |
| CurrencyPairs | `CurrencyPairs` | `/v3/reference/tickers?market=fx` |
| CurrencySnapshots | `CurrencySnapshots` | `/v2/snapshot/locale/global/markets/forex/tickers` |
| CryptoSearch | `CryptoSearch` | `/v3/reference/tickers?market=crypto` |
| AvailableIndices | `AvailableIndices` | `/v3/reference/tickers?market=indices` |
| IndexSearch | `IndexSearch` | `/v3/reference/tickers?market=indices` (same endpoint, search semantics) |
| IndexSnapshots | `IndexSnapshots` | `/v3/snapshot/indices` (403 for this key) |
| Massive-specific: ticker-types, ticker-events, market-status, market-holidays, exchanges, condition-codes | none | `/v3/reference/tickers/types`, `/vX/reference/tickers/{id}/events`, `/v1/marketstatus/now`, `/v1/marketstatus/upcoming`, `/v3/reference/exchanges`, `/v3/reference/conditions` |

**Decisions:** `CurrencySnapshots` requires `base_currency`, `counter_currency`, `last_rate` — split Massive's `C:EURUSD`-style ticker into base/counter and map `lastTrade.p`/`day.c` to `last_rate`. `AvailableIndices` and `IndexSearch` share the `market=indices` tickers endpoint (a different fetcher class each, same request). Strip/add the `X:`/`C:`/`I:` prefix on input and output consistently with Task 3.

- [ ] **Step 1: Write failing tests** — EquityInfo fills `symbol`+`name`; EquityPeers returns a peers list; CurrencyPairs/CryptoSearch/AvailableIndices return non-empty symbol lists; CurrencySnapshots splits a pair into base/counter; a Massive-specific market-status fetcher returns the standard-named fields.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register the standard keys + the six Massive-specific keys.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: reference, search, index and market-operations fetchers`.

---

### Task 6: Fundamentals family

**Files:**
- Create: `openbq_massive/models/fundamental.py` (income/balance/cash), `metrics.py` (ratios), `ownership_stats.py` (short-interest, short-volume, float)
- Test: `tests/test_fundamental.py`

**Fetcher → standard model → endpoint (confirm exact path per doc):**
| Fetcher | Std model | Endpoint |
|---|---|---|
| IncomeStatement | `IncomeStatement` | `/v1/income-statements` |
| BalanceSheet | `BalanceSheet` | `/stocks/financials/v1/balance-sheets` |
| CashFlowStatement | `CashFlowStatement` | `/stocks/financials/v1/cash-flow-statements` |
| FinancialRatios | `FinancialRatios` | `/v1/ratios` |
| ShortVolume | `ShortVolume` | `/v1/short-volume` |
| ShareStatistics | `ShareStatistics` | `/stocks/vX/float` (maps `free_float`→`free_float`/`float_shares`, `ticker`→`symbol`, `effective_date`→`date`; `outstanding_shares` stays null) |
| **MassiveShortInterest (Massive-specific)** | none — see note | `/v1/short-interest` |

**CONTRADICTION — do NOT map short-interest to `EquityShortInterest`.** `ShortInterestData` (standard_models/equity_short_interest.py) makes `issue_name`, `market_class`, `previous_short_position`, `change`, `change_pct` all **required** (no `| None`), but Massive `/v1/short-interest` returns only `avg_daily_volume`, `days_to_cover`, `settlement_date`, `short_interest`, `ticker`. Five required fields have no source, so `model_validate` would raise. Implement a **Massive-specific** `MassiveShortInterest` Data class (`symbol, settlement_date, short_interest, avg_daily_volume, days_to_cover`) instead. This diverges from the spec's mapping row (which lists `EquityShortInterest`); flag it at review.

- [ ] **Step 1: Write failing tests** — income/balance/cash/ratios populate representative standard fields from recorded payloads; `ShareStatistics` fills `free_float` from Massive `free_float`; `MassiveShortInterest` validates from the 5-field payload AND a test asserts the standard `EquityShortInterest` model is NOT in `fetcher_dict` (documents the deliberate divergence).
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register `IncomeStatement, BalanceSheet, CashFlowStatement, FinancialRatios, ShortVolume, ShareStatistics, MassiveShortInterest`.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: fundamentals, ratios, float and short-volume fetchers (+ Massive-specific short interest)`.

---

### Task 7: Corporate actions family

**Files:**
- Create: `openbq_massive/models/corporate_actions.py` (dividends, splits), `calendar.py` (calendar dividend/splits/ipo)
- Test: `tests/test_corporate_actions.py`

(ticker-events and ticker-types live in Task 5's `reference.py`, not here.)

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint |
|---|---|---|
| HistoricalDividends | `HistoricalDividends` | `/stocks/v1/dividends` (or `/v3/reference/dividends` — pick per doc) |
| CalendarDividend | `CalendarDividend` | same dividends endpoint, future-dated rows |
| HistoricalSplits | `HistoricalSplits` | `/stocks/v1/splits` / `/v3/reference/splits` |
| CalendarSplits | `CalendarSplits` | same splits endpoint, future-dated rows |
| CalendarIpo | `CalendarIpo` | `/vX/reference/ipos` |
| MassiveReferenceDividends / MassiveReferenceSplits (Massive-specific, if the `/v3/reference/*` variant carries extra fields) | none | `/v3/reference/dividends`, `/v3/reference/splits` |

**Decisions:** One dividends endpoint feeds both `HistoricalDividends` (ex-date in the past) and `CalendarDividend` (declared/pay dates in the future), split by date filter — same pattern for splits. Only add the Massive-specific reference variants if the two endpoints genuinely differ; otherwise drop them (YAGNI).

- [ ] **Step 1: Write failing tests** — HistoricalDividends fills `ex_dividend_date`+`amount`; HistoricalSplits fills the split ratio fields; CalendarIpo fills `symbol`+`ipo_date`.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register the standard keys (+ any Massive-specific variant actually needed).
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: dividends, splits and IPO calendar fetchers`.

---

### Task 8: News & filings family

**Files:**
- Create: `openbq_massive/models/news.py` (CompanyNews), `filings.py` (CompanyFilings, Form13FHR), `insider.py` (InsiderTrading), `filings_text.py` (Massive-specific: 10-K sections, 8-K text/disclosures, risk factors/categories, form-3, insider-holdings, disclosure-categories)
- Test: `tests/test_filings.py`

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint |
|---|---|---|
| CompanyNews | `CompanyNews` | `/v2/reference/news` |
| CompanyFilings | `CompanyFilings` | `/stocks/filings/vX/index` |
| InsiderTrading | `InsiderTrading` | `/stocks/filings/vX/form-4` + `/stocks/insiders/vX/activity` |
| Form13FHR | `Form13FHR` | `/stocks/filings/vX/13-F` |
| Massive-specific | none | `/stocks/filings/10-K/vX/sections`, `/stocks/filings/8-K/vX/text`, `/stocks/filings/8-K/vX/disclosures`, `/stocks/filings/vX/risk-factors`, `/stocks/taxonomies/vX/risk-factors`, `/stocks/taxonomies/vX/disclosures`, `/stocks/filings/vX/form-3`, `/stocks/insiders/vX/holdings` |

**Note on Form13FHR (fillable, with one derived field):** Massive's 13-F is holdings-level (`cusip, issuer_name, market_value, shares_or_principal_amount, shares_or_principal_type, voting_authority_*, put_call, period`). Map `period→period_ending`, `issuer_name→issuer`, `market_value→value`, `shares_or_principal_amount→principal_amount`, `shares_or_principal_type→security_type` (`SH`/`PRN`), `put_call→option_type`. The standard model's required `asset_class` has no direct Massive field — derive a constant (`"EQ"`) or map from `shares_or_principal_type`; call this out at review.

- [ ] **Step 1: Write failing tests** — CompanyNews fills `date/title/url`; CompanyFilings fills filing metadata; InsiderTrading fills `symbol/transaction_date`; Form13FHR fills `cusip/issuer/value/principal_amount` from the holdings payload.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** the four standard fetchers + the eight Massive-specific ones (ODP naming); register all.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: news, filings, 13-F, insider and SEC-text fetchers`.

---

### Task 9: ETF Global family

**Files:**
- Create: `openbq_massive/models/etf.py` (EtfHoldings, EtfInfo, EtfSearch), `etf_global.py` (Massive-specific: fund-flows, analytics, taxonomies)
- Test: `tests/test_etf.py`

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint | Entitlement |
|---|---|---|---|
| EtfHoldings | `EtfHoldings` | `/etf-global/v1/constituents` | 200 |
| EtfInfo | `EtfInfo` | `/etf-global/v1/profiles` | 200 |
| EtfSearch | `EtfSearch` | `/etf-global/v1/profiles` | 200 |
| MassiveEtfFundFlows | none | `/etf-global/v1/fund-flows` | 200 |
| MassiveEtfAnalytics | none | `/etf-global/v1/analytics` | **403 (not entitled)** |
| MassiveEtfTaxonomies | none | `/etf-global/v1/taxonomies` | 200 |

- [ ] **Step 1: Write failing tests** — EtfHoldings fills `symbol/weight`; EtfInfo fills `name/inception_date`; the three Massive-specific fetchers validate from recorded shapes.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register the three standard keys + three Massive-specific keys.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: ETF Global constituents, profiles, fund-flows, analytics, taxonomies`.

---

### Task 10: Options family (basic)

**Files:**
- Create: `openbq_massive/models/options.py` (OptionsChains, OptionsUnusual, OptionsSnapshots)
- Test: `tests/test_options.py`

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint | Entitlement |
|---|---|---|---|
| OptionsChains | `OptionsChains` | `/v3/snapshot/options/{underlyingAsset}` | **403** |
| OptionsUnusual | `OptionsUnusual` | `/options/v1/unusual-trades` | 200 (stocks plan) |
| OptionsSnapshots | `OptionsSnapshots` | `/v3/reference/options/contracts` (+ `/{options_ticker}` overview) | 200 |

**Note on OptionsSnapshots (semantic mismatch, not a hard block):** the contracts reference endpoint returns contract metadata (`ticker, strike_price, contract_type, expiration_date, underlying_ticker`), which fills the standard model's *required* list fields (`contract_symbol, strike, option_type, expiration, underlying_symbol`), but all *price* fields (`volume, open_interest, last_price, open/high/low/close`) are Optional and will be null — this is reference data, not a live snapshot. Acceptable (fields are Optional); flag at review that the route carries no prices. Options bars/prev-day are covered by Task 3's `/v2/aggs/...` helper and need no new code here.

- [ ] **Step 1: Write failing tests** — OptionsUnusual fills `contract_symbol`; OptionsSnapshots fills the five required list fields from a contracts payload with null prices; OptionsChains validates from a recorded chain-snapshot shape.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register the three keys.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: options chain, unusual-trades and contract-snapshot fetchers`.

---

### Task 11: Futures reference + cross-asset specifics + technical indicators

**Files:**
- Create: `openbq_massive/models/futures.py` (FuturesInstruments, FuturesInfo, + Massive-specific contracts/schedules/snapshot/trades/quotes/market-ops), `conversion.py` (forex currency-conversion, crypto last-trade — Massive-specific), `technical.py` (SMA/EMA/RSI/MACD — Massive-specific, stocks only)
- Test: `tests/test_futures.py`, `tests/test_technical.py`

**Fetcher → standard model → endpoint:**
| Fetcher | Std model | Endpoint |
|---|---|---|
| FuturesInstruments | `FuturesInstruments` | `/futures/v1/products` |
| FuturesInfo | `FuturesInfo` | `/futures/v1/contracts` |
| Massive-specific futures | none | `/futures/v1/schedules`, `/futures/v1/snapshot`, `/futures/v1/trades/{t}`, `/futures/v1/quotes/{t}`, `/futures/v1/market-status`, `/futures/v1/exchanges` |
| Massive-specific cross-asset | none | `/v1/conversion/{from}/{to}` (forex), `/v1/last/crypto/{from}/{to}` (crypto last-trade), `/v1/last_quote/currencies/{from}/{to}` (forex last-quote, 403) |
| Massive-specific technical | none | `/v1/indicators/{sma,ema,rsi,macd}/{stockTicker}` |

**Decision — resolves the spec's "Left to the builder: exact futures paths" item:** the real futures base is `/futures/v1/...` (NOT `/v2/aggs/...`); all nine paths confirmed from `docs/rest/futures/*.md`. Technical indicators are **stocks only** (non-goal: TI for other classes), and are Massive-specific Data classes (`date`, `value`; MACD adds `signal`, `histogram`).

- [ ] **Step 1: Write failing tests** — FuturesInstruments fills from `/products`; FuturesInfo fills `symbol` from `/contracts`; a futures path test asserts `/futures/v1/` prefix; SMA fetcher fills `date`+`value`; MACD fills `signal`+`histogram`.
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement**; register the two futures standard keys + the Massive-specific futures/cross-asset/technical keys.
- [ ] **Step 4: Run → PASS.**
- [ ] **Step 5: Commit** — `feat: futures, currency-conversion and stock technical-indicator fetchers`.

---

### Task 12: Mirror router + dual-registration + coverage/field gates

**Files:**
- Create: `openbq_massive/massive_router.py`
- Modify: `openbq_massive/__init__.py` (append the `Massive<Std>` alias loop after `fetcher_dict` is fully populated)
- Test: `tests/test_massive_router.py`, `tests/test_standard_fields.py`, `tests/test_endpoint_coverage.py`

**Interfaces:**
- Consumes: the fully populated `massive_provider.fetcher_dict` from Tasks 3–11.
- Produces: `router` (`openbb_core.app.router.Router`) with one generated mirror command per standard-routable key at its standard path under the `massive` prefix, model `Massive<Std>`; and the `__init__` alias loop `fetcher_dict[f"Massive{k}"] = fetcher_dict[k]` for every key.

**Decisions:** Copy `eodhd_router.py`'s generated-mirror machinery verbatim in shape (static `MIRRORS` table mapping standard model → `(path, subCategory)`, `_register_mirror`, the closure-free `mirror` body, per-path `__name__`). Do NOT call `CommandMap()` at import time (re-enters the lru_cached loader — see the eodhd module docstring). `MIRRORS` rows reuse the eodhd standard paths for the shared standard models (equity/etf/crypto/currency/index price/historical, quote, profile, search, fundamentals, ownership, calendars, news, etc.); Massive-specific keys (`MassiveTrades`, `MassiveShortInterest`, technical, etc.) have NO `MIRRORS` row and so no mirror route, matching the eodhd `EquityTicks` precedent. No `apps.json` (BDOBB dashboards are a non-goal) — so omit the `/apps.json` route and its test.

- [ ] **Step 1: Write failing tests** (adapt `openbq-eodhd/tests/test_eodhd_router.py`, dropping the apps.json test):
  - `test_mirror_is_same_fetcher` / `test_mirror_route_present` / `test_mirror_path_binds_its_own_model` / `test_no_extra_mirror_routes` / `test_mirror_schema_offers_only_massive_with_unique_operation_ids` — parametrized over the loaded `CommandMap` standard paths.
  - `test_standard_routes_are_loaded` — asserts ROUTABLE is non-empty (needs the standard extensions installed).
  - `tests/test_standard_fields.py::test_each_standard_fetcher_returns_model_fields` — for every standard-model key, the fetcher's Data class is a subclass of the standard Data model (so it carries the standard field set). **(Review Focus — standard-field coverage gate.)**
  - `tests/test_endpoint_coverage.py::test_every_docs_endpoint_is_covered` — load the Massive docs index (`llms.txt`) / the `docs/` list, derive the set of in-scope REST endpoints (stocks + ETF Global + the basic cross-asset set named in Goal 2), and assert each has a fetcher (standard or Massive-specific). A newly-added or missing endpoint fails here. **(Review Focus — docs coverage gate.)**
- [ ] **Step 2: Run → FAIL.**
- [ ] **Step 3: Implement** `massive_router.py` + the `__init__` alias loop.
- [ ] **Step 4: Run** the three test files (with `openbb[routers]==<matching>` installed so the CommandMap is populated) → PASS.
- [ ] **Step 5: Commit** — `feat: generated obb.massive.* mirror router + coverage and field gates`.

---

### Task 13: README, smoke script, full offline suite green

**Files:**
- Create/update: `README.md` (endpoints table, credential, entitlements note), `scripts/smoke.py` (one offline import + provider-loads check, mirroring `openbq-eodhd/scripts/smoke.py`), `.env.example` (`MASSIVE_API_KEY=`)
- Test: run the whole `tests/` suite offline.

- [ ] **Step 1:** Write `README.md` + `scripts/smoke.py` (no network; asserts `massive_provider` loads and N fetchers registered).
- [ ] **Step 2:** `pytest tests/ -v` → all PASS offline (mocked HTTP only).
- [ ] **Step 3:** `ruff check .` clean.
- [ ] **Step 4: Commit** — `docs: README, offline smoke script and env example`.

---

### Task 14: Network (live) suite

**Files:**
- Create: `tests/test_network.py` (marked `@pytest.mark.network`, skipped unless `MASSIVE_API_KEY` is set)
- Modify: `pyproject.toml` (`[tool.pytest.ini_options] markers = ["network: hits the live Massive API"]`)

**Decisions:** One parametrized test per registered route; each calls the route once and asserts EITHER non-empty data OR a 403-class `UnauthorizedError` carrying Massive's entitlement message. Routes known-403 for this key (ETF Global analytics, options chain snapshot, indices bars+snapshot, crypto trades, forex quotes/last-quote) assert the entitlement error specifically; all others assert data. **No test prints or writes the key.** Run command documented in README: `op run --env-file=... -- pytest tests/test_network.py -m network -v` with `MASSIVE_API_KEY=op://<vault>/<item>/MASSIVE_API_KEY`.

- [ ] **Step 1:** Write the parametrized live test + the entitlement-error assertions. **(Review Focus — entitlement 403 surfaces as a 403-class error, exercised live.)**
- [ ] **Step 2:** Run under `op run` (user runs this, or the implementer if the key is available in the environment) → data-or-entitlement for every route.
- [ ] **Step 3: Commit** — `test: live network suite asserting data or entitlement error per route`.

---

### Task 15: Create the public GitHub repo + push

**Approved by the user 2026-12-10: public, like `openbq-eodhd`.**

- [ ] **Step 1: Pre-publication check.** `git grep -nI -i -E 'apiKey=|Bearer [A-Za-z0-9_-]{16,}' $(git rev-list --all)` prints nothing, no `.env` file is tracked, and no fixture under `tests/` holds a 20+ character token-shaped value from a recorded response header or URL. Any hit: stop and report, do not push.
- [ ] **Step 2:** `gh repo create Adventures-OpenBQ/openbq-massive --public --source . --remote origin --push`, then record the pushed `main` commit SHA for Task 16.

---

### Task 16: Vendor into the openbq-docker API image

**Files (in a FRESH worktree/branch of `Adventures-OpenBQ/openbq-docker`, cut from `origin/main` — do NOT edit the `openbq-docker-main-arts-charts` checkout in place):**
- Create: `v9/massive/source.json`, `v9/massive/source/` (the pinned package tree), `v9/massive/verify.py`, `v9/massive/tests/` (source-pin + stack tests)
- Modify: `Dockerfile` (extensions-build wheel + api install), `credentials.env.example`

**Decisions (mirror `v9/eodhd/`):**
- `source.json`: `repository`, `commit` (the SHA from Task 15), `version` (`0.1.0`), `license: "Apache-2.0"`, `files_sha256` inventory of every file under `source/` (no SDK key — Massive has no vendored SDK, so omit the `sdk`/`sdk_license` fields).
- `Dockerfile` `extensions-build` stage: `COPY v9/massive/source /massive` then `pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /massive`.
- `Dockerfile` `api` stage: `COPY --from=extensions-build /wheels/openbq_massive-0.1.0-py3-none-any.whl /tmp/ext/` then `pip install --no-deps`, `pip check`, `openbb-build`; then `COPY v9/massive/verify.py` + `tests`, and run `verify.py` in the verify step. Massive's only runtime dep (openbb-core, pandas) is already in `requirements.lock`, so `--no-deps` is correct.
- `verify.py`: assert `openbb-core==2.0.1`, `openbb-platform-api==2.0.1`, `openbq-massive==0.1.0`, import `massive_provider`, assert the obb.massive.* mirror count, then discover + run `tests/`. No key, no network.
- `tests/test_source_pin.py`: SHA-256 inventory of `source/` equals `source.json["files_sha256"]`, and `commit`/`version` match (copy the eodhd test).
- `credentials.env.example`: add a commented `# MASSIVE_API_KEY=` block in the provider-credentials section (never a value).

- [ ] **Step 1:** Create the worktree/branch; copy the pinned package tree into `source/`; write `source.json` with the SHA-256 inventory; write `verify.py` + `tests/`.
- [ ] **Step 2: Write the failing source-pin test** and run `pytest v9/massive/tests/test_source_pin.py` → PASS (inventory matches).
- [ ] **Step 3:** Edit `Dockerfile` (both stages) and `credentials.env.example`.
- [ ] **Step 4: Build the image** (inside the checkout; build output stays in the checkout, never `/tmp`): `docker build` the `api` target → the Massive wheel builds, installs `--no-deps`, `pip check` clean, `verify.py` passes.
- [ ] **Step 5: Commit** on the branch — `feat: vendor openbq-massive <ver> into the API image`.

---

## Self-review notes (resolved)

- Spec §1 package layout, `_client`, standard fetchers table, Massive-specific list, symbol/date rules → Tasks 1–12. Testing §bullets → Tasks 12 (coverage + field gates), 13 (offline), 14 (network). Order-of-work "plan 1" slot in openbq-docker → Tasks 15–16. "Left to the builder: exact futures paths" → resolved in Task 11 (`/futures/v1/...`). "Open for the user: GitHub repo" → Task 15 stop-and-ask.
- Mapping rows checked against the real standard models at `openbq/develop` and the Massive docs; the one standard model Massive **cannot** fill (`EquityShortInterest`) is reassigned to a Massive-specific model in Task 6, and two soft mismatches (`Form13FHR.asset_class`, `OptionsSnapshots` price fields) are flagged in their tasks.

---

## Follow-on plans (NOT covered here)

- **Plan 2 — live-grid Massive feed** (design §2): `app/massive_feed.py` WebSocket client, `LIVE_GRID_US_FEED=massive`, the four US-path changes, condition-code trade filtering, connection-limit handling. (This plan's vendoring task already adds `MASSIVE_API_KEY` to `credentials.env.example`, which Plan 2 reuses.)
- **Plan 3 — Arts Charts Massive provider** (design §3): `odp_bars.py` `INTERVALS`/`history_path` row, the weekly/monthly restamp widening, and the `massive` provider-list entries.
