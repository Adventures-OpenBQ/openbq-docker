# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Docs coverage gate: every in-scope Massive REST doc path is claimed by some
fetcher's `doc_endpoints`. The fixture is a plain list of doc paths."""

import re
from pathlib import Path

from openbq_massive import massive_provider

DOCS = set(Path(__file__).with_name("fixtures").joinpath("massive_docs_endpoints.txt").read_text().split())

# Out of scope, one reason per group (regex on the doc path).
EXCLUDED = [
    (r"rest/(.+/)?overview$", "section landing pages, no endpoint"),
    (r"rest/quickstart", "onboarding page, no endpoint"),
    (r"rest/(alternative|economy)/", "alternative-data and economy datasets are out of scope"),
    (r"rest/partners/(benzinga|tmx)/", "third-party partner feeds other than ETF Global"),
    (r"rest/options/(analytics|exposure)/", "options analytics, exposure and greeks are out of scope"),
    (r"rest/options/admin-messages", "options exchange admin messages are out of scope"),
    (r"rest/(crypto|forex|indices|options)/technical-indicators/", "non-stock technical indicators"),
    (r"rest/(crypto|forex|indices)/tickers/ticker-overview", "non-stock ticker overview"),
    (r"rest/options/trades-quotes/", "options trades/last-trade/quotes: beyond the Goal-2 basics"),
    (r"rest/forex/quotes/quotes", "forex historical quotes"),
    (r"rest/(crypto|forex)/snapshots/single-ticker-snapshot", "non-stock single-ticker snapshot"),
    (r"rest/(crypto|forex)/snapshots/top-market-movers", "non-stock top market movers"),
    (r"rest/options/snapshots/option-contract-snapshot", "single option contract snapshot"),
]

COVERED = set()
for _key, _fetcher in massive_provider.fetcher_dict.items():
    COVERED |= set(_fetcher.doc_endpoints)


def _excluded(path: str) -> bool:
    return any(re.match(pat, path) for pat, _ in EXCLUDED)


IN_SCOPE = {p for p in DOCS if not _excluded(p)}


def test_every_fetcher_declares_doc_endpoints():
    for key, fetcher in massive_provider.fetcher_dict.items():
        assert isinstance(getattr(fetcher, "doc_endpoints", None), tuple), key


def test_every_doc_endpoint_exists_in_docs():
    assert COVERED <= DOCS, f"unknown doc paths: {sorted(COVERED - DOCS)}"


def test_every_docs_endpoint_is_covered():
    assert not IN_SCOPE - COVERED, sorted(IN_SCOPE - COVERED)
