<!-- Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0. SPDX-License-Identifier: Apache-2.0 -->

# openbq-massive in ODP v9

`source/` is the openbq-massive provider extension 0.1.0, vendored from
Adventures-OpenBQ/openbq-massive at the public commit in `source.json` (`git archive` of that
commit; `files_sha256` inventories every file, checked by `tests/test_source_pin.py`). It has no
vendored SDK. Its own README describes the data.

The `Dockerfile` builds it as a wheel and installs it `--no-deps` (its only dependencies,
openbb-core and pandas, are in `requirements.lock`). It is served as `obb.massive.*` on
`/api/v1/massive/`, and `provider="massive"` is a choice on the standard routes. Put your own key
in `credentials.env` as `MASSIVE_API_KEY`; Massive has no demo key, so without it its routes
answer 401. `verify.py` runs at build time and needs neither a key nor a network.
