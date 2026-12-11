# Massive handler for the ODP 5.0 stack: design

Date: 2026-12-10. Status: awaiting approval.

## Intent

Add Massive (formerly Polygon.io) as a market-data provider for ODP 5.0, which
is `openbq-org/OpenBB` `develop` (`openbb` 5.0.0, `openbb-core` 2.0.1; user
ruling 2026-12-10), next to EODHD. That repository's standard models are the
contract the provider maps to, and its test conventions are the ones followed. The user holds a Massive
key with Stocks Advanced and ETF Global, and wants: every ETF Global call, the
full Stocks Advanced REST set, real-time US stock ticks in live-grid, bars Arts
Charts can read, and the basic calls for the other asset classes.

## Goals

1. Every ETF Global endpoint (5) and every Stocks REST endpoint in Massive's
   docs index (50) is callable under `/api/v1/massive/...` and as `obb.massive.*`.
2. Basic data for options, indices, forex, crypto and futures: reference list
   (tickers or contracts), custom bars, previous-day bar, daily summary, snapshot.
3. live-grid can take its US stock ticks from Massive's WebSocket, chosen by an
   environment setting, with EODHD still feeding crypto and forex.
4. Arts Charts can draw history from Massive, and its live candles work on
   Massive ticks with no change of their own.

## Non-goals

Flat files (S3), Benzinga, TMX, alternative and economy data; WebSockets for
anything but stocks; options analytics and exposure; technical indicators and
tick history for non-stock classes; BDOBB dashboards (`apps.json`); kdb or
TemporalDB capture of Massive history; publishing to PyPI or GHCR.

## Anti-goals

- The key in a URL, a log line, a committed file or chat. It is sent only as an
  `Authorization: Bearer` header and read only from `MASSIVE_API_KEY`.
- An endpoint the key is not entitled to failing silently or as a bare 500. It
  must surface Massive's "not entitled" message as a 403-class error.
- Any change in behaviour for a stack that does not set the Massive options.

## Constraints found

- The key (probed 2026-12-10): stocks trades, quotes, snapshot, minute bars and
  ETF Global constituents, fund flows, profiles, taxonomies return 200. ETF
  Global analytics, options snapshot, indices bars and snapshot, crypto trades
  and forex quotes return 403. Forex and crypto previous-day bars return 200.
  The 403 routes are written from the docs and tested only against recorded
  shapes; the live suite asserts they return the entitlement error.
- `live-grid/app/feeds.py` drives one client per feed through a
  `client_factory`; a client needs only `start()`, `stop()`, `running` and a
  `data_list` of messages shaped `{s, p, v, t}`. `FeedManager` rebuilds a client
  when its symbol set changes.
- Massive allows one WebSocket connection per asset class per key by default. A
  second consumer on the same key will knock the feed off, as happened with
  EODHD on 2026-09-01. The existing liveness check covers the rebuild.
- Arts Charts reads history through `odp_bars.py`, which has a per-provider
  interval table and path function, and reads live candles from live-grid's
  chart stream, which is provider-blind.
- live-grid's own history already follows `OPENBB_HISTORY_NAMESPACE`, asking
  `/api/v1/<namespace>/<class>/price/historical` with `provider=<namespace>`.

## Approaches

**A. ODP standard models wherever one exists (chosen, user ruling
2026-12-10).** The point of ODP is one shape across data sources, so every
Massive endpoint that has an OpenBB standard model is a typed fetcher for that
model, with Massive's fields mapped to the standard names. A caller can swap
`eodhd` for `massive` on the same route and get the same columns. Only
endpoints with no standard anywhere in ODP get a Massive-specific model. More
code than B (a few thousand lines, on the order of `openbq-eodhd`).

**B. Typed for bars only, raw table for the rest (rejected).** My first draft.
Complete coverage in a few hundred lines, but most routes would carry
Massive's own field names, which defeats the cross-source mapping.

**C. Passthrough only (rejected).** A single proxy route; no mapping at all.

## Design

### 1. `openbq-massive` (its own repository, user ruling 2026-12-10; `~/Developer/openbq-massive`, Apache-2.0)

Laid out as `openbq-eodhd`: entry points `openbb_provider_extension` and
`openbb_core_extension`, both named `massive`; credential `massive_api_key`.

- `_client.py`: one async GET helper. Bearer header, follows `next_url` until
  the caller's `limit`, and maps 401, 403 and 429 to OpenBB's error types with
  Massive's message.
- Standard fetchers, served at the standard paths under `/massive` (the
  mirror table of `eodhd_router.py`), so they line up route for route with
  `/api/v1/eodhd/...`. Every model below exists in
  `openbq-org/OpenBB` `develop` (`core/openbb_core/provider/standard_models`,
  checked at 97d575e):

  | Massive endpoint | ODP standard model |
  |---|---|
  | Custom bars (stocks, ETFs, crypto, forex, indices, futures) | `EquityHistorical`, `EtfHistorical`, `CryptoHistorical`, `CurrencyHistorical`, `IndexHistorical`, `FuturesHistorical` |
  | Single-ticker snapshot, last quote | `EquityQuote` |
  | Full market snapshot | `MarketSnapshots` |
  | Top market movers | `MarketMovers` |
  | Quotes (NBBO) | `EquityNBBO` |
  | Ticker overview; all tickers; related tickers | `EquityInfo`; `EquitySearch`; `EquityPeers` |
  | Income, balance sheet, cash flow; ratios | `IncomeStatement`, `BalanceSheet`, `CashFlowStatement`; `FinancialRatios` |
  | Short volume; float | `ShortVolume`; `ShareStatistics` |
  | Dividends; splits; IPOs | `HistoricalDividends`, `CalendarDividend`; `HistoricalSplits`, `CalendarSplits`; `CalendarIpo` |
  | News | `CompanyNews` |
  | Filings index; Form 4 and insider activity; 13-F | `CompanyFilings`; `InsiderTrading`; `Form13FHR` |
  | ETF Global constituents; profiles | `EtfHoldings`; `EtfInfo`, `EtfSearch` |
  | Option chain snapshot; unusual trades; contracts | `OptionsChains`; `OptionsUnusual`; `OptionsSnapshots` |
  | Forex tickers, snapshot; crypto tickers; index tickers, snapshot | `CurrencyPairs`, `CurrencySnapshots`; `CryptoSearch`; `AvailableIndices`, `IndexSearch`, `IndexSnapshots` |
  | Futures contracts, products | `FuturesInstruments`, `FuturesInfo` |

- Massive-specific models, for endpoints with no ODP standard (short interest
  is here too: `EquityShortInterest` requires five fields Massive does not
  return): ETF Global fund
  flows, analytics and taxonomies; trades and last trade; 10-K sections, 8-K
  text and disclosures, risk factors and categories, Form 3, insider holdings,
  disclosure categories; ticker events and types; daily market and ticker
  summaries; the four technical indicators; market status, holidays, exchanges
  and condition codes; futures products, contracts and schedules. These still
  follow ODP naming (`symbol`, `date`, snake_case) rather than Massive's keys.
- Symbols are bare, as in live-grid (`AAPL`, `BTC-USD`, `EURUSD`, `^GSPC`);
  the fetchers add Massive's `X:`, `C:` and `I:` prefixes. A daily or wider
  stock, ETF or index bar is stamped with its session date in New York, not an
  instant; crypto and forex by UTC date. `^GSPC` arrives on the equity route
  (neither live-grid nor Arts Charts has an index class), so the equity
  fetcher maps a leading `^` to `I:` as well.

### 2. live-grid Massive feed (`openbq-docker`, own branch)

- `app/massive_feed.py`: a client with the surface above over
  `wss://socket.massive.com/stocks`. It authenticates, subscribes to `T.<SYM>`
  for its symbols, and appends each trade as `{s, p, v, t}`. Reconnects with
  backoff; `running` is false while down.
- `LIVE_GRID_US_FEED=massive` selects it for the `us` feed (default `eodhd`).
  Crypto and forex stay on EODHD.
- My call: with it set, every US path in live-grid follows the feed, so one
  chart never mixes EODHD's single-venue bars with Massive's consolidated tape.
  That is four places: the REST seed (`quotes.py` `_seed_one`, which calls the
  EODHD SDK directly and needs a Massive snapshot adapter), history
  (`openbb_client.history_route`, which today applies one namespace to every
  class and becomes per class), minute gap-fill (`gapfill.py`) and
  `day_charts.py`'s hard-coded `'eodhd'`.
- My call: the feed drops trades whose condition codes do not update the last
  price or the day's high and low (late, average-price, odd-lot prints), using
  the update rules from Massive's condition-codes endpoint. Unfiltered, the
  full tape draws false wicks.
- On Massive's connection-limit message the client stops and reports it on
  `/health` instead of reconnecting, so two stacks on one key do not knock each
  other off in a loop.
- It slots into `Adventures-OpenBQ/openbq-docker` (user ruling 2026-12-10) the
  way `openbq-eodhd` does: a source tree copied under a version directory with
  a `source.json` pinning the repository commit and file hashes, built as a
  wheel in the `extensions-build` stage and installed `--no-deps` in the `api`
  stage, with its `verify.py` and tests copied in. `MASSIVE_API_KEY` joins
  `credentials.env.example`.
- My call: trades only. The grid's bid and ask columns stay empty for US
  stocks, as they are on EODHD today. Adding the NBBO quote stream is a
  separate, much higher-volume change.
- My call: keep `FeedManager`'s rebuild-on-change rather than using Massive's
  in-place subscribe. It reuses tested code at the cost of a brief gap for
  other symbols when the watchlist changes.

### 3. Arts Charts (`arts-charts-openbq`, own branch, then re-vendor)

Work from `origin/main` at 39be1ce, the vendored commit; the local checkout's
`main` is stale. `odp_bars.py` gains a `massive` row in `INTERVALS` (1m 2m 5m
15m 30m 60m 90m 1h 1d 1w 1M) and its own branch in `history_path`, which today
falls through to EODHD. The first-trading-day restamp for weekly and monthly
bars is gated on yfinance and is widened to `massive`, so a chart's bars do
not move when it switches provider. `massive` also joins the provider lists in
`app.py`, `router.py` (`PROVIDERS`) and `study_results.py`; a chart picks it
per request or through `ARTS_CHARTS_DEFAULT_PROVIDER`.

## Testing

- Unit tests with mocked HTTP, in the style of `openbq-eodhd/tests`, including
  one that pins the covered endpoints against Massive's docs index so a missing
  one fails, and one that checks each standard fetcher returns the standard
  model's fields.
- A `network` suite that reads `MASSIVE_API_KEY` from the environment (run with
  `op run`), calls every route once, and expects data or the entitlement error.
- The feed: a fake-socket test of translation, reconnect and stop, plus a live
  smoke test during market hours.

## Order of work

Three plans, each working software on its own: (1) the package and its slot in
the `openbq-docker` API image, (2) the live-grid feed, (3) Arts Charts. Each
lands on its own branch and is verified before the next starts.

## Left to the builder


Goal 2 is narrower than its list where Massive has no such endpoint: forex has
no daily ticker summary, indices and options no market summary, futures neither
a previous-day bar nor a daily summary.

## Settled by the user (2026-12-10)

- `openbq-massive` is its own repository, `Adventures-OpenBQ/openbq-massive`,
  created public like `openbq-eodhd` when the package is ready to be pinned.
- It slots into `Adventures-OpenBQ/openbq-docker`.
- The Massive feed runs on this Mac only. The NAS stack leaves
  `LIVE_GRID_US_FEED` unset, so the key's one stock socket has one consumer.
