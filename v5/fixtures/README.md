<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0. SPDX-License-Identifier: Apache-2.0 -->

# Fixture widgets (v5)

Open **Apps → V5 Statement Example → Cash flow** to try the
`synthetic_cash_flow` widget without a provider key. The dashboard in
`examples/bdobb/apps.json` opens in Statement view with both sections expanded.
The v5 card still holds the view and folds. Clients with **Presentation**
also read the optional `extensions.bdobbPresentation` settings for the Statement
preset. Try **Collapse all**, **Expand all** and **Horizontal lines → Every row**.
Earlier clients can fold individual sections.

The [synthetic financial demo](https://github.com/Adventures-OpenBQ/bdobb/blob/6317a8df2c17e5361bf924afdb2fcdbcdbdbb677/docs/examples/v5-financial-demo/README.md)
runs locally with the same widget ID and rows. This API supplies them through two files.

- `widgets.json` lists the widget; the lanes hook (`lanes/openbq_lanes.py`) adds it to `/widgets.json`.
  Its fields are BDOBB's (`name`, `description`, `type: table`, no params), in openbb-api's widget
  shape (`widgetId`, `category`, `gridData`, `source`); the endpoint is this backend's
  `/api/v1/openbq/fixtures/synthetic_cash_flow`.
- `synthetic_cash_flow.json` is the data, served as is (a JSON list of two rows: FY2026 Q3 operating
  cash flow 12 and capital expenditure -5; TTM 33 and -18). Fictional, not investment data.

The image copies this directory to `/workspace/openbq-fixtures` (`OPENBQ_FIXTURES`). The data route
follows the API's Basic auth, like any data route, and sits under `/api/v1/` so that the v8 Funnel
door's route rule (funnel-gateway/policy.mjs) admits it like any widget call.

Provenance: `synthetic_cash_flow.json` is byte-identical to BDOBB
`docs/examples/v5-financial-demo/cash-flow.json` (blob `a2d6e419`, added in 9e007077, 2026-10-07,
unchanged through release/v10), and the widget's name, description and type come from the
`widgets.json` beside it (blob `c82aaea0`). Copyright 2026 SecretoftheUniverse.com LLC, Apache-2.0.
