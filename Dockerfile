# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
# Extensions with no PyPI release for openbb-core 2 (v3/videos, v3/econdb), built as wheels with a pinned builder.
FROM python:3.12-slim@sha256:02108f5d322dd89f1c9e552442c25acb0543dfdbc455693a5599624f20d9155d AS extensions-build
RUN python -m pip install pip==26.2.0 hatchling==1.32.4 packaging==26.3 pathspec==1.1.1 pluggy==1.6.0 trove-classifiers==2026.9.21.13 setuptools==84.0.0
COPY v3/videos/source /videos
COPY v3/econdb/source /econdb
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /videos /econdb
# v9: openbq-eodhd 9.0.5 (Adventures-OpenBQ/openbq-eodhd public commit in v9/eodhd/source.json: release/v9 plus option chains, 15 All-In-One endpoints and the country-profile HTTP 429 correction; bdobb-dev/openbb-docker's openbb-eodhd v9.6.3,
# fixes through v9.6.6, renamed, plus the v9 review fixes; v9/eodhd/source.json), with the official
# EODHD SDK vendored at openbq_eodhd/_vendor/eodhd.
COPY v9/eodhd/source /eodhd
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /eodhd
# v9: openbq-massive 0.1.0 (Adventures-OpenBQ/openbq-massive public commit in v9/massive/source.json), the Massive provider; no vendored SDK.
COPY v9/massive/source /massive
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /massive

FROM python:3.12-slim@sha256:02108f5d322dd89f1c9e552442c25acb0543dfdbc455693a5599624f20d9155d AS odp
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl && rm -rf /var/lib/apt/lists/*
COPY requirements.lock /tmp/requirements.lock
COPY scripts/sanitize-public-user-agents.py security/public-user-agent-policy.json /tmp/public-user-agents/
# Sanitize before this install layer is committed; later deletion retains vendor records.
RUN python -m pip install pip==26.2.0 \
    && python -m pip install -r /tmp/requirements.lock \
    && python /tmp/public-user-agents/sanitize-public-user-agents.py --policy /tmp/public-user-agents/public-user-agent-policy.json \
    && python -m pip check \
    && rm -rf /tmp/public-user-agents
COPY scripts/verify-requests-trust-bundle.py /tmp/verify-requests-trust-bundle.py
RUN python /tmp/verify-requests-trust-bundle.py && rm /tmp/verify-requests-trust-bundle.py

# Pristine pinned packages end here; scripts/test-provider-fixes.sh tests the overlay on this stage.
FROM odp AS api
COPY provider-fixes /tmp/provider-fixes
RUN python /tmp/provider-fixes/apply.py && rm -rf /tmp/provider-fixes
RUN python -m pip install pip==26.2.0
# v3: the Video Library (openbb-videos 3.0.1, v3/videos) and EconDB (openbb-econdb, OpenBB's MIT-era
# provider ported to openbb-core 2, v3/econdb) extensions. No PyPI release fits the lock; their
# dependencies are all in requirements.lock, so --no-deps.
COPY --from=extensions-build /wheels/openbb_videos-3.0.1-py3-none-any.whl /wheels/openbb_econdb-1.0.0+openbq.1-py3-none-any.whl /tmp/ext/
# v9: EODHD provider extension, served as obb.eodhd.* (/api/v1/eodhd/*) with its "EODHD" app (the v3
# stage builds FROM api, so it has it too). Its dependencies (numpy, pandas, requests, rich) are all in requirements.lock, so --no-deps.
COPY --from=extensions-build /wheels/openbq_eodhd-9.0.5-py3-none-any.whl /tmp/ext/
# v9: Massive provider extension, served as obb.massive.* (/api/v1/massive/*). Its dependencies (openbb-core, pandas) are in requirements.lock, so --no-deps.
COPY --from=extensions-build /wheels/openbq_massive-0.1.0-py3-none-any.whl /tmp/ext/
RUN python -m pip install --no-deps /tmp/ext/*.whl && python -m pip check && openbb-build && rm -rf /tmp/ext
COPY v3/videos/verify.py /tmp/ext-verify/videos.py
COPY v3/econdb/verify.py /tmp/ext-verify/econdb/verify.py
COPY v3/econdb/tests /tmp/ext-verify/econdb/tests
COPY v9/eodhd/verify.py /tmp/ext-verify/eodhd/verify.py
COPY v9/eodhd/tests /tmp/ext-verify/eodhd/tests
COPY v9/massive/verify.py /tmp/ext-verify/massive/verify.py
COPY v9/massive/tests /tmp/ext-verify/massive/tests
RUN python /tmp/ext-verify/videos.py && python /tmp/ext-verify/econdb/verify.py && python /tmp/ext-verify/eodhd/verify.py && python /tmp/ext-verify/massive/verify.py && rm -rf /tmp/ext-verify
COPY lanes/openbq_lanes.py /usr/local/lib/python3.12/site-packages/openbq_lanes.py
WORKDIR /workspace
# BDOBB example dashboards, appended to /apps.json by the lanes hook (examples/bdobb/README.md).
COPY examples/bdobb/apps.json /workspace/bdobb_apps.json
# BDOBB's logo, served without auth at /openbq/bdobb-logo.svg (the examples' img; examples/bdobb/README.md).
COPY examples/episode3/assets/bdobb-logo.svg /workspace/bdobb-logo.svg
# v5: fixture widgets served by the lanes hook (synthetic_cash_flow; v5/fixtures/README.md).
COPY v5/fixtures /workspace/openbq-fixtures
COPY lanes/openbb.toml /workspace/openbb.toml
COPY scripts/healthcheck.py /usr/local/bin/openbq-healthcheck.py
COPY scripts/verify-provider-cache-empty.py /usr/local/bin/verify-provider-cache-empty.py
# Build gates import real providers and can leave responses in their caches.
# Ship an empty cache without disabling Docker's normal volume initialization.
RUN rm -rf /root/OpenBBUserData/cache /root/.openbb_platform/cache /root/.cache \
    && python /usr/local/bin/verify-provider-cache-empty.py
HEALTHCHECK --interval=30s --timeout=10s --start-period=600s --retries=5 CMD ["python", "/usr/local/bin/openbq-healthcheck.py", "http://127.0.0.1:6900/widgets.json"]
CMD ["openbb-api", "--host", "0.0.0.0", "--port", "6900"]

# Build the Episode 3 compatibility routes and the calendar extension for the dashboard API.
FROM extensions-build AS yfinance-build
COPY v3/yfinance/compat /source
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /source
COPY calendar-core /calendar-core
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /calendar-core
COPY v4/routes /routes
RUN python -m pip wheel --no-deps --no-build-isolation --wheel-dir /wheels /routes

FROM api AS v3
COPY v3/yfinance/requirements.extra.lock /tmp/yfinance-extra.lock
COPY --from=yfinance-build /wheels/openbq_yfinance_compat-1.0.2-py3-none-any.whl /tmp/
COPY key-maint/LICENSE /usr/share/doc/openbb-yfinance/COPYING
COPY v3/yfinance/options-discovery /usr/share/doc/openbb-yfinance/options-discovery
COPY v3/yfinance/data-repairs /usr/share/doc/openbb-yfinance/data-repairs
COPY v3/yfinance/source.json v3/yfinance/attach_compat.py /usr/share/doc/openbb-yfinance/
COPY v3/yfinance/compat /usr/share/doc/openbb-yfinance/compat
RUN python -m pip install --no-deps -r /tmp/yfinance-extra.lock \
    && python -m pip install --no-deps /tmp/openbq_yfinance_compat-1.0.2-py3-none-any.whl \
    && python /usr/share/doc/openbb-yfinance/attach_compat.py \
    && python -m pip check && cd / && openbb-build
COPY v3/yfinance/test_options_discovery.py /tmp/test-options-discovery.py
COPY v3/yfinance/verify_provider_data.py /tmp/verify_provider_data.py
RUN python /tmp/verify_provider_data.py && rm /tmp/verify_provider_data.py
COPY v3/yfinance/verify.py /tmp/verify-yfinance.py
COPY v3/yfinance/test_news_transport.py /tmp/test-news-transport.py
COPY v3/yfinance/verify_selected_chain.py /tmp/verify-selected-chain.py
RUN python /tmp/test-options-discovery.py && rm /tmp/test-options-discovery.py && python /tmp/verify-yfinance.py && python /tmp/test-news-transport.py && python /tmp/verify-selected-chain.py \
    && rm /tmp/verify-selected-chain.py /tmp/verify-yfinance.py /tmp/test-news-transport.py /tmp/openbq_yfinance_compat-1.0.2-py3-none-any.whl
COPY v3/openbq_settings.py /usr/local/lib/python3.12/site-packages/openbq_settings.py
# v4: BDOBB trading-calendar and fiscal-year-end routes (exchange_calendars is pinned in requirements.lock).
COPY --from=yfinance-build /wheels/openbq_routes-4.0.0-py3-none-any.whl /tmp/openbq_routes-4.0.0-py3-none-any.whl
COPY --from=yfinance-build /wheels/openbq_calendar-0.1.0-py3-none-any.whl /tmp/openbq_calendar-0.1.0-py3-none-any.whl
RUN python -m pip install --no-deps /tmp/openbq_calendar-0.1.0-py3-none-any.whl && rm /tmp/openbq_calendar-0.1.0-py3-none-any.whl
COPY v4/routes/verify.py /tmp/verify-routes.py
RUN python -m pip install --no-deps /tmp/openbq_routes-4.0.0-py3-none-any.whl && python -m pip check && cd / && openbb-build \
    && python /tmp/verify-routes.py && rm /tmp/verify-routes.py /tmp/openbq_routes-4.0.0-py3-none-any.whl
COPY lanes/ssrm_widgets.json /workspace/ssrm_widgets.json
COPY v3/openbb.toml /workspace/openbb.toml
# Later extension checks can populate caches again after the api-stage gate.
RUN rm -rf /root/OpenBBUserData/cache /root/.openbb_platform/cache /root/.cache \
    && python /usr/local/bin/verify-provider-cache-empty.py
