# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
import json
import threading

import httpx
import pytest

import app.massive_feed as mf


def _rule(hl, oc):
    return {"consolidated": {"updates_high_low": hl, "updates_open_close": oc}}


def _conditions_payload():
    return {"status": "OK", "results": [
        {"id": 0, "update_rules": _rule(True, True)},
        {"id": 37, "update_rules": _rule(False, False)},
        {"id": 12, "update_rules": _rule(False, False)},
        {"id": 2, "update_rules": _rule(False, False)},
    ]}


def _patch(monkeypatch, handler):
    monkeypatch.setattr(mf, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))


def test_drop_set_is_non_updating_ids(monkeypatch):
    def handler(request):
        assert request.url.host == "api.massive.com"
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=_conditions_payload())
    _patch(monkeypatch, handler)
    assert mf.fetch_trade_drop_codes("K") == frozenset({37, 2})  # 12 (Form T/Extended Hours) is kept


def test_drop_set_empty_on_http_error(monkeypatch):
    _patch(monkeypatch, lambda request: httpx.Response(
        403, json={"status": "NOT_AUTHORIZED", "message": "not entitled"}))
    assert mf.fetch_trade_drop_codes("K") == frozenset()


def test_drop_set_empty_on_transport_error(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("boom")
    _patch(monkeypatch, handler)
    assert mf.fetch_trade_drop_codes("K") == frozenset()


def test_bearer_header_only():
    assert mf._bearer("K") == {"Authorization": "Bearer K"}


def test_follows_next_url_and_resends_header(monkeypatch):
    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers.get("Authorization")))
        if len(seen) == 1:
            return httpx.Response(200, json={
                "results": [{"id": 37, "update_rules": _rule(False, False)}],
                "next_url": "https://api.massive.com/v3/reference/conditions?cursor=abc"})
        return httpx.Response(200, json={"results": [{"id": 2, "update_rules": _rule(False, False)}]})
    _patch(monkeypatch, handler)
    assert mf.fetch_trade_drop_codes("K") == frozenset({37, 2})
    assert len(seen) == 2 and seen[1][0].endswith("cursor=abc")
    assert [h for _, h in seen] == ["Bearer K", "Bearer K"]


def test_next_url_on_other_host_is_not_followed(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return httpx.Response(200, json={
            "results": [{"id": 37, "update_rules": _rule(False, False)}],
            "next_url": "https://evil.example/v3/reference/conditions?cursor=abc"})
    _patch(monkeypatch, handler)
    assert mf.fetch_trade_drop_codes("K") == frozenset({37})
    assert seen == ["api.massive.com"]


def test_condition_pages_are_capped(monkeypatch):
    seen = []

    def handler(request):
        seen.append(1)
        return httpx.Response(200, json={"results": [], "next_url": "https://api.massive.com/x?c=1"})
    _patch(monkeypatch, handler)
    mf.fetch_trade_drop_codes("K")
    assert len(seen) == mf.MAX_CONDITION_PAGES


def test_missing_or_short_update_rules_is_updating(monkeypatch):
    payload = {"results": [
        {"id": 1},
        {"id": 3, "update_rules": {}},
        {"id": 4, "update_rules": {"consolidated": {}}},
        {"id": 5, "update_rules": {"consolidated": {"updates_high_low": False}}},
        {"id": 6, "update_rules": _rule(False, True)},
        {"id": 7, "update_rules": _rule(True, False)},
    ]}
    _patch(monkeypatch, lambda request: httpx.Response(200, json=payload))
    assert mf.fetch_trade_drop_codes("K") == frozenset()


# --- Task 2: WebSocket trade feed ---


class _FakeSocket:
    def __init__(self):
        self.sent, self.closed = [], False

    def send(self, text):
        self.sent.append(json.loads(text))

    def close(self):
        self.closed = True


@pytest.fixture
def fake_socket():
    return _FakeSocket()


def _status(status, **extra):
    return json.dumps([{"ev": "status", "status": status, **extra}])


def test_translate_maps_trade_to_internal_shape():
    ev = {"ev": "T", "sym": "AAPL", "p": 114.125, "s": 100, "t": 1536036818784}
    assert mf.translate(ev, frozenset()) == {"s": "AAPL", "p": 114.125, "v": 100, "t": 1536036818784}


def test_translate_keeps_trade_with_no_conditions():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "t": 1536036818784}
    assert mf.translate(ev, frozenset({37}))["p"] == 10.0


def test_translate_drops_trade_all_codes_non_updating():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [37], "t": 1}
    assert mf.translate(ev, frozenset({37})) is None


def test_translate_drops_trade_if_any_code_is_non_updating():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [37, 0], "t": 1}
    assert mf.translate(ev, frozenset({37})) is None


def test_translate_keeps_extended_hours_trade():
    ev = {"ev": "T", "sym": "AAPL", "p": 10.0, "s": 1, "c": [12], "t": 1}
    assert mf.translate(ev, frozenset({37})) is not None  # 12 is never in the DROP set


def test_translate_ignores_non_trade_events():
    assert mf.translate({"ev": "status", "status": "connected"}, frozenset()) is None


def test_translate_rejects_missing_sym_or_price():
    assert mf.translate({"ev": "T", "p": 1.0, "s": 1, "t": 1}, frozenset()) is None
    assert mf.translate({"ev": "T", "sym": "A", "s": 1, "t": 1}, frozenset()) is None


def test_ms_and_seconds_timestamps_normalise_identically():
    # The brief's "lands on now" assertion cannot hold: 1536036818784 ms is Sep 2018.
    # What matters is t passes through and tick_time reads ms and seconds as the same instant.
    from app.quotes import tick_time
    ms = mf.translate({"ev": "T", "sym": "A", "p": 1.0, "s": 1, "t": 1536036818784}, frozenset())
    sec = mf.translate({"ev": "T", "sym": "A", "p": 1.0, "s": 1, "t": 1536036818}, frozenset())
    assert ms["t"] == 1536036818784 and sec["t"] == 1536036818
    assert tick_time(ms["t"]).year == tick_time(sec["t"]).year == 2018
    assert abs(tick_time(ms["t"]) - tick_time(sec["t"])).total_seconds() < 1


def test_is_connection_limit_true_on_max_connections():
    assert mf.is_connection_limit({"ev": "status", "status": "max_connections", "message": "Maximum number of connections exceeded."}) is True


def test_is_connection_limit_false_on_normal_status():
    assert mf.is_connection_limit({"ev": "status", "status": "connected"}) is False


def test_on_message_appends_translated_rows(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._drop = frozenset({37})
    c._on_message(None, mf.json.dumps([
        {"ev": "T", "sym": "AAPL", "p": 1.0, "s": 5, "t": 1},
        {"ev": "T", "sym": "AAPL", "p": 2.0, "s": 1, "c": [37], "t": 2},
    ]))
    assert c.data_list == [{"s": "AAPL", "p": 1.0, "v": 5, "t": 1}]


def test_on_message_ignores_garbage(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    for raw in ("not json", "42", json.dumps(["x", None, {"ev": "T"}])):
        c._on_message(fake_socket, raw)
    assert c.data_list == [] and c.stopped_reason is None


def test_auth_then_subscribe_sequence(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL", "MSFT"])
    c._on_open(fake_socket)
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "connected"}]))
    assert fake_socket.sent[0] == {"action": "auth", "params": "K"}
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_success"}]))
    assert fake_socket.sent[1] == {"action": "subscribe", "params": "T.AAPL,T.MSFT"}
    assert c.running is True


def test_resubscribes_after_transient_close(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    for _ in range(2):  # the server sends `connected` again on every (re)connect
        c._on_open(fake_socket)
        c._on_message(fake_socket, _status("connected"))
        c._on_message(fake_socket, _status("auth_success"))
        c._on_close(fake_socket, 1006, "abnormal")
    assert [f["action"] for f in fake_socket.sent] == ["auth", "subscribe", "auth", "subscribe"]
    assert c.stopped_reason is None and fake_socket.closed is False


def test_connection_limit_stops_and_sets_reason(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "max_connections", "message": "x"}]))
    assert c.running is False and c.stopped_reason == "max_connections"
    assert fake_socket.closed is True


def test_auth_failed_is_terminal(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_failed", "message": "x"}]))
    assert c.running is False and c.stopped_reason == "auth_failed"
    assert fake_socket.closed is True


def test_transient_close_keeps_running_for_reconnect(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._authed = True
    c._on_close(fake_socket, 1006, "abnormal")
    assert c.stopped_reason is None  # run_forever(reconnect=...) retries; not terminal
    assert c.running is False


def test_on_error_logs_class_name_only(caplog):
    c = mf.MassiveFeedClient("SECRETKEY", "us", ["AAPL"])
    with caplog.at_level("WARNING", logger="live-grid"):
        c._on_error(None, ConnectionError("wss://x/?key=SECRETKEY"))
    assert "ConnectionError" in caplog.text
    assert "SECRETKEY" not in caplog.text and "wss://" not in caplog.text
    assert "SECRETKEY" not in repr(c)


class _FakeApp:
    """Stands in for websocket.WebSocketApp: run_forever blocks until close()."""
    instances = []

    def __init__(self, url, **callbacks):
        self.url, self.callbacks, self.reconnect = url, callbacks, None
        self.done = threading.Event()
        _FakeApp.instances.append(self)

    def run_forever(self, reconnect=None, **_):
        self.reconnect = reconnect
        self.callbacks["on_open"](self)
        self.done.wait(10)

    def close(self, **_):
        self.done.set()


@pytest.fixture
def fake_app(monkeypatch):
    _FakeApp.instances = []
    monkeypatch.setattr(mf.websocket, "WebSocketApp", _FakeApp)
    monkeypatch.setattr(mf, "fetch_trade_drop_codes", lambda key: frozenset({37}))
    return _FakeApp


def test_start_runs_thread_and_stop_ends_it(fake_app):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()
    app = fake_app.instances[0]
    assert app.url == "wss://socket.massive.com/stocks" and app.reconnect
    assert c._drop == frozenset({37})
    c._thread.join(0.2)  # let on_open run
    assert c._thread.is_alive() and c.running is True
    c.stop()
    assert not c._thread.is_alive() and c.running is False
    c.stop()  # idempotent


def test_start_does_no_network_on_calling_thread(fake_app, monkeypatch):
    threads = []
    monkeypatch.setattr(mf, "fetch_trade_drop_codes",
                        lambda key: threads.append(threading.current_thread()) or frozenset({37}))
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()
    c._thread.join(0.2)
    c.stop()
    assert threads == [c._thread] and c._drop == frozenset({37})


def test_stop_during_condition_fetch_never_connects(fake_app, monkeypatch):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    monkeypatch.setattr(mf, "fetch_trade_drop_codes",
                        lambda key: setattr(c, "_stopping", True) or frozenset())
    ran = []
    monkeypatch.setattr(fake_app, "run_forever", lambda self, **kw: ran.append(1), raising=False)
    c.start()
    c._thread.join(1)
    assert not c._thread.is_alive() and ran == []


def test_stop_before_start_is_safe():
    mf.MassiveFeedClient("K", "us", ["AAPL"]).stop()


def test_stop_survives_close_error(fake_app):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()
    app = fake_app.instances[0]
    real_close = app.close

    def boom(**_):
        real_close()
        raise RuntimeError("x")
    app.close = boom
    c.stop()  # must not raise, thread still ends
    assert not c._thread.is_alive()


def _mount(monkeypatch, handler):
    monkeypatch.setattr(mf, "_async_client",
                        lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_recent_minutes_parses_massive_bars(monkeypatch):
    import asyncio
    payload = {"status": "OK", "results": [
        {"t": 1536036780000, "o": 1.0, "h": 2.0, "l": 0.5, "c": 1.5, "v": 10},
        {"t": 1536036840000, "o": 1.5, "h": 2.5, "l": 1.0, "c": 2.0, "v": 20}]}

    def handler(request):
        assert "/minute/" in request.url.path
        assert request.headers["Authorization"] == "Bearer K"
        assert "apiKey" not in str(request.url)
        return httpx.Response(200, json=payload)
    _mount(monkeypatch, handler)
    rows = asyncio.run(mf.recent_minutes("AAPL", "K"))
    assert len(rows) == 2 and rows[0]["close"] == 1.5 and rows[0]["volume"] == 10
    assert rows[0]["date"].minute == 53  # 1536036780000 ms -> 04:53:00 UTC


def test_recent_minutes_drops_forming_minute_and_incomplete_rows(monkeypatch):
    import asyncio
    monkeypatch.setattr(mf, "_now_ms", lambda: 1536036870000)  # 10s into the 04:54 minute
    payload = {"results": [
        {"t": 1536036780000, "o": 1, "h": 1, "l": 1, "c": 1, "v": 1},
        {"t": 1536036840000, "o": 2, "h": 2, "l": 2, "c": 2, "v": 2},   # forming
        {"t": 1536036720000, "o": 3, "h": 3, "l": 3, "v": 3}]}          # no close
    _mount(monkeypatch, lambda request: httpx.Response(200, json=payload))
    rows = asyncio.run(mf.recent_minutes("AAPL", "K"))
    assert [r["close"] for r in rows] == [1]


def test_recent_minutes_errors_never_carry_key_or_url(monkeypatch):
    import asyncio
    _mount(monkeypatch, lambda request: httpx.Response(403, json={}))
    with pytest.raises(RuntimeError) as err:
        asyncio.run(mf.recent_minutes("AAPL", "SECRETK"))
    assert "403" in str(err.value) and "SECRETK" not in str(err.value) and "http" not in str(err.value)

    def boom(request):
        raise httpx.ConnectError("https://x/?k=SECRETK")
    _mount(monkeypatch, boom)
    with pytest.raises(RuntimeError) as err:
        asyncio.run(mf.recent_minutes("AAPL", "SECRETK"))
    assert "ConnectError" in str(err.value) and "SECRETK" not in str(err.value)


def test_recent_minutes_empty_key_raises():
    import asyncio
    with pytest.raises(RuntimeError, match="MASSIVE_API_KEY is not set"):
        asyncio.run(mf.recent_minutes("AAPL", ""))


@pytest.mark.network
def test_live_massive_trades_during_market_hours():
    # Opens the key's single stock WebSocket: run alone, with nothing else using that key.
    import os
    import time
    c = mf.MassiveFeedClient(os.environ["MASSIVE_API_KEY"], "us", ["AAPL"])
    c.start()
    try:
        deadline = time.time() + 30
        while time.time() < deadline and not c.data_list and c.stopped_reason is None:
            time.sleep(0.5)
        assert c.stopped_reason is None, f"feed stopped: {c.stopped_reason}"
        assert c.running and c.data_list, "no trades within 30s (market closed or not entitled)"
        row = c.data_list[0]
        assert set(row) == {"s", "p", "v", "t"} and row["s"] == "AAPL"
    finally:
        c.stop()


@pytest.mark.network
def test_live_condition_codes_have_update_rules():
    import os
    drop = mf.fetch_trade_drop_codes(os.environ["MASSIVE_API_KEY"])
    assert 37 in drop and 2 in drop and 12 not in drop  # odd lot and average price dropped, extended hours kept
