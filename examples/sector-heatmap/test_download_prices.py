# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
import csv
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import download_prices as prices

API = "http://127.0.0.1:6900"


def reply(rows):
    return io.BytesIO(json.dumps({"results": rows}).encode())


class DownloadTest(unittest.TestCase):
    def setUp(self):
        self.opener = self.enterContext(patch.object(prices, "build_opener")).return_value

    def test_csv(self):
        symbols = []

        def respond(url, timeout):
            u = urlsplit(url)
            self.assertEqual(u.path, "/api/v1/yfinance/equity/historical")
            query = parse_qs(u.query)
            symbol, = query.pop("symbol")
            symbols.append(symbol)
            self.assertEqual(query, {"start_date": ["2016-01-01"], "end_date": ["2025-12-31"],
                                     "interval": ["1d"], "auto_adjust": ["false"]})
            return reply([dict(symbol=symbol, date=day, adjusted_close=value, close=99)
                          for day, value in [("2025-12-31", 42), ("2025-12-30", None),
                                             ("2025-12-29", 41.5)]])

        self.opener.open.side_effect = respond
        folder = self.enterContext(tempfile.TemporaryDirectory())
        output = Path(folder) / "prices.csv"
        with patch("sys.argv", ["download_prices.py", API + "/", str(output)]):
            prices.main()
        self.assertEqual(symbols, "XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY".split())
        with output.open(newline="") as f:
            self.assertEqual(list(csv.reader(f)), [["symbol", "date", "adjusted_close"]] +
                             [[s, d, v] for s in symbols for d, v in
                              [("2025-12-29", "41.5"), ("2025-12-31", "42")]])

    def test_reject_bad_data(self):
        row = dict(symbol="XLB", date="2025-12-31", adjusted_close=10)
        for rows in ([], [row, row], [dict(row, symbol="XLC")], [dict(row, date="2026-01-01")],
                     [dict(row, adjusted_close=None)], [dict(row, adjusted_close=float("nan"))]):
            self.opener.open.return_value = reply(rows)
            with self.assertRaises(ValueError):
                prices.download(API)

    def test_reject_nonlocal_or_credentialed_url(self):
        for url in ("https://example.org", "http://user@localhost", API + "?q=1"):
            with self.assertRaises(ValueError):
                prices.download(url)
        self.opener.open.assert_not_called()
