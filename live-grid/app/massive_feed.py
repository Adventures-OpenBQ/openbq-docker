# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive (api.massive.com) US-equity feed helpers. The API key is sent only
as a bearer header (REST) and never appears in a URL, log line or exception
text: failures log the status code or exception class name alone."""

import logging

import httpx

log = logging.getLogger("live-grid")

MASSIVE_REST = "https://api.massive.com"
# Form T / Extended Hours: pre/post-market trades are kept even though they do not update the day's high/low/open/close.
KEEP_CODES = frozenset({12})


def _client() -> httpx.Client:
    return httpx.Client(timeout=10.0)


def _bearer(api_key: str) -> dict:
    return {"Authorization": f"Bearer {api_key}"}


def fetch_trade_drop_codes(api_key: str) -> frozenset[int]:
    """Trade-condition ids that update neither consolidated high/low nor
    open/close. Fails open: any error yields an empty set (nothing dropped)."""
    codes: set[int] = set()
    url = MASSIVE_REST + "/v3/reference/conditions"
    params = {"asset_class": "stocks", "data_type": "trade", "limit": 1000}
    try:
        with _client() as client:
            while url:
                response = client.get(url, params=params, headers=_bearer(api_key))
                if response.status_code != 200:
                    log.warning("massive conditions fetch failed: HTTP %s", response.status_code)
                    return frozenset()
                body = response.json()
                for item in body.get("results") or []:
                    rules = (item.get("update_rules") or {}).get("consolidated") or {}
                    # a missing flag counts as updating, so the trade is kept
                    if rules.get("updates_high_low", True) or rules.get("updates_open_close", True):
                        continue
                    codes.add(item["id"])
                url, params = body.get("next_url"), None  # next_url already carries the cursor
    except Exception as exc:  # fail open
        log.warning("massive conditions fetch failed: %s", type(exc).__name__)
        return frozenset()
    return frozenset(codes - KEEP_CODES)
