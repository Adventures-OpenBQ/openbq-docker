<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0. SPDX-License-Identifier: Apache-2.0 -->

# Episode 3 — OpenBQ reference backend

This is a separate FastAPI container built from OpenBQ's reference backend at
`a6293707576e16edda8305adda95b07b6a4b968b`, with the recorded CORS and PDF
fixes from our tested reference recipe. Omni code execution (SQL, Python) is
off unless `OPENBQ_OMNI_EXEC_ALLOWED` lists the language, e.g. `sql` or `sql,python`. The upstream MIT
license is retained; the series additions are Apache-2.0.

It advertises the reference app with **74 cards covering all 72 widget IDs**
on the published upstream pin. The coverage tab adds the two fictional widgets,
company-list example and raw Plotly example that were absent from the original
catalog. Updated upstream catalogs retain their newer tabs; the Maps qualification
catalog has 86 cards covering 84 IDs. That larger qualification catalog is separate
from the published 72-widget source pin.

The keyless market dashboard is a separate download at `/market-examples.apps.json`.
Its Yahoo cards use the pinned Danglewood provider through the compatibility routes. The insider trading card uses the SEC widget from ODP.
`/bundle.apps.json` combines the reference and market dashboards: **80 cards**
(74 + 6) on the published reference pin. Market examples remain plain tables in
v3; analytical pivot examples arrive in v4.

The reviewed MIT YouTube overlay from source commit `330c1cc` replaces the retired
Open Data Platform video with “OpenBB - Full Demo”. Older saved selections still
resolve through the module's alias. Assembly changes only the matching video
default and coverage tab, preserving the pinned backend's other tabs and groups.
`overlays/youtube-source.json` records the exact source and file hash. The upstream
source pin stays unchanged and no unpublished Git commit is required by the build.
The reviewed Vega module from commit `57092dd` parses date-only observations as
local calendar days; `overlays/vega-source.json` records its source and hash.

## Build and run

From the repository root, use the v3 overlay:

```sh
cp v3.env.example v3.env
# Optional: set EXTRA_CORS_ORIGINS to your Workspace or Vercel browser origin.
docker compose -f docker-compose.yml -f docker-compose.v3.yml config --quiet
docker compose -f docker-compose.yml -f docker-compose.v3.yml build
docker compose -f docker-compose.yml -f docker-compose.v3.yml up -d
```

The overlay builds ODP with our yfinance extension and the reference backend in
separate containers. The existing Tailscale sidecar forwards private HTTPS 443
to ODP and private HTTPS 8443 to `openbq-reference`. No host ports are published,
Funnel is disabled, and another Tailscale key is not required. The reference
container runs as UID/GID 10001 with a read-only filesystem and a temporary
scratch filesystem. It has no account database or provider credentials.

Connect the reference endpoint `https://openbq.YOUR-TAILNET.ts.net:8443` and the
ODP endpoint `https://openbq.YOUR-TAILNET.ts.net`. BDOBB's **Apps** row lists the reference
service's self-contained `/apps.json`; `/bundle.apps.json` is the same set plus the
market examples, for My Dashboards → Import apps.json.
Workspace accounts and the Episode 2 installation are not required.

```sh
python3 scripts/verify-reference.py https://openbq.YOUR-TAILNET.ts.net:8443
```

Keep actual origins in ignored `v3.env`. Cross-origin permission is separate
from network reachability or backend authentication.

## Pivot examples (v4)

The fictional price and null rows, and the pivot configuration of the market examples'
statement cards, belong to BDOBB's v4 `pivot-v1` extension. In v3 the market examples
open as plain tables, and the Pivot examples app is not served.

## Branding

The Episode 3 entry embeds the existing BDOBB square logo in `img`,
`img_dark` and `img_light`. The SVG is also served at `/assets/bdobb-logo.svg`.
Downloads retain their image without a hostname or external image host. The
upstream reference app keeps its original branding.

## Source assembly and gates

`source.json` pins the upstream commit. `assemble.py` refuses a wrong revision,
a dirty source checkout, or an existing output directory. It copies the reference
source and assets, applies the recorded patches, and constructs the catalogs.
`requirements.lock` records the resolved Python 3.12 dependency versions; the
Python base is pinned by digest. This is a version lock, not a claim of byte-identical
builds across dependency artifacts or Debian package repositories.

The Docker build checks catalog resolution, representative reference routes,
PDF, forms, WebSocket delivery, CORS, logo, and that Omni code execution is
refused unless allowed. It
also imports the application as the actual non-root runtime UID. Native BDOBB
quit/reopen, live Yahoo/SEC requests and private HTTPS acceptance are separate
checks before a v3.0.0 release claim.


### Updated reference variant

The default recipe retains the published 72-widget source pin and its 74-card reference app.
To also check the newer reference, build this directory with both
`--build-arg REF_SOURCE_MANIFEST=source.updated.json` and
`--build-arg REF_BACKEND_REF=f4feda902a60df9ef8b89ba8304d9bedcdbcb713`.
That public revision is the unmerged reference PR 1 variant: 84 widgets, 86 reference cards,
and 92 cards with the Episode 3 app. The assembler rejects a selected manifest whose pin
matches neither the actual clean source checkout nor the requested build ref. It ships
the selected provenance as `/app/source.json`; selecting a variant does not change the
published default. Both variants include the same reviewed video, Vega date-parser,
CORS/PDF and four missing-example fixes. Run `scripts/verify-reference.py URL --profile updated`
for the updated variant; the default HTTP verification profile remains `published`.

The reviewed Plotly overlay puts the Returns/Transactions legend above its dual-axis chart so right-axis ticks and title remain readable in narrow cards. It keeps the upstream figure data and uses the same locked Plotly dependency.

V4 carry note: retain the existing four-card Pivot app alongside the cumulative reference cards. Published72 widgets resolve78 reference/Pivot cards and84 combined cards; updated84 widgets resolve90 reference/Pivot cards and96 combined cards. The market examples remain a separate six-card app. V3-only layout-extension restrictions do not apply to the preserved V4 Pivot app.
