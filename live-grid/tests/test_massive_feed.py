# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
import httpx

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
