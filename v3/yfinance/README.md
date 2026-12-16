<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0. SPDX-License-Identifier: Apache-2.0 -->

# Yahoo Finance in the dashboard API

The `v3` Docker stage installs [Danglewood’s provider](https://github.com/deeleeramone/openbb-danglewood/tree/openbb-yfinance-v2.1.0/providers/yfinance) from its published AGPL-3.0-only wheel. [source.json](source.json) records the release commit and wheel digest. This stage pairs yfinance 1.8.0 with curl_cffi 0.17.0 for Yahoo’s GraphQL company-news endpoint. Its image build checks all three news tabs against the recorded request and article contracts. The provider supplies the standard Yahoo routes. A compatibility package retains the earlier dashboard contracts. The separate V11 TemporalDB host uses its reviewed capture-capable provider.

The seven Yahoo-specific options analytics remain under `/yfinance/derivatives/options` when the derivatives domain is installed. The chain uses the shared domain route in that configuration. The four files in `options-discovery/` apply [Danglewood PR #4](https://github.com/deeleeramone/openbb-danglewood/pull/4) to the pinned wheel. The installer verifies the original and replacement hashes and retains the OpenBQ dashboard attachments.

The market app uses four confirmed auto-generated widgets:

- `yfinance_equity_historical_yfinance_obb`
- `yfinance_fundamental_income_yfinance_obb`
- `yfinance_fundamental_balance_yfinance_obb`
- `yfinance_fundamental_cash_yfinance_obb`

It also uses ODP's SEC insider trading widget, `equity_ownership_insider_trading_sec_obb` (`sec_insider_trading_sec_obb` before the stack installed the OpenBB domain extensions). These differ from the older
shared asset-class router IDs. Financial statements return long-form rows;
the generic pivot recipe groups `line_item` and splits reporting `date`.

The build gate executes actual V5 Python/REST queries with a stubbed public SDK
boundary. This establishes integration and null handling, not live Yahoo access.
No provider API key is required by our yfinance extension.

The [sector heatmap example](../../examples/sector-heatmap/README.md) downloads daily adjusted closes for 11 ETFs through the local dashboard API and prepares a CSV for BDOBB linked SQL.

## Migrating other saved Yahoo URLs

The compatibility package preserves the four Episode 3 widget IDs above, the live-grid futures history route, and the maintenance service’s quote probe. The image attaches these routes to the pinned Danglewood provider during the build and verifies the original files by hash before attachment. The six compatibility routes retain their OpenBQ response shapes. Other paths that Danglewood supplies use its parameter and response models.

The following paths from the previous provider lose their namespaced URL in the dashboard image with the OpenBB domain extensions installed. Each URL starts with `/api/v1/yfinance/`, followed by the group and command below. Use the new image’s `/openapi.json` and `/widgets.json` to select a replacement for a separately saved recipe and check its fields. For example, standard Yahoo option chains use `/api/v1/derivatives/options/chains?provider=yfinance`.

| Group | Commands removed from this URL |
| --- | --- |
| `calendar` | `company`, `earnings_dates` |
| `corporate_actions` | `all`, `dividends`, `splits`, `capital_gains` |
| `crypto` | `historical` |
| `currency` | `historical` |
| `equity` | `profile`, `fast_info`, `history_metadata`, `isin`, `filings`, `sustainability`, `shares` |
| `estimates` | `price_targets`, `history`, `recommendations_summary`, `upgrades_downgrades` |
| `etf` | `historical` |
| `fundamental` | `valuation` |
| `funds` | `description`, `fund_overview`, `fund_operations`, `asset_classes`, `top_holdings`, `equity_holdings`, `bond_holdings`, `bond_ratings`, `sector_weightings` |
| `index` | `historical` |
| `industry` | `top_companies`, `top_growth_companies`, `top_performing_companies`, `research_reports` |
| `market` | `summary`, `status` |
| `news` | `company` |
| `options` | `chains`, `expirations`, `chains_long` |
| `ownership` | `mutual_funds`, `insider_transactions` |
| `screening` | `predefined` |
| `search` | `symbols`, `news` |
| `sector` | `overview`, `industries`, `top_companies`, `top_etfs`, `top_mutual_funds`, `research_reports` |

The image installer sorts the ten bundled equity screener presets by filename. The provider’s predefined screeners retain their original suffix order. The preset default remains unset.
