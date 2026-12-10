# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Stock technical-indicator fetchers (mocked HTTP)."""

from datetime import datetime, timezone
from pathlib import Path

import pytest

from openbq_massive import massive_provider
from openbq_massive.models.technical import (
    MassiveEmaFetcher,
    MassiveMacdFetcher,
    MassiveRsiFetcher,
    MassiveSmaFetcher,
)
from tests.conftest import run_async

TS = 1517562000016
WHEN = datetime.fromtimestamp(TS / 1000, tz=timezone.utc)


def _run(fetcher, params, creds):
    return run_async(fetcher.fetch_data, params, creds)


@pytest.mark.parametrize(
    ("fetcher", "path"),
    [(MassiveSmaFetcher, "sma"), (MassiveEmaFetcher, "ema"), (MassiveRsiFetcher, "rsi")],
)
def test_single_value_indicators(fetcher, path, mock_http, massive_credentials):
    calls = mock_http({"results": {"values": [{"timestamp": TS, "value": 140.139}]}})
    (r,) = _run(fetcher, {"symbol": "AAPL", "window": 20, "timespan": "day", "series_type": "close",
                          "adjusted": False, "start_date": "2024-01-01"}, massive_credentials)
    assert calls[0]["url"].endswith(f"/v1/indicators/{path}/AAPL")
    p = calls[0]["params"]
    assert (p["window"], p["timespan"], p["series_type"], p["adjusted"]) == (20, "day", "close", "false")
    assert p["timestamp.gte"] == "2024-01-01"
    assert (r.date, r.value) == (WHEN, 140.139)


def test_macd(mock_http, massive_credentials):
    calls = mock_http({"results": {"values": [{"timestamp": TS, "value": 145.36, "signal": 106.98, "histogram": 38.38}]}})
    (r,) = _run(MassiveMacdFetcher, {"symbol": "AAPL", "short_window": 12, "long_window": 26, "signal_window": 9}, massive_credentials)
    assert calls[0]["url"].endswith("/v1/indicators/macd/AAPL")
    assert calls[0]["params"]["signal_window"] == 9 and "window" not in calls[0]["params"]
    assert (r.value, r.signal, r.histogram) == (145.36, 106.98, 38.38)


def test_empty_values_raise(mock_http, massive_credentials):
    from openbb_core.provider.utils.errors import EmptyDataError

    mock_http({"results": {"values": []}})
    with pytest.raises(EmptyDataError):
        _run(MassiveSmaFetcher, {"symbol": "AAPL"}, massive_credentials)


def test_registered_and_doc_endpoints_in_fixture():
    known = set((Path(__file__).parent / "fixtures" / "massive_docs_endpoints.txt").read_text().split())
    for key, name in [("MassiveSma", "simple-moving-average"), ("MassiveEma", "exponential-moving-average"),
                      ("MassiveRsi", "relative-strength-index"), ("MassiveMacd", "moving-average-convergence-divergence")]:
        f = massive_provider.fetcher_dict[key]
        assert f.doc_endpoints == (f"rest/stocks/technical-indicators/{name}",)
        assert set(f.doc_endpoints) <= known


@pytest.mark.parametrize("symbol", ["X:BTCUSD", "C:EURUSD", "I:SPX", "O:AAPL251219C00200000"])
def test_non_stock_symbol_rejected(symbol, mock_http, massive_credentials):
    from openbb_core.app.model.abstract.error import OpenBBError

    calls = mock_http({"results": {"values": []}})
    with pytest.raises(OpenBBError):
        _run(MassiveSmaFetcher, {"symbol": symbol}, massive_credentials)
    assert not calls
