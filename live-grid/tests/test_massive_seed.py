# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

import httpx
from fastapi.testclient import TestClient

import app.massive_feed as mf
from app.main import create_app
from tests.test_main import _NullWs, _FakeSnapshotStore

_SNAP = {"status": "OK", "ticker": {
    "day": {"o": 119.62, "h": 120.53, "l": 118.81, "c": 120.42, "v": 28727868},
    "prevDay": {"c": 119.49}, "lastTrade": {"p": 120.47},
    "todaysChange": 0.98, "todaysChangePerc": 0.82, "ticker": "AAPL"}}


def _mock(monkeypatch, handler):
    monkeypatch.setattr(mf, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_snapshot_maps_to_eodhd_shape(monkeypatch):
    def handler(request):
        assert request.url.path == "/v2/snapshot/locale/us/markets/stocks/tickers/AAPL"
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=_SNAP)
    _mock(monkeypatch, handler)
    row = mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL.US")
    assert row["close"] == 120.47 and row["previousClose"] == 119.49
    assert row["change"] == 0.98 and row["change_p"] == 0.82
    assert row["volume"] == 28727868 and row["open"] == 119.62
    assert row["high"] == 120.53 and row["low"] == 118.81


def test_snapshot_close_falls_back_to_day_close(monkeypatch):
    body = {"ticker": {"day": {"c": 120.42}, "prevDay": {"c": 119.49}}}
    _mock(monkeypatch, lambda r: httpx.Response(200, json=body))
    assert mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL")["close"] == 120.42


def test_snapshot_degrades_on_error(monkeypatch):
    _mock(monkeypatch, lambda r: httpx.Response(403, json={}))
    assert mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL.US") == {}


def test_snapshot_degrades_on_exception(monkeypatch):
    def boom(request):
        raise httpx.ConnectError("down K")
    _mock(monkeypatch, boom)
    assert mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="AAPL.US") == {}


class _Spy:
    def __init__(self, name, calls):
        self.name, self.calls = name, calls

    def get_live_stock_prices(self, ticker):
        self.calls.append((self.name, ticker))
        return {"close": "10", "previousClose": "9"}

    def get_fundamentals_data(self, ticker):
        return "fundamentals"


def test_dispatcher_routes_real_qualified_tickers_and_delegates_rest():
    calls, built = [], []

    def eodhd():
        built.append(1)
        return _Spy("eodhd", calls)
    d = mf.SeedDispatcher(_Spy("massive", calls), eodhd)
    for t in ("AAPL.US", "BTC-USD.CC", "EURUSD.FOREX"):
        d.get_live_stock_prices(ticker=t)
    assert calls == [("massive", "AAPL.US"), ("eodhd", "BTC-USD.CC"), ("eodhd", "EURUSD.FOREX")]
    assert d.get_fundamentals_data("X") == "fundamentals" and len(built) == 1


def test_dispatcher_keeps_eodhd_lazy_for_us_only():
    def eodhd():
        raise AssertionError("EODHD must not be built for US symbols")
    d = mf.SeedDispatcher(_Spy("massive", []), eodhd)
    d.get_live_stock_prices(ticker="AAPL.US")


def _app(monkeypatch, calls):
    monkeypatch.setattr("openbq_kdb.config.resolve_config", lambda: object())
    monkeypatch.setattr("openbq_kdb.session.KdbSession", lambda config: object())
    monkeypatch.setattr("openbq_kdb.store.KdbStore", lambda session: _FakeSnapshotStore())
    monkeypatch.setattr("app.main._rest_client", lambda key: _Spy("eodhd", calls))
    return TestClient(create_app(api_key="test-key", client_factory=lambda *a, **k: _NullWs()))


def test_live_grid_dispatches_per_class_when_massive(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_FEEDS", "us=massive")
    monkeypatch.setenv("MASSIVE_API_KEY", "K")
    paths, calls = [], []

    def handler(request):
        paths.append(request.url.path)
        return httpx.Response(200, json=_SNAP)
    _mock(monkeypatch, handler)
    rows = _app(monkeypatch, calls).get("/live_grid?symbol=AAPL,BTC-USD").json()
    assert paths == ["/v2/snapshot/locale/us/markets/stocks/tickers/AAPL"]
    assert calls == [("eodhd", "BTC-USD.CC")]
    assert rows[0]["price"] == 120.47


def test_live_grid_massive_without_key_is_500_naming_the_variable(monkeypatch):
    monkeypatch.setenv("LIVE_GRID_FEEDS", "us=massive")
    monkeypatch.delenv("MASSIVE_API_KEY", raising=False)
    resp = _app(monkeypatch, []).get("/live_grid?symbol=AAPL")
    assert resp.status_code == 500 and "MASSIVE_API_KEY" in resp.text


def test_live_grid_default_feed_is_eodhd_only(monkeypatch):
    monkeypatch.delenv("LIVE_GRID_FEEDS", raising=False)
    calls = []
    _app(monkeypatch, calls).get("/live_grid?symbol=AAPL")
    assert calls == [("eodhd", "AAPL.US")]
