# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

import pytest
from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.utils.errors import EmptyDataError, UnauthorizedError

from openbq_massive.models._client import massive_get, massive_get_object
from tests.conftest import run_async

P = "/v3/reference/tickers"


def test_key_only_in_header_never_in_url_or_params(mock_http, massive_credentials):
    calls = mock_http({"results": [{"x": 1}], "status": "OK"})
    rows = run_async(massive_get, massive_credentials, P, {"market": "stocks", "x": None})
    assert rows == [{"x": 1}]
    c = calls[0]
    assert c["url"] == "https://api.massive.com" + P
    assert c["headers"] == {"Authorization": "Bearer PLACEHOLDER"}
    assert "PLACEHOLDER" not in c["url"]
    assert c["params"] == {"market": "stocks"}  # None dropped, no key


def test_next_url_followed_header_only_and_apikey_stripped(mock_http, massive_credentials):
    nxt = "https://api.massive.com/v3/reference/tickers?cursor=abc&apiKey=SECRET"
    calls = mock_http({"results": [{"a": 1}], "next_url": nxt}, {"results": [{"a": 2}]})
    rows = run_async(massive_get, massive_credentials, P, {})
    assert rows == [{"a": 1}, {"a": 2}]
    assert len(calls) == 2
    assert calls[1]["url"] == "https://api.massive.com/v3/reference/tickers?cursor=abc"
    assert "SECRET" not in calls[1]["url"] and "apiKey" not in calls[1]["url"]
    assert calls[1]["headers"] == {"Authorization": "Bearer PLACEHOLDER"}
    assert not calls[1]["params"]


def test_pagination_stops_at_limit_without_fetching_next(mock_http, massive_credentials):
    nxt = "https://api.massive.com/p?cursor=1"
    calls = mock_http(
        {"results": [{"i": 1}, {"i": 2}], "next_url": nxt},
        {"results": [{"i": 3}, {"i": 4}], "next_url": nxt},
        {"results": [{"i": 5}]},
    )
    rows = run_async(massive_get, massive_credentials, P, {}, limit=3)
    assert rows == [{"i": 1}, {"i": 2}, {"i": 3}]
    assert len(calls) == 2


def test_limit_none_follows_all_pages(mock_http, massive_credentials):
    nxt = "https://api.massive.com/p?cursor=1"
    calls = mock_http(
        {"results": [{"i": 1}], "next_url": nxt},
        {"results": [{"i": 2}], "next_url": nxt},
        {"results": [{"i": 3}]},
    )
    rows = run_async(massive_get, massive_credentials, P, {}, limit=None)
    assert [r["i"] for r in rows] == [1, 2, 3]
    assert len(calls) == 3


def test_custom_results_key(mock_http, massive_credentials):
    mock_http({"tickers": [{"t": "A"}]})
    assert run_async(massive_get, massive_credentials, P, results_key="tickers") == [{"t": "A"}]


@pytest.mark.parametrize(
    "body,text",
    [({"error": "NOT_ENTITLED to indices"}, "NOT_ENTITLED"), ({"message": "plan upgrade needed"}, "plan upgrade")],
)
@pytest.mark.parametrize("status", [401, 402, 403])
def test_auth_statuses_map_to_unauthorized(mock_http, massive_credentials, status, body, text):
    mock_http((status, body))
    with pytest.raises(UnauthorizedError) as e:
        run_async(massive_get, massive_credentials, "/v3/snapshot/indices", {})
    assert text in str(e.value) and "/v3/snapshot/indices" in str(e.value)


def test_429_rate_limit(mock_http, massive_credentials):
    mock_http((429, {"error": "slow down"}))
    with pytest.raises(OpenBBError, match="Massive rate limit") as e:
        run_async(massive_get, massive_credentials, P, {})
    assert not isinstance(e.value, UnauthorizedError)


def test_500_maps_to_openbb_error(mock_http, massive_credentials):
    mock_http((500, {}))
    with pytest.raises(OpenBBError, match="500"):
        run_async(massive_get, massive_credentials, P, {})


def test_missing_key_raises_unauthorized_before_request(mock_http):
    calls = mock_http({"results": [{"x": 1}]})
    with pytest.raises(UnauthorizedError, match="MASSIVE_API_KEY"):
        run_async(massive_get, {}, P, {})
    assert calls == []


def test_empty_results_raises_empty_data(mock_http, massive_credentials):
    mock_http({"results": [], "status": "OK"})
    with pytest.raises(EmptyDataError):
        run_async(massive_get, massive_credentials, P, {})


def test_get_object_returns_body_and_allows_non_results(mock_http, massive_credentials):
    calls = mock_http({"status": "OK", "converted": 1.5})
    body = run_async(massive_get_object, massive_credentials, "/v1/conversion/EUR/USD", {"amount": 1, "p": None})
    assert body["converted"] == 1.5
    assert calls[0]["headers"] == {"Authorization": "Bearer PLACEHOLDER"}
    assert calls[0]["params"] == {"amount": 1}


def test_get_object_error_mapping_and_missing_key(mock_http, massive_credentials):
    mock_http((403, {"message": "NOT_ENTITLED"}))
    with pytest.raises(UnauthorizedError, match="NOT_ENTITLED"):
        run_async(massive_get_object, massive_credentials, "/v1/x")
    mock_http((429, {}))
    with pytest.raises(OpenBBError, match="rate limit"):
        run_async(massive_get_object, massive_credentials, "/v1/x")
    with pytest.raises(UnauthorizedError):
        run_async(massive_get_object, {}, "/v1/x")


def test_fetch_seam_returns_status_and_tolerates_non_json(monkeypatch):
    from openbq_massive.models import _client

    class Resp:
        status = 502

        async def json(self, content_type=None):
            raise ValueError("not json")

    async def fake_amake(url, headers, params, response_callback):
        return await response_callback(Resp(), None)

    monkeypatch.setattr(_client, "amake_request", fake_amake)
    assert run_async(_client._fetch, "u", {}, None) == (502, {})


def test_404_unknown_api_key_maps_to_unauthorized(mock_http, massive_credentials):
    mock_http((404, {"message": "Unknown API Key"}))
    with pytest.raises(UnauthorizedError, match="Unknown API Key"):
        run_async(massive_get_object, massive_credentials, "/v1/x")
    mock_http((404, {"message": "Ticker not found"}))
    with pytest.raises(OpenBBError) as e:
        run_async(massive_get_object, massive_credentials, "/v1/x")
    assert not isinstance(e.value, UnauthorizedError)
