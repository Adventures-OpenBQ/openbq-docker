# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Build gate: real V5 discovery/query execution with the SDK boundary stubbed."""

from importlib import metadata
from unittest.mock import patch

import pandas as pd
import yfinance as yf
from fastapi.testclient import TestClient
from openbb import obb
from openbb_core.api.rest_api import app
from openbb_platform_api.service.widgets_service import get_widgets_json

from openbb_yfinance.utils import screener_presets
from openbb_yfinance.utils.helpers import PREDEFINED_SCREENERS

assert metadata.version("openbb-core") == "2.0.1"
assert metadata.version("openbb-platform-api") == "2.0.1"
assert metadata.version("openbb-yfinance") == "2.1.0"
assert metadata.version("openbq-yfinance-compat") == "1.0.2"
assert metadata.version("yfinance") == "1.8.0"
assert metadata.version("curl_cffi") == "0.17.0"
try:
    metadata.version("openbq-yfinance")
except metadata.PackageNotFoundError:
    pass
else:
    raise AssertionError("Superseded OpenBQ yfinance provider installed")

widgets = get_widgets_json(False, app.openapi(), [], app=app)
# Directory order is filesystem-dependent. Only the bundled prefix is alphabetical.
preset_dir = screener_presets._DEFAULT_PRESETS_DIR
entries = sorted(preset_dir.iterdir())
names = [p.stem for p in entries if p.suffix == ".ini" and not p.stem.startswith("_")]
assert len(names) == 10
for order in (entries, entries[::-1]):
    with patch.object(type(preset_dir), "iterdir", return_value=iter(order)):
        assert list(screener_presets.get_bundled_presets()) == names, "Unstable bundled preset order"
preset = next(p for p in widgets["equity_screener_yfinance_obb"]["params"] if p["paramName"] == "preset")
assert preset["value"] is None
assert preset["options"] == [{"label": name, "value": name} for name in names + PREDEFINED_SCREENERS]

expected = [
    "yfinance_equity_historical_yfinance_obb",
    "yfinance_fundamental_income_yfinance_obb",
    "yfinance_fundamental_balance_yfinance_obb",
    "yfinance_fundamental_cash_yfinance_obb",
]
assert all(k in widgets for k in expected)
# The image installs openbb-derivatives and openbb-equity, so Yahoo is also a provider on the
# standard option-chain and statement routes supplied by the Danglewood provider.
standard = [
    "derivatives_options_chains_yfinance_obb",
    "equity_fundamental_income_yfinance_obb",
    "equity_fundamental_balance_yfinance_obb",
    "equity_fundamental_cash_yfinance_obb",
]
assert all(k in widgets for k in standard), [k for k in standard if k not in widgets]

seen = {}


def history(self, **kwargs):
    seen.update(kwargs)
    return pd.DataFrame(
        {
            "Open": [10.0, float("nan")],
            "High": [12.0, float("nan")],
            "Low": [9.0, float("nan")],
            "Close": [11.0, float("nan")],
            "Adj Close": [10.5, float("nan")],
            "Volume": [100, 0],
        },
        index=pd.DatetimeIndex(["2025-01-02", "2025-01-03"], tz="America/New_York"),
    )


yf.Ticker.history = history
seen_statements = []


def statement(method):
    def fetch(self, *, freq, as_dict=False, pretty=False):
        seen_statements.append((method, freq))
        return pd.DataFrame(
            {pd.Timestamp("2025-03-31"): [100.0, None]},
            index=["Total Revenue", "Interest Income"],
        )

    return fetch


for method in ("get_income_stmt", "get_balance_sheet", "get_cashflow"):
    setattr(yf.Ticker, method, statement(method))

yf.Ticker.get_info = lambda self: {
    "regularMarketPrice": 11.0,
    "regularMarketPreviousClose": 10.0,
}

client = TestClient(app)


def check_ipo_filters():
    """Exercise the installed route and Yahoo query builder without external traffic."""
    from unittest.mock import patch
    from yfinance.data import YfData

    try:
        metadata.version("openbb-equity")
    except metadata.PackageNotFoundError:
        widget = "yfinance_equity_calendar_ipo_yfinance_obb"
    else:
        widget = "equity_calendar_ipo_yfinance_obb"
    endpoint = widgets[widget]["endpoint"]
    dates = {"start_date": "2026-11-01", "end_date": "2026-12-30"}
    alternatives = {
        "operator": "OR",
        "operands": [
            {"operator": "GTELT", "operands": [field, "2026-11-01", "2026-12-30"]}
            for field in ("startdatetime", "filingdate", "amendeddate")
        ],
    }
    labels = ["Symbol", "Date", "Filing Date", "Amended Date",
              "Price From", "Price To", "Price", "Shares"]
    # Deliberately return extra rows, including a non-match before the requested IPO.
    document = {
        "columns": [{"label": label} for label in labels],
        "rows": [[ticker, "2026-12-21", None, None, 1, 2, 1, 500]
                 for ticker in ("TRMD", "DIVZ", "CNTM")],
    }
    with patch.object(YfData, "post") as post:
        post.return_value.json.return_value = {"finance": {"result": [{"documents": [document]}]}}

        def request(**filters):
            post.reset_mock()
            response = client.get(endpoint, params={**dates, "provider": "yfinance", **filters})
            post.assert_called_once()
            return response, post.call_args.kwargs["body"]

        response, body = request(symbol="divz", limit=1)
        assert body["query"] == {
            "operator": "AND",
            "operands": [alternatives, {"operator": "EQ", "operands": ["ticker", "DIVZ"]}],
        }, body
        assert body["size"] == 1, body
        assert response.status_code == 200, response.text
        assert [row["symbol"] for row in response.json()["results"]] == ["DIVZ"], response.text

        response, body = request(limit=2)
        assert body["query"] == alternatives and body["size"] == 2, body
        assert [row["symbol"] for row in response.json()["results"]] == ["TRMD", "DIVZ"]
        response, body = request()
        assert body["size"] == 100, body
        assert [row["symbol"] for row in response.json()["results"]] == ["TRMD", "DIVZ", "CNTM"]
        response, body = request(symbol="ZZZZ", limit=150)
        assert body["size"] == 100, body
        assert response.status_code == 204 and not response.content, response.status_code


check_ipo_filters()
print("PASS: Yahoo IPO symbol before limit, dates, default cap, index and no match")

r = client.get(
    "/api/v1/yfinance/equity/historical",
    params={
        "symbol": "AAPL",
        "start_date": "2025-01-01",
        "end_date": "2025-01-03",
        "auto_adjust": False,
    },
)
assert r.status_code == 200, r.text
assert len(r.json()["results"]) == 1, "placeholder bar with no prices must be skipped"
assert r.json()["results"][0]["adjusted_close"] == 10.5
assert r.json()["results"][0]["date"] == "2025-01-02", r.json()["results"][0]["date"]
assert str(seen["end"]) == "2025-01-04", seen  # inclusive end_date
r = client.get(
    "/api/v1/yfinance/equity/historical",
    params={"symbol": "AAPL", "start_date": "2025-01-02", "end_date": "2025-01-02"},
)
assert r.status_code == 200, r.text
for route, method in [
    ("income", "get_income_stmt"),
    ("balance", "get_balance_sheet"),
    ("cash", "get_cashflow"),
]:
    r = client.get(
        f"/api/v1/yfinance/fundamental/{route}",
        params={"symbol": "AAPL", "period": "quarter", "limit": 12},
    )
    assert r.status_code == 200, r.text
    assert r.json()["results"] == [
        {
            "symbol": "AAPL",
            "date": "2025-03-31",
            "period": "quarter",
            "line_item": "total_revenue",
            "value": 100.0,
        },
        {
            "symbol": "AAPL",
            "date": "2025-03-31",
            "period": "quarter",
            "line_item": "interest_income",
            "value": None,
        },
    ], r.json()
    assert seen_statements[-1] == (method, "quarterly")
# The standard route must execute the published upstream fetcher with its wide model.
r = client.get(
    "/api/v1/equity/fundamental/income",
    params={"provider": "yfinance", "symbol": "AAPL", "period": "quarter", "limit": 1},
)
assert r.status_code == 200, r.text
assert r.json()["results"][0]["period_ending"] == "2025-03-31", r.json()
assert "line_item" not in r.json()["results"][0], r.json()
r = client.get(
    "/api/v1/yfinance/futures/historical",
    params={"symbol": "CL=F", "provider": "yfinance"},
)
assert r.status_code == 200 and r.json()["results"][0]["symbol"] == "CL=F", r.text
r = client.get(
    "/api/v1/yfinance/equity/quote", params={"symbol": "AAPL", "provider": "yfinance"}
)
assert r.status_code == 200 and r.json()["results"][0]["last_price"] == 11.0, r.text
assert obb.yfinance.equity.historical(symbol="AAPL").results[0].close == 11
print(
    "PASS: Danglewood provider discovery, OpenBQ dashboard widgets, long-form statements, and service routes"
)
