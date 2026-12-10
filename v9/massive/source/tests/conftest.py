# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Shared fixtures for openbq-massive tests."""

import asyncio

import pytest


def run_async(async_fn, *args, **kwargs):
    """Run an async function synchronously via asyncio.run."""
    return asyncio.run(async_fn(*args, **kwargs))


@pytest.fixture
def massive_credentials() -> dict[str, str]:
    return {"massive_api_key": "PLACEHOLDER"}


@pytest.fixture
def mock_http(monkeypatch):
    """Patch the Massive HTTP seam (``_client._fetch``) with canned responses.

    Call ``calls = mock_http(page1, page2, ...)`` before running the code under
    test. Each page is either a body (dict -> served as HTTP 200) or a
    ``(status, body)`` tuple. Pages are served in order; the last one repeats if
    more requests arrive. Returns the list of recorded calls, each a dict with
    ``url``, ``headers`` and ``params``, so tests can assert call count and that
    the key appears only in the Authorization header.
    """
    from openbq_massive.models import _client

    def install(*pages):
        calls: list[dict] = []

        async def fake(url, headers, params):
            calls.append({"url": url, "headers": headers, "params": params})
            page = pages[min(len(calls), len(pages)) - 1]
            return page if isinstance(page, tuple) else (200, page)

        monkeypatch.setattr(_client, "_fetch", fake)
        return calls

    return install


def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Print the live-suite route summary (set by tests/test_network.py); no-op offline."""
    lines = getattr(config, "live_summary", None)
    if not lines:
        return
    terminalreporter.section("live Massive route summary")
    for line in lines:
        terminalreporter.write_line(
            line, red=line.startswith(("UNEXPECTED", "KNOWN-403")), bold=True
        )
