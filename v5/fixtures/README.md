<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0. SPDX-License-Identifier: Apache-2.0 -->

# Fixture widgets (v5)

Open **Apps → V5 Statement Example → Cash flow** to try the
`synthetic_cash_flow` widget without a provider key. The dashboard in
`examples/bdobb/apps.json` opens in Statement view with both sections expanded.
The v5 card still holds the view and folds. Clients with **Presentation**
also read the optional `extensions.bdobbPresentation` settings. The example opens
with **Horizontal lines → Every row** and **Preset → Custom**. Switch to
**Sections and totals** to hide the detail dividers. **Collapse all** keeps
both totals visible and **Expand all** brings back the six details.
Earlier clients can fold individual sections.

The [synthetic financial demo](https://github.com/Adventures-OpenBQ/bdobb/blob/main/docs/examples/v5-financial-demo/README.md)
runs locally with the same widget ID and rows. This API supplies them through two files.

- `widgets.json` lists the widget; the lanes hook (`lanes/openbq_lanes.py`) adds it to `/widgets.json`.
  Its fields are BDOBB's (`name`, `description`, `type: table`, no params), in openbb-api's widget
  shape (`widgetId`, `category`, `gridData`, `source`); the endpoint is this backend's
  `/api/v1/openbq/fixtures/synthetic_cash_flow`.
- `synthetic_cash_flow.json` supplies two synthetic records, FY2026 Q3 and TTM.
  Each period has three details and a total for each section. Operating totals
  are 12 and 33. Investing totals are −7 and −22, including capital expenditure
  of −5 and −18. These values are fictional.

The image copies this directory to `/workspace/openbq-fixtures` (`OPENBQ_FIXTURES`). The data route
follows the API's Basic auth, like any data route, and sits under `/api/v1/` so that the v8 Funnel
door's route rule (funnel-gateway/policy.mjs) admits it like any widget call.

The data file is byte-identical to BDOBB's
`docs/examples/v5-financial-demo/cash-flow.json` (Git blob `cd7f7a13`).
The widget name, description and type come from the accompanying `widgets.json`.
Copyright 2026 SecretoftheUniverse.com LLC, Apache-2.0.
