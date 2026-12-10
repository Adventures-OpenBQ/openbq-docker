<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1. -->
<!-- SPDX-License-Identifier: BUSL-1.1 -->

# Art’s Charts for BDOBB

The optional widget runs the Art’s Charts renderer inside BDOBB’s installed plugin frame. It requires a native BDOBB build with ZIP installation, grouped parameter traits and the read-only backend command, plus an Art’s Charts backend serving the root widget manifest.

## Build and install

From the repository root, use Node 24 or newer, pnpm 10 and Python 3.

```sh
pnpm --dir client install --frozen-lockfile
pnpm --dir client build:plugin
```

In BDOBB, open **Settings → Plugins → Install from file…** and select `client/dist/arts-charts-2.0.0.zip`. In Connections, add the Art’s Charts server base URL and its configured authentication. The server’s `/widgets.json` advertises **Art’s Charts** as widget `arts_chart` with type `arts-charts`. Add the chart to your dashboard. A linked Symbol parameter follows its dashboard group.

## Chart data and editing

The card reads candles and volume from `/series`, the study catalog from `/ta_registry`, and computed study values from `/ta_snapshot`. This endpoint returns the same initial study panes as the server’s study socket. Bars and studies poll at one-minute intervals. Changing the symbol or interval requests the new series immediately. BDOBB attaches the connection’s credentials to these requests.

Enter a saved chart UUID in **Saved chart ID** to open its server revision, including panels, studies, levels and drawings. A grouped symbol takes precedence over the document symbol. Changes made in the widget persist with the dashboard card. Reopening a saved chart loads a newer server revision if available. With the same revision, the card keeps its local edits. An unavailable server leaves a previously loaded card’s copy visible with an error message.

**Chart settings** opens the chart’s command strip. Layouts and favorites are stored per card. The package supports literal dates and chart window presets. The standalone Art’s Charts integrations provide server document editing, inbox and watch management, realtime tick sockets and the full host date-expression grammar.

## Verify

```sh
pnpm --dir client typecheck
pnpm --dir client test
pnpm --dir client build:plugin
unzip -t client/dist/arts-charts-2.0.0.zip
PYTHONPATH=server python -m pytest server/tests/test_companions.py
```

The ZIP includes the Art’s Charts license, terms and third-party notices.
