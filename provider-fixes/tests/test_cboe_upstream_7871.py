# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Offline checks of the upstream OpenBB #7871 Cboe corrections as carried here."""
import asyncio
import unittest

from openbb_cboe.utils import helpers
from openbb_core.provider.utils.errors import UnauthorizedError


class Response:
    url = "https://cdn.cboe.com/api/global/delayed_quotes/quotes/SPX.json"

    def __init__(self, status, content_type, raises=None):
        self.status = status
        self.headers = {"Content-Type": content_type}
        self._raises = raises

    def raise_for_status(self):
        if self._raises is not None:
            raise self._raises

    async def json(self):
        return {"data": []}

    async def text(self):
        return "<Error/>"


class SettlementSources(unittest.TestCase):
    def test_settlement_files_come_from_the_api_host(self):
        self.assertTrue(
            helpers.SETTLEMENT_URL.startswith(
                "https://www-api.cboe.com/us/futures/market_statistics/"
            )
        )

    def test_europe_daily_history_has_a_source(self):
        text = open(helpers.__file__, encoding="utf-8").read()
        self.assertIn("european_indices/index_history", text)


class BlockPage(unittest.TestCase):
    def test_html_403_is_reported_as_a_refusal_naming_the_url(self):
        with self.assertRaises(UnauthorizedError) as raised:
            helpers.raise_if_blocked(Response(403, "text/html; charset=utf-8"))
        self.assertIn(Response.url, str(raised.exception))

    def test_missing_file_403_is_not_a_refusal(self):
        helpers.raise_if_blocked(Response(403, "application/xml"))

    def test_json_callback_reports_the_block_before_parsing(self):
        with self.assertRaises(UnauthorizedError):
            asyncio.run(helpers.json_callback(Response(403, "text/html"), None))

    def test_response_callback_reports_the_block_before_the_status(self):
        blocked = Response(403, "text/html", raises=RuntimeError("status"))
        with self.assertRaises(UnauthorizedError):
            asyncio.run(helpers.response_callback(blocked, None))

    def test_response_callback_still_raises_other_failed_statuses(self):
        missing = Response(403, "application/xml", raises=RuntimeError("status"))
        with self.assertRaisesRegex(RuntimeError, "status"):
            asyncio.run(helpers.response_callback(missing, None))


if __name__ == "__main__":
    unittest.main(verbosity=2)
