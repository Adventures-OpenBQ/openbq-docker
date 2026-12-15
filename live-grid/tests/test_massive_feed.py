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


def test_wildcard_subscribes_to_every_trade(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], wildcard=True)
    c._on_open(fake_socket)
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "connected"}]))
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_success"}]))
    assert fake_socket.sent[1] == {"action": "subscribe", "params": "T.*"}
    c._on_message(fake_socket, mf.json.dumps([{"ev": "T", "sym": "ZZZ", "p": 1.5, "s": 10, "t": 1}]))
    assert c.data_list == [{"s": "ZZZ", "p": 1.5, "v": 10, "t": 1}]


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


def test_owner_connection_limit_is_not_terminal(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], owner=True)
    c._on_message(fake_socket, _status("connected"))
    c._on_message(fake_socket, _status("auth_success"))
    c._on_message(fake_socket, _status("max_connections", message="Maximum number of websocket connections exceeded."))
    assert c.running is False and c.stopped_reason is None  # _run reconnects; not terminal
    assert fake_socket.closed is True
    assert json.loads(c.message)["status"] == "max_connections"


def test_owner_auth_success_clears_the_connection_limit(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], owner=True)
    c._on_message(fake_socket, _status("max_connections", message="x"))
    c._on_close(fake_socket, 1008, "")
    c._on_open(fake_socket)
    c._on_message(fake_socket, _status("connected"))
    assert json.loads(c.message)["status"] == "max_connections"  # still refused until re-auth
    c._on_message(fake_socket, _status("auth_success"))
    assert c.running is True and c.stopped_reason is None
    assert "status" not in json.loads(c.message)


def test_auth_failed_is_terminal(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._on_message(fake_socket, mf.json.dumps([{"ev": "status", "status": "auth_failed", "message": "x"}]))
    assert c.running is False and c.stopped_reason == "auth_failed"
    assert fake_socket.closed is True


def test_transient_close_keeps_running_for_reconnect(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c._authed = True
    c._on_close(fake_socket, 1006, "abnormal")
    assert c.stopped_reason is None  # _run reconnects; not terminal
    assert c.running is False


def test_running_is_true_only_while_connected_and_authed(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    for _ in range(2):  # first connect, then a reconnect
        c._on_open(fake_socket)
        c._on_message(fake_socket, _status("connected"))
        assert c.running is False  # socket open, not yet authenticated
        c._on_message(fake_socket, _status("auth_success"))
        assert c.running is True
        c._on_close(fake_socket, 1006, "abnormal")  # every drop ends in on_close (no library reconnect)
        assert c.running is False


def test_on_error_logs_class_name_only(caplog):
    c = mf.MassiveFeedClient("SECRETKEY", "us", ["AAPL"])
    with caplog.at_level("WARNING", logger="live-grid"):
        c._on_error(None, ConnectionError("wss://x/?key=SECRETKEY"))
    assert "ConnectionError" in caplog.text
    assert "SECRETKEY" not in caplog.text and "wss://" not in caplog.text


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
    assert app.url == "wss://socket.massive.com/stocks"
    c._thread.join(0.2)  # let the drop-set fetch and on_open run
    assert c._drop == frozenset({37})
    assert c._thread.is_alive()
    c.stop()
    assert not c._thread.is_alive() and c.running is False
    c.stop()  # idempotent


def test_start_fetches_the_drop_set_off_the_calling_thread(fake_app, monkeypatch):
    release, callers = threading.Event(), []

    def slow_fetch(key):
        callers.append(threading.current_thread())
        release.wait(5)
        return frozenset({37})
    monkeypatch.setattr(mf, "fetch_trade_drop_codes", slow_fetch)
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()  # returns while the fetch is still blocked
    assert threading.current_thread() not in callers and not release.is_set()
    release.set()
    c._thread.join(0.5)
    assert c._drop == frozenset({37}) and callers == [c._thread]
    c.stop()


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


@pytest.fixture
def dropping_app(fake_app, monkeypatch):
    """A server that accepts, authenticates and then drops each connection (the silent-drop
    ping-pong). trade_on(run) says whether that connection delivers a kept trade first; from run
    `hold_from` on the connection stays up until close()."""
    monkeypatch.setattr(mf, "RECONNECT_SECONDS", 0)

    class App(_FakeApp):
        runs, hold_from = 0, None
        trade_on = staticmethod(lambda run: False)

        def send(self, text):
            pass

        def run_forever(self, **_):
            App.runs += 1
            cb = self.callbacks
            cb["on_open"](self)
            cb["on_message"](self, _status("connected"))
            cb["on_message"](self, _status("auth_success"))
            if App.trade_on(App.runs):
                cb["on_message"](self, json.dumps([{"ev": "T", "sym": "AAPL", "p": 1.0, "s": 1, "t": 1}]))
            if App.hold_from is not None and App.runs >= App.hold_from:
                self.done.wait(10)
            cb["on_close"](self, 1006, "abnormal")
    monkeypatch.setattr(mf.websocket, "WebSocketApp", App)
    return App


def test_reconnect_limit_stops_the_client(dropping_app):
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()
    c._thread.join(2)
    assert not c._thread.is_alive()
    assert dropping_app.runs == mf.RECONNECT_LIMIT + 1  # the first connect, then the reconnects
    assert c.stopped_reason == "reconnect_limit" and c.running is False
    assert json.loads(c.message)["status"] == "reconnect_limit"


def test_owner_knocked_off_repeatedly_hits_the_reconnect_limit(dropping_app, monkeypatch):
    class Kicked(dropping_app):
        def run_forever(self, **_):
            Kicked.runs += 1
            cb = self.callbacks
            cb["on_open"](self)
            cb["on_message"](self, _status("connected"))
            cb["on_message"](self, _status("auth_success"))
            cb["on_message"](self, _status("max_connections", message="x"))  # closes the socket
            cb["on_close"](self, 1008, "")
    Kicked.runs = 0
    monkeypatch.setattr(mf.websocket, "WebSocketApp", Kicked)
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], owner=True)
    c.start()
    c._thread.join(2)
    assert not c._thread.is_alive()
    assert Kicked.runs == mf.RECONNECT_LIMIT + 1  # reconnected after each refusal, then capped
    assert c.stopped_reason == "reconnect_limit" and c.running is False


def _fighting_app(base, clock, stable_on=lambda run: False):
    """Two owners in market hours: each connection signs in, gets a kept trade, and is then
    knocked off by the other owner. On runs where stable_on(run), it first stays signed in
    past the stability window. From run `hold_from` on the connection stays up until close()."""
    class Fight(base):
        runs, hold_from = 0, None

        def run_forever(self, **_):
            self.done.clear()  # the knock-off's ws.close() set it on the previous run
            Fight.runs += 1
            cb = self.callbacks
            cb["on_open"](self)
            cb["on_message"](self, _status("connected"))
            cb["on_message"](self, _status("auth_success"))
            cb["on_message"](self, json.dumps([{"ev": "T", "sym": "AAPL", "p": 1.0, "s": 1, "t": 1}]))
            if Fight.hold_from is not None and Fight.runs >= Fight.hold_from:
                self.done.wait(10)
            else:
                if stable_on(Fight.runs):
                    clock["now"] += mf.OWNER_STABLE_SECONDS + 1
                cb["on_message"](self, _status("max_connections", message="x"))  # closes the socket
            cb["on_close"](self, 1008, "")
    return Fight


def test_two_owners_trading_still_hit_the_knock_off_limit(dropping_app, monkeypatch):
    clock = {"now": 1000.0}
    monkeypatch.setattr(mf, "_monotonic", lambda: clock["now"])
    Fight = _fighting_app(dropping_app, clock)
    monkeypatch.setattr(mf.websocket, "WebSocketApp", Fight)
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], owner=True)
    c.start()
    c._thread.join(2)
    c.stop()  # ends a fight the cap did not stop, so the asserts below fail cleanly
    assert Fight.runs == mf.RECONNECT_LIMIT + 1  # retook the socket RECONNECT_LIMIT times, then stopped
    assert c.stopped_reason == "reconnect_limit" and c.running is False
    msg = json.loads(c.message)
    assert msg["status"] == "reconnect_limit" and "LIVE_GRID_MASSIVE_OWNER" in msg["message"]


def test_a_stable_owner_connection_restarts_the_knock_off_count(dropping_app, monkeypatch):
    import time
    clock = {"now": 1000.0}
    monkeypatch.setattr(mf, "_monotonic", lambda: clock["now"])
    Fight = _fighting_app(dropping_app, clock, stable_on=lambda run: run % 3 == 0)
    Fight.hold_from = 3 * mf.RECONNECT_LIMIT
    monkeypatch.setattr(mf.websocket, "WebSocketApp", Fight)
    c = mf.MassiveFeedClient("K", "us", ["AAPL"], owner=True)
    c.start()
    deadline = time.time() + 2
    while Fight.runs < Fight.hold_from and time.time() < deadline:
        time.sleep(0.01)
    try:
        assert Fight.runs == Fight.hold_from and c.stopped_reason is None and c.running is True
    finally:
        c.stop()


def test_a_kept_trade_resets_the_reconnect_count(dropping_app):
    import time
    dropping_app.trade_on = staticmethod(lambda run: run % 3 == 0)
    dropping_app.hold_from = 3 * mf.RECONNECT_LIMIT
    c = mf.MassiveFeedClient("K", "us", ["AAPL"])
    c.start()
    deadline = time.time() + 2
    while dropping_app.runs < dropping_app.hold_from and time.time() < deadline:
        time.sleep(0.01)
    assert dropping_app.runs == dropping_app.hold_from and c.stopped_reason is None
    assert c._thread.is_alive() and c.running is True
    c.stop()
    assert not c._thread.is_alive() and c.running is False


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


# --- Massive refusals through FeedManager's refusal tracking ---


class TestMassiveRefusal:
    """The real client, unstarted (no network), fed status frames through its own _on_message."""

    KEY = "synthetic_massive_key_only_for_tests"
    CLOSED = __import__("datetime").datetime(2026, 9, 2, 2, 0, tzinfo=__import__("datetime").timezone.utc)

    def make(self, monkeypatch, owner=False):
        import asyncio

        from app.feeds import FeedManager
        from app.quotes import QuoteTable
        monkeypatch.setattr(mf.MassiveFeedClient, "start", lambda self: None)
        built = []

        def factory(api_key, feed, symbols):
            built.append(mf.MassiveFeedClient(self.KEY, feed, symbols, owner=owner))
            return built[-1]

        t = {"now": 1000.0}
        m = FeedManager("eodhd-key", QuoteTable(), client_factory=factory, rebuild_delay=0.0,
                        clock=lambda: t["now"])
        m.register("c1", ["AAPL", "MSFT"])
        asyncio.run(m._sync_feeds())
        return m, t, built

    def test_auth_failed_is_refused_with_one_warning_and_no_key(self, monkeypatch, fake_socket, caplog):
        m, _, built = self.make(monkeypatch)
        c = built[0]
        with caplog.at_level("INFO", logger="live-grid"):
            c._on_message(fake_socket, _status("connected", message="Connected Successfully"))
            m._drain_all()
            c._on_message(fake_socket, _status("auth_failed", message=f"authentication failed: {self.KEY}"))
            for _ in range(3):
                m._drain_all()
        refused = m.status()["us"]["refused"]
        assert refused and "authentication failed" in refused and self.KEY not in refused
        warnings = [r for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 1 and "refused" in warnings[0].getMessage()
        assert self.KEY not in caplog.text and "wss://" not in caplog.text
        assert fake_socket.closed and c.stopped_reason == "auth_failed"

    def test_max_connections_is_terminal_refused_and_not_rebuilt(self, monkeypatch, fake_socket, caplog):
        import asyncio

        import app.feeds as feeds_mod
        m, t, built = self.make(monkeypatch)
        built[0]._on_message(fake_socket, _status("max_connections", message="Maximum number of connections exceeded."))
        with caplog.at_level("WARNING", logger="live-grid"):
            m._drain_all()
            m._rebuild_pending = False
            t["now"] += feeds_mod.STALE_AFTER + 1
            asyncio.run(m._check_liveness(when=self.CLOSED))
            asyncio.run(m._sync_feeds())
            m._drain_all()
        assert len(built) == 1 and m._clients["us"] is built[0]
        st = m.status()["us"]
        assert st["refused"] == "Maximum number of connections exceeded."
        assert st["stopped_reason"] == "max_connections" and st["running"] is False
        assert [r.levelname for r in caplog.records] == ["WARNING"]
        text = caplog.records[0].getMessage()
        assert "another connection" in text and "restart" in text and "watchlist" in text

    def test_owner_max_connections_is_refused_until_it_re_authenticates(self, monkeypatch, fake_socket, caplog):
        m, _, built = self.make(monkeypatch, owner=True)
        c = built[0]
        with caplog.at_level("INFO", logger="live-grid"):
            c._on_message(fake_socket, _status("max_connections", message="Maximum number of connections exceeded."))
            m._drain_all()
            m._drain_all()
            st = m.status()["us"]
            assert st["refused"] == "Maximum number of connections exceeded."
            assert st["stopped_reason"] is None and st["running"] is False
            c._on_message(fake_socket, _status("connected"))
            c._on_message(fake_socket, _status("auth_success"))
            m._drain_all()
        assert m.status()["us"]["refused"] is None and m.status()["us"]["running"] is True
        warnings = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
        assert len(warnings) == 1 and "LIVE_GRID_MASSIVE_OWNER" in warnings[0] and "restart" not in warnings[0]
        # Only the sign-in succeeded: the line must not claim ticks are arriving.
        infos = [r.getMessage() for r in caplog.records if r.levelname == "INFO"]
        assert infos == ["us feed recovered: the vendor accepted the connection again or a trade arrived"]

    def test_owner_fight_stop_is_refused_and_rebuilt_with_a_fresh_count(self, monkeypatch, dropping_app):
        import asyncio

        import app.feeds as feeds_mod
        clock = {"now": 1000.0}
        monkeypatch.setattr(mf, "_monotonic", lambda: clock["now"])
        Fight = _fighting_app(dropping_app, clock)
        m, t, built = self.make(monkeypatch, owner=True)
        c = built[0]
        c._ws = Fight(mf.MASSIVE_WS, on_open=c._on_open, on_message=c._on_message,
                      on_error=c._on_error, on_close=c._on_close)
        runner = threading.Thread(target=c._run, daemon=True)  # the real reconnect loop
        runner.start()
        runner.join(2)
        c.stop()  # ends a fight the cap did not stop, so the asserts below fail cleanly
        m._drain_all()
        st = m.status()["us"]
        assert st["stopped_reason"] == "reconnect_limit" and "LIVE_GRID_MASSIVE_OWNER" in st["refused"]
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.CLOSED))
        asyncio.run(m._sync_feeds())
        assert len(built) == 2 and built[1]._knockoffs == 0  # the next round starts a fresh count

    def test_auth_failed_is_still_rebuilt_every_stale_period(self, monkeypatch, fake_socket):
        import asyncio

        import app.feeds as feeds_mod
        m, t, built = self.make(monkeypatch)
        built[0]._on_message(fake_socket, _status("auth_failed", message="authentication failed"))
        m._drain_all()
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.CLOSED))
        asyncio.run(m._sync_feeds())
        assert len(built) == 2

    def test_reconnect_limit_is_refused_once_and_rebuilt(self, monkeypatch, dropping_app, caplog):
        import asyncio

        import app.feeds as feeds_mod
        m, t, built = self.make(monkeypatch)
        c = built[0]
        c._ws = dropping_app(mf.MASSIVE_WS, on_open=c._on_open, on_message=c._on_message,
                             on_error=c._on_error, on_close=c._on_close)
        c._run()  # the real reconnect loop, on this thread
        with caplog.at_level("WARNING", logger="live-grid"):
            for _ in range(3):
                m._drain_all()
        assert c.stopped_reason == "reconnect_limit"
        assert m.status()["us"]["refused"] and m.status()["us"]["stopped_reason"] == "reconnect_limit"
        assert [r.levelname for r in caplog.records] == ["WARNING"] and "refused" in caplog.text
        t["now"] += feeds_mod.STALE_AFTER + 1
        asyncio.run(m._check_liveness(when=self.CLOSED))
        asyncio.run(m._sync_feeds())
        assert len(built) == 2

    def test_a_subscribe_error_is_refused_but_keeps_the_socket(self, monkeypatch, fake_socket):
        m, _, built = self.make(monkeypatch)
        built[0]._on_message(fake_socket, _status("error", message="not entitled to T.MSFT"))
        m._drain_all()
        assert m.status()["us"]["refused"] == "not entitled to T.MSFT"
        assert not fake_socket.closed and built[0].stopped_reason is None

    def test_connect_auth_and_subscribe_acks_are_not_refusals(self, monkeypatch, fake_socket, caplog):
        m, _, built = self.make(monkeypatch)
        with caplog.at_level("INFO", logger="live-grid"):
            for status in ("connected", "auth_success", "success"):
                built[0]._on_message(fake_socket, _status(status, message="ok"))
                m._drain_all()
        assert m.status()["us"]["refused"] is None and not caplog.records

    def test_a_trade_after_a_refusal_clears_it(self, monkeypatch, fake_socket, caplog):
        m, _, built = self.make(monkeypatch)
        built[0]._on_message(fake_socket, _status("error", message="x"))
        m._drain_all()
        built[0]._on_message(fake_socket, json.dumps([{"ev": "T", "sym": "AAPL", "p": 1.0, "s": 1, "t": 1}]))
        with caplog.at_level("INFO", logger="live-grid"):
            m._drain_all()
        assert m.status()["us"]["refused"] is None and "recovered" in caplog.text

    def test_refused_us_symbols_are_listed_in_subscriptions(self, monkeypatch, fake_socket):
        m, _, built = self.make(monkeypatch)
        built[0]._on_message(fake_socket, _status("auth_failed", message="authentication failed"))
        m._drain_all()
        assert sorted(s for st in m.status().values() if st["refused"] for s in st["symbols"]) == ["AAPL", "MSFT"]


# --- Share classes: live-grid's BRK-B is Massive's BRK.B on the wire ---


_SYMBOL_PAIRS = [("AAPL", "AAPL"), ("BRK-B", "BRK.B"), ("BF-A", "BF.A"),
                 ("BAC-PL", "BACpL"), ("WFC-PZ", "WFCpZ"), ("XYZ-P", "XYZp")]


@pytest.mark.parametrize("stack,massive", _SYMBOL_PAIRS)
def test_symbol_spelling_round_trips(stack, massive):
    assert mf.to_massive(stack) == massive
    assert mf.from_massive(massive) == stack


def test_share_class_subscribes_in_massive_form(fake_socket):
    c = mf.MassiveFeedClient("K", "us", ["AAPL", "BRK-B"])
    c._on_message(fake_socket, _status("connected"))
    c._on_message(fake_socket, _status("auth_success"))
    assert fake_socket.sent[1] == {"action": "subscribe", "params": "T.AAPL,T.BRK.B"}


def test_inbound_share_class_trade_updates_the_dash_row(monkeypatch):
    import asyncio

    from app.feeds import FeedManager
    from app.quotes import QuoteTable
    monkeypatch.setattr(mf.MassiveFeedClient, "start", lambda self: None)
    built = []
    m = FeedManager("k", QuoteTable(), rebuild_delay=0.0,
                    client_factory=lambda k, f, s: built.append(mf.MassiveFeedClient("K", f, s)) or built[-1])
    m.register("c1", ["BRK-B"])
    asyncio.run(m._sync_feeds())
    built[0]._on_message(None, json.dumps([{"ev": "T", "sym": "BRK.B", "p": 480.5, "s": 3, "t": 1}]))
    m._drain_all()
    assert m.pop_dirty("c1") == {"BRK-B"}


def test_recent_minutes_url_carries_massive_share_class(monkeypatch):
    import asyncio
    seen = []
    _mount(monkeypatch, lambda request: seen.append(request.url.path) or httpx.Response(200, json={"results": []}))
    asyncio.run(mf.recent_minutes("BRK-B", "K"))
    assert seen[0].startswith("/v2/aggs/ticker/BRK.B/range/1/minute/")


def test_snapshot_url_carries_massive_share_class(monkeypatch):
    seen = []
    _patch(monkeypatch, lambda request: seen.append(request.url.path) or httpx.Response(200, json={"ticker": {}}))
    mf.MassiveSnapshotClient("K").get_live_stock_prices(ticker="BRK-B.US")
    assert seen == ["/v2/snapshot/locale/us/markets/stocks/tickers/BRK.B"]


def test_stack_history_sends_massive_share_class(monkeypatch):
    import asyncio

    import app.openbb_client as oc
    monkeypatch.setattr(oc, "FEED_VENDORS", oc.parse_feeds("us=massive"))
    seen = []
    real = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real(**kw, transport=httpx.MockTransport(
        lambda request: seen.append(request.url) or httpx.Response(200, json={"results": []}))))
    asyncio.run(oc.fetch_series("BRK-B", "1d", "2026-01-02", "2026-01-09"))
    assert seen[0].path == "/api/v1/massive/equity/price/historical"
    assert seen[0].params["symbol"] == "BRK.B" and seen[0].params["provider"] == "massive"
