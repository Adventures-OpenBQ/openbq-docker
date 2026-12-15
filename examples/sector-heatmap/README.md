<!-- Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0 -->

# Prepare daily prices for the BDOBB sector heatmap

## Open the dashboard directly

The compact layout fits the heatmap and all 12 months of the pivot in a 1280 × 720 window at 100% zoom. The price and SQL cards sit below them.

1. Connect to an updated openbq-docker V5 API with yfinance. In the left rail, open **Apps → yfinance sector returns**. The **Daily prices** card requests daily adjusted closes for 11 sector ETFs from 2016 through 2025.
2. Scroll down to **Sector returns SQL**. Open **Parameters** if needed. Check the `prices` source and the query, then choose **Enable locally**. **Check SQL** shows 14 columns under **DESCRIBE result**. Expect **Year**, **Sector** and **Jan** through **Dec**. Leave the saved query as it is.
3. Return to the heatmap. Click a colored cell and scroll up once. The chart and **Monthly matrix (%)** should both change from 2025 to 2024. Try the year list, slider or left and right arrow keys. Choose 2025 to return.

Both cards read the same SQL result. The **Report year** group shares one **Year** in edit mode. To change it from the pivot, open **Group → Edit shared value** and confirm a single available year. A viewer’s page choice stays local. If the cards disagree, check that both belong to **Report year** and that the group contains one year.

The `openbq_sector_prices` widget requests all 11 symbols together through the API’s yfinance history route. The fixed example uses daily bars and `auto_adjust=false` to retrieve adjusted closes separately. The API checks the snapshot before publishing it to SQL. A provider warning, duplicate date for a symbol or missing ETF can prevent loading. Refresh **Daily prices** to retry. No downloaded data is bundled.

## Download a CSV instead

Start the local [V5 dashboard API with yfinance](../../v3/yfinance/README.md).
With the default Compose deployment, port 6900 is private to the API
container. Run this from the V5 openbq-docker checkout root on the Docker
host with Python 3.11 or later and Docker Compose. Choose a new CSV path.

```sh
python3 examples/sector-heatmap/download_prices.py compose prices.csv
```

For an extracted example kit, replace the script path with its absolute
path and keep the Compose checkout as the working directory. The script
runs inside the existing `openbq-api` service via `docker compose exec -T`.
It saves the returned CSV on the host after a successful download. It
requires no new port bindings, keys, or extra Python packages.

For a standalone API already listening on the host’s loopback address,
replace `compose` with its local origin, for example `http://127.0.0.1:6900`.

The script makes one request per ETF to
`/api/v1/yfinance/equity/historical` for XLB, XLC, XLE, XLF, XLI, XLK, XLP,
XLRE, XLU, XLV and XLY. It requests daily bars from January 1, 2016 through
December 31, 2025 inclusive with `auto_adjust=false` to retain the separate
adjusted close. The dashboard API contacts the upstream provider. Do not
include credentials, query strings or an API path in the origin.

The CSV columns are `symbol,date,adjusted_close`, sorted by symbol and
exchange-local calendar date. Check each symbol's printed row count, first
and last dates and skipped nulls. A failed request, duplicate date or symbol
without usable prices stops the download before CSV creation.

## Build the 2016–2025 heatmap

For an illustrated walkthrough, open **Help → Quick Help** or **Help → Reference Manual** in BDOBB. Search for `DESCRIBE` and select **Linked SQL and DESCRIBE**.

1. Drop the CSV into BDOBB as a local table.
2. On the price table choose **⋯ → Create linked SQL table**. On the new
   table open **Parameters → Expand editor**. Set the alias to `prices`.
   Use **Schema** to confirm `symbol`, `date` and `adjusted_close`.
3. Replace the default SQL with the contents of `examples/sector-heatmap.sql`
   from the matching BDOBB checkout. Review the source and SQL, then choose
   **Enable locally**. Use a supported secure browser or enabled macOS build.
4. Click **Check SQL**. The client uses DuckDB’s `DESCRIBE` internally.
   Leave the query unchanged, without a `DESCRIBE` prefix. Under **DESCRIBE
   result**, verify 14 output columns, **Year**, **Sector** and twelve
   numeric months from **Jan** through **Dec**. This checks the output
   structure without calculating rows. For missing fields, compare the SQL
   with **Schema**, edit the query, enable it again and repeat the check.
5. Choose **Preview** to check actual values in up to 100 rows. Choose
   **Apply** to save and publish the full result. To edit it later, return
   to the SQL table’s **⋯ → Parameters** and edit **SQL**. **Revert**
   discards draft changes.
6. On the SQL result, choose **Create linked chart** and select **Heatmap**.
   Use `Sector` as the category and `Jan` through `Dec` as measures.
   Set **Page** to **Year** and enable **Percentage points**. Click the plot
   and scroll to change years, or use the slider and year list.
   The SQL already multiplies by 100. A value of 2.5 means a 2.5% gain.

7. Create a **linked table** from the same SQL result. In **Pivot**, group rows by **Sector**, set **Jan** through **Dec** as **Max** measures and turn off totals. Each sector has one row per year.
8. Set **Year** as the pivot Page, select 2025, save and promote the page. Create **Report year** on that control. Join it from the chart’s Year control and choose one shared year.

The SQL compares the last available adjusted closes in consecutive months.
Each January needs the preceding December, so January 2016 is blank. Trading holidays, later fund launches and
provider gaps can leave dates absent. The downloader skips null adjusted
closes without filling gaps or substituting raw closes. An incomplete month
can use an earlier price, and a missing month leaves returns without a
baseline blank. Check month-end coverage before interpreting the heatmap.
Provider revisions can change results between downloads.

## Offline checks and data use

Run `python3 -B -m unittest -v` here. Tests use mocked API responses and
make no live provider requests. They verify the request and CSV format
without establishing current availability or historical completeness.

The example code is licensed under Apache-2.0. No market data is bundled.
Check the applicable provider terms and your data permissions before
downloading, using or sharing prices or derived results.
