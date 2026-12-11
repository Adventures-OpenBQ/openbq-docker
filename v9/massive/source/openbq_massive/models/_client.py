# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Async REST client for the Massive API (Bearer auth, pagination, error mapping)."""

from collections.abc import Callable
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import EmptyDataError, UnauthorizedError
from openbb_core.provider.utils.helpers import amake_request

BASE_URL = "https://api.massive.com"


def get_api_key(credentials: dict[str, str] | None) -> str:
    """Return the Massive API key from credentials or raise UnauthorizedError."""
    key = (credentials or {}).get("massive_api_key")
    if not key:
        raise UnauthorizedError("Missing Massive credential. Set MASSIVE_API_KEY.")
    return key


async def _fetch(url: str, headers: dict, params: dict | None) -> tuple[int, Any]:
    """Seam over the HTTP layer: GET and return (status, parsed JSON body or {})."""

    async def _cb(response, _session):
        try:
            body = await response.json(content_type=None)
        except Exception:  # noqa: BLE001  # non-JSON error pages
            body = {}
        return response.status, body

    return await amake_request(url, headers=headers, params=params, response_callback=_cb)


def _strip_api_key(url: str) -> str:
    """Drop any apiKey query param so the key stays header-only."""
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k.lower() != "apikey"]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _raise_for_status(status: int, body: Any, path: str) -> None:
    if 200 <= status < 300:
        return
    text = ""
    if isinstance(body, dict):
        text = str(body.get("error") or body.get("message") or "")
    if status in (401, 402, 403) or (status == 404 and "api key" in text.lower()):
        raise UnauthorizedError(f"Massive {status} for {path}: {text}".rstrip(": "))
    if status == 429:
        raise OpenBBError(f"Massive rate limit (429) for {path}: {text}".rstrip(": "))
    raise OpenBBError(f"Massive HTTP {status} for {path}: {text}".rstrip(": "))


async def _get_json(credentials, url: str, path: str, params: dict | None) -> Any:
    headers = {"Authorization": f"Bearer {get_api_key(credentials)}"}
    status, body = await _fetch(url, headers, params)
    _raise_for_status(status, body, path)
    return body


async def massive_get_object(
    credentials: dict[str, str] | None,
    path: str,
    params: dict | None = None,
) -> dict:
    """GET a single, non-paginated JSON body."""
    clean = {k: v for k, v in (params or {}).items() if v is not None}
    return await _get_json(credentials, BASE_URL + path, path, clean)


async def massive_get(
    credentials: dict[str, str] | None,
    path: str,
    params: dict | None = None,
    *,
    limit: int | None = None,
    results_key: str = "results",
    stop: Callable[[list[dict]], bool] | None = None,
) -> list[dict]:
    """GET a paginated Massive endpoint and return the concatenated rows.

    Follows ``next_url`` until ``limit`` rows are collected (``None`` = all pages)
    or ``stop(rows_so_far)`` returns True.
    """
    url = BASE_URL + path
    query: dict | None = {k: v for k, v in (params or {}).items() if v is not None}
    rows: list[dict] = []
    while True:
        body = await _get_json(credentials, url, path, query)
        rows.extend(body.get(results_key) or [])
        if limit is not None and len(rows) >= limit:
            rows = rows[:limit]
            break
        if stop and stop(rows):
            break
        next_url = body.get("next_url")
        if not next_url:
            break
        url, query = _strip_api_key(next_url), None
    if not rows:
        raise EmptyDataError()
    return rows
