# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

import pytest

import app.openbb_client as oc

DEFAULT = {"us": "eodhd", "crypto": "eodhd", "forex": "eodhd"}


@pytest.mark.parametrize("raw", [None, "", "  "])
def test_feeds_default_to_eodhd_for_every_class(raw):
    assert oc.parse_feeds(raw) == DEFAULT


def test_feeds_parse_class_vendor_pairs():
    assert oc.parse_feeds(" US = Massive , crypto=eodhd,forex=eodhd") == {
        "us": "massive", "crypto": "eodhd", "forex": "eodhd"}
    assert oc.parse_feeds("us=massive") == {**DEFAULT, "us": "massive"}


@pytest.mark.parametrize("raw, bad, why", [
    ("stocks=massive", "stocks=massive", "unknown class"),
    ("us=polygon", "us=polygon", "unknown vendor"),
    ("us", "us", "not class=vendor"),
    ("us=massive,us=eodhd", "us=eodhd", "duplicate class"),
    ("crypto=massive", "crypto=massive", "massive serves us only"),
    ("forex=massive", "forex=massive", "massive serves us only"),
])
def test_feeds_refuse_a_bad_entry_naming_it(raw, bad, why):
    with pytest.raises(ValueError) as exc:
        oc.parse_feeds(raw)
    assert f"LIVE_GRID_FEEDS entry {bad!r}" in str(exc.value) and why in str(exc.value)


def test_history_route_us_massive(monkeypatch):
    monkeypatch.setattr(oc, "FEED_VENDORS", oc.parse_feeds("us=massive"))
    assert oc.history_route("AAPL", "kdb") == ("massive/equity/price/historical", "massive")
    assert oc.history_route("^GSPC", "kdb") == ("massive/equity/price/historical", "massive")


def test_history_route_crypto_forex_unchanged_under_massive(monkeypatch):
    monkeypatch.setattr(oc, "FEED_VENDORS", oc.parse_feeds("us=massive"))
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("BTC-USD", "kdb") == ("eodhd/crypto/price/historical", "eodhd")
    assert oc.history_route("EURUSD", "kdb") == ("eodhd/currency/price/historical", "eodhd")


def test_history_route_unchanged_by_default(monkeypatch):
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("AAPL", "kdb") == ("eodhd/equity/price/historical", "eodhd")


def test_history_route_futures_still_yfinance(monkeypatch):
    monkeypatch.setattr(oc, "FEED_VENDORS", oc.parse_feeds("us=massive"))
    assert oc.history_route("CL=F", "kdb") == ("yfinance/futures/historical", "yfinance")
