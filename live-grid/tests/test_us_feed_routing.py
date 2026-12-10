# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

import app.openbb_client as oc


def test_us_feed_defaults_to_eodhd(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_US_FEED", raising=False)
    assert oc.us_feed() == "eodhd"


def test_us_feed_massive_when_set(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", " Massive ")
    assert oc.us_feed() == "massive"


def test_history_route_us_massive(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    assert oc.history_route("AAPL", "kdb") == ("massive/equity/price/historical", "massive")
    assert oc.history_route("^GSPC", "kdb") == ("massive/equity/price/historical", "massive")


def test_history_route_crypto_forex_unchanged_under_massive(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("BTC-USD", "kdb") == ("eodhd/crypto/price/historical", "eodhd")
    assert oc.history_route("EURUSD", "kdb") == ("eodhd/currency/price/historical", "eodhd")


def test_history_route_unchanged_when_unset(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_US_FEED", raising=False)
    monkeypatch.setenv("OPENBB_HISTORY_NAMESPACE", "eodhd")
    assert oc.history_route("AAPL", "kdb") == ("eodhd/equity/price/historical", "eodhd")


def test_history_route_futures_still_yfinance(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_US_FEED", "massive")
    assert oc.history_route("CL=F", "kdb") == ("yfinance/futures/historical", "yfinance")


def test_default_path_does_not_import_massive_feed():
    import os
    import subprocess
    import sys
    env = {k: v for k, v in os.environ.items() if k != "LIVE_GRID_US_FEED"}
    code = "import sys, app.main; sys.exit('app.massive_feed' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], env=env).returncode == 0
