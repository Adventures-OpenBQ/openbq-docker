# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Exercise the V5 example through the lanes hook, with no Yahoo requests."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import httpx
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "lanes"))
with patch.dict(os.environ, OPENBQ_ROLE="worker"):
    import openbq_lanes as lanes


class SectorPrices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.rows = [dict(symbol=s, date=f"{year}-12-31", adjusted_close=101, close=99)
                     for year in range(2016, 2026) for s in lanes.SECTOR_SYMBOLS]

    def test_discovery_requires_yfinance(self):
        self.assertNotIn(lanes.SECTOR_WIDGET, json.loads(lanes._rewrite_widgets(b"{}")))
        widgets = json.loads(lanes._rewrite_widgets(b'{"yfinance_equity_historical_yfinance_obb":{}}'))
        self.assertEqual(widgets[lanes.SECTOR_WIDGET]["endpoint"], lanes.SECTOR_PATH)

    def test_no_complete_receipt_for_invalid_or_partial_results(self):
        bad = self.rows[0]
        for rows in ([], self.rows[11:], [r for r in self.rows if r["symbol"] != "XLB"], self.rows + [bad], [dict(bad, symbol="OTHER"), *self.rows[1:]],
                     [dict(bad, date="2026-01-01"), *self.rows[1:]],
                     [dict(bad, adjusted_close=None), *[r for r in self.rows if r["symbol"] != "XLB"]],
                     [dict(bad, adjusted_close=float("nan")), *self.rows[1:]]):
            with self.assertRaises(ValueError):
                lanes._sector_snapshot({"results": rows})
        with self.assertRaises(ValueError):
            lanes._sector_snapshot({"results": self.rows, "completeness": "partial"})
        with self.assertRaises(ValueError):
            lanes._sector_snapshot({"results": self.rows, "warnings": ["partial"]})

    async def test_fixed_request_and_receipt(self):
        calls = []

        async def history(request):
            calls.append(dict(request.query_params))
            return JSONResponse({"results": self.rows})

        app = Starlette(routes=[Route("/api/v1/yfinance/equity/historical", history)],
                        middleware=[Middleware(BaseHTTPMiddleware, dispatch=lanes.middleware)])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
            with patch.dict(os.environ, OPENBB_API_AUTH="true"):
                self.assertEqual((await api.get(lanes.SECTOR_PATH)).status_code, 401)
                self.assertFalse(calls)
            with patch.dict(os.environ, OPENBB_API_AUTH="false"):
                result = (await api.get(lanes.SECTOR_PATH + "?symbol=OTHER")).json()
                self.assertEqual(calls, [lanes.SECTOR_QUERY])
                self.assertEqual(result["completeness"], "complete")
                self.assertEqual(result["receipt"]["interval"], "1d")
                self.assertEqual(len(result["rows"]), 110)
                self.assertEqual(result["rows"][0], dict(symbol="XLB", date="2016-12-31", adjusted_close=101))
                self.rows.clear()
                failure = await api.get(lanes.SECTOR_PATH)
                self.assertEqual(failure.status_code, 502)
                self.assertNotIn("rows", failure.json())
