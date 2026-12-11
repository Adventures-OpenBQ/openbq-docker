# openbq-massive

Provider extension for [Massive](https://massive.com) (formerly Polygon.io) market data, for ODP 5.0 (openbb-core 2.x). It adds a `massive` provider to the standard OpenBB routes and an `obb.massive.*` namespace that mirrors those routes.

## Install

```
pip install -e .
```

Requires Python 3.10+ and `openbb-core>=2.0.1,<3`.

## Credential

Set `MASSIVE_API_KEY` in the environment, or the OpenBB credential `massive_api_key`. `.env.example` shows the variable with no value. The key is sent only as an `Authorization: Bearer` header and never appears in a URL.

## Usage

```python
obb.massive.equity.price.historical("AAPL")                      # mirror route
obb.equity.price.historical("AAPL", provider="massive")          # standard route
```

Each mirror route is the standard route restricted to Massive: same rows, errors and HTTP statuses as `provider="massive"`. Massive-specific fetchers (no standard model) have no mirror route and are reached through the fetcher key.

## Endpoints

All paths are on `https://api.massive.com`, taken from the fetchers' request code. A fetcher that lists several paths calls all of them (or one of them, by asset class or arguments).

Standard-model fetchers (42). Those with a route have an `obb.massive.*` mirror; `MarketMovers` has no mirror route because no installed router exposes it:

| Standard model | Massive REST path | obb.massive route |
|---|---|---|
| EquityHistorical | `/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` | `/equity/price/historical` |
| EtfHistorical | `/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` | `/etf/historical` |
| CryptoHistorical | `/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` | `/crypto/price/historical` |
| CurrencyHistorical | `/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` | `/currency/price/historical` |
| IndexHistorical | `/v2/aggs/ticker/{ticker}/range/{multiplier}/{timespan}/{from}/{to}` | `/index/price/historical` |
| FuturesHistorical | `/futures/v1/aggs/{ticker}` | `/derivatives/futures/historical` |
| EquityQuote | `/v2/last/nbbo/{ticker}`<br>`/v2/snapshot/locale/us/markets/stocks/tickers/{ticker}` | `/equity/price/quote` |
| MarketSnapshots | `/v2/snapshot/locale/us/markets/stocks/tickers` | `/equity/market_snapshots` |
| MarketMovers | `/v2/snapshot/locale/us/markets/stocks/{direction}` | no mirror route |
| EquityNBBO | `/v3/quotes/{ticker}` | `/equity/price/nbbo` |
| EquityInfo | `/v3/reference/tickers/{ticker}` | `/equity/profile` |
| EquitySearch | `/v3/reference/tickers` | `/equity/search` |
| EquityPeers | `/v1/related-companies/{ticker}` | `/equity/compare/peers` |
| CurrencyPairs | `/v3/reference/tickers` | `/currency/search` |
| CurrencySnapshots | `/v2/snapshot/locale/global/markets/forex/tickers` | `/currency/snapshots` |
| CryptoSearch | `/v3/reference/tickers` | `/crypto/search` |
| AvailableIndices | `/v3/reference/tickers` | `/index/available` |
| IndexSearch | `/v3/reference/tickers` | `/index/search` |
| IndexSnapshots | `/v3/snapshot/indices` | `/index/snapshots` |
| IncomeStatement | `/stocks/financials/v1/income-statements` | `/equity/fundamental/income` |
| BalanceSheet | `/stocks/financials/v1/balance-sheets` | `/equity/fundamental/balance` |
| CashFlowStatement | `/stocks/financials/v1/cash-flow-statements` | `/equity/fundamental/cash` |
| FinancialRatios | `/stocks/financials/v1/ratios` | `/equity/fundamental/ratios` |
| ShortVolume | `/stocks/v1/short-volume` | `/equity/shorts/short_volume` |
| ShareStatistics | `/stocks/vX/float` | `/equity/ownership/share_statistics` |
| HistoricalDividends | `/stocks/v1/dividends` | `/equity/fundamental/dividends` |
| CalendarDividend | `/stocks/v1/dividends` | `/equity/calendar/dividend` |
| HistoricalSplits | `/stocks/v1/splits` | `/equity/fundamental/historical_splits` |
| CalendarSplits | `/stocks/v1/splits` | `/equity/calendar/splits` |
| CalendarIpo | `/vX/reference/ipos` | `/equity/calendar/ipo` |
| CompanyNews | `/v2/reference/news` | `/news/company` |
| CompanyFilings | `/stocks/filings/vX/index` | `/equity/fundamental/filings` |
| InsiderTrading | `/stocks/filings/vX/form-4` | `/equity/ownership/insider_trading` |
| Form13FHR | `/stocks/filings/vX/13-F` | `/equity/ownership/form_13f` |
| EtfHoldings | `/etf-global/v1/constituents` | `/etf/holdings` |
| EtfInfo | `/etf-global/v1/profiles` | `/etf/info` |
| EtfSearch | `/etf-global/v1/profiles` | `/etf/search` |
| OptionsChains | `/v3/snapshot/options/{underlying}` | `/derivatives/options/chains` |
| OptionsUnusual | `/options/v1/unusual-trades` | `/derivatives/options/unusual` |
| OptionsSnapshots | `/v3/reference/options/contracts/{options_ticker}`<br>`/v3/reference/options/contracts` | `/derivatives/options/snapshots` |
| FuturesInstruments | `/futures/v1/products` | `/derivatives/futures/instruments` |
| FuturesInfo | `/futures/v1/contracts` | `/derivatives/futures/info` |

Massive-specific fetchers (42), no standard model and no mirror route:

| Key | Massive REST path |
|---|---|
| MassivePreviousDayBar | `/v2/aggs/ticker/{ticker}/prev` |
| MassiveDailyMarketSummary | `/v2/aggs/grouped/locale/{locale}/market/{market}/{date}` |
| MassiveDailyTickerSummary | `/v1/open-close/{ticker}/{date}`<br>`/v1/open-close/crypto/{base}/{quote}/{date}` |
| MassiveTrades | `/v3/trades/{ticker}` |
| MassiveLastTrade | `/v2/last/trade/{ticker}` |
| MassiveCryptoSnapshot | `/v2/snapshot/locale/global/markets/crypto/tickers` |
| MassiveTickerTypes | `/v3/reference/tickers/types` |
| MassiveTickerEvents | `/vX/reference/tickers/{ticker}/events` |
| MassiveMarketStatus | `/v1/marketstatus/now` |
| MassiveMarketHolidays | `/v1/marketstatus/upcoming` |
| MassiveExchanges | `/v3/reference/exchanges` |
| MassiveConditionCodes | `/v3/reference/conditions` |
| MassiveShortInterest | `/stocks/v1/short-interest` |
| MassiveReferenceDividends | `/v3/reference/dividends` |
| MassiveReferenceSplits | `/v3/reference/splits` |
| MassiveTenKSections | `/stocks/filings/10-K/vX/sections` |
| MassiveEightKText | `/stocks/filings/8-K/vX/text` |
| MassiveEightKDisclosures | `/stocks/filings/8-K/vX/disclosures` |
| MassiveRiskFactors | `/stocks/filings/vX/risk-factors` |
| MassiveRiskCategories | `/stocks/taxonomies/vX/risk-factors` |
| MassiveDisclosureCategories | `/stocks/taxonomies/vX/disclosures` |
| MassiveForm3 | `/stocks/filings/vX/form-3` |
| MassiveInsiderHoldings | `/stocks/insiders/vX/holdings` |
| MassiveInsiderActivity | `/stocks/insiders/vX/activity` |
| MassiveEtfFundFlows | `/etf-global/v1/fund-flows` |
| MassiveEtfAnalytics | `/etf-global/v1/analytics` |
| MassiveEtfTaxonomies | `/etf-global/v1/taxonomies` |
| MassiveFuturesSchedules | `/futures/v1/schedules` |
| MassiveFuturesSnapshot | `/futures/v1/snapshot` |
| MassiveFuturesTrades | `/futures/v1/trades/{symbol}` |
| MassiveFuturesQuotes | `/futures/v1/quotes/{symbol}` |
| MassiveFuturesMarketStatus | `/futures/v1/market-status` |
| MassiveFuturesExchanges | `/futures/v1/exchanges` |
| MassiveCurrencyConversion | `/v1/conversion/{from_currency}/{to_currency}` |
| MassiveCryptoLastTrade | `/v1/last/crypto/{from_currency}/{to_currency}` |
| MassiveForexLastQuote | `/v1/last_quote/currencies/{from_currency}/{to_currency}` |
| MassiveSma | `/v1/indicators/sma/{symbol}` |
| MassiveEma | `/v1/indicators/ema/{symbol}` |
| MassiveRsi | `/v1/indicators/rsi/{symbol}` |
| MassiveMacd | `/v1/indicators/macd/{symbol}` |
| MassiveUnifiedSnapshot | `/v3/snapshot` |
| MassiveCryptoTrades | `/v3/trades/{ticker}` |

`EtfHistorical` is served by the equity bars fetcher.

An index symbol given as `^NAME` is sent to Massive as `I:NAME`, which is not always Massive's own ticker (the S&P 500 is `I:SPX`, not `I:GSPC`). Pass Massive's index ticker name after the caret (`^SPX`).

## Entitlements

The key this was built against is entitled to Stocks and to ETF Global constituents, fund flows, profiles and taxonomies. It gets 403 on ETF Global analytics, the options chain snapshot, indices bars and snapshots, crypto trades, and forex quotes / last quote. Those calls surface as `UnauthorizedError` carrying Massive's message. Your plan may differ: the live suite accepts either that error or data on these routes, and flags data (an entitlement change) loudly in its summary and as a warning.

## Known deviations

- Short interest is Massive-specific (`MassiveShortInterest`): `EquityShortInterest` requires five fields Massive does not return.
- `OptionsSnapshots` carries contract reference data and no prices.
- `Form13FHR` needs the manager CIK as the symbol.
- Non-basic Massive endpoints are excluded; the exclusions (alternative/economy data, non-ETF-Global partner feeds, options analytics/exposure and trades/quotes, non-stock indicators, ticker overviews and single-ticker snapshots, forex historical quotes) are listed with reasons in `tests/test_endpoint_coverage.py`, which fails if any other documented endpoint is uncovered.

## Tests

Offline (mocked HTTP only):

```
.venv/bin/pytest -q
.venv/bin/python scripts/smoke.py
```

Live, against the real API (the env file contains `MASSIVE_API_KEY=op://<vault>/<item>/MASSIVE_API_KEY`; the per-route summary and any UNEXPECTED entitlement headline print after the results, no `-s` needed):

```
op run --env-file=<file> -- .venv/bin/pytest tests/test_network.py -m network -v
```

## Licence

Apache-2.0, see `LICENSE` and `NOTICE`.
