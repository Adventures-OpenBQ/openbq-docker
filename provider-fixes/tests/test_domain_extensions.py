# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""With the OpenBB domain extensions installed, every provider app still resolves.

Installing openbb-equity, -economy, -fixedincome, -index and the rest moves each provider's
commands from its own /<provider>/ route to the standard one, so their widget ids change.
"""
import asyncio
import json
import re
import unittest

# Widgets no domain extension can replace in 2.0.0, kept on their provider routes: three
# commands the extensions lack, TMX's TradingView charts and USDA's report viewer.
PROVIDER_OWNED = {
    "sec_equity_ftd_sec_obb": "/api/v1/sec/equity_ftd",
    "tmx_fixedincome_trades_tmx_obb": "/api/v1/tmx/fixedincome/trades",
    "tmx_index_info_tmx_obb": "/api/v1/tmx/index/info",
    "tmx_equity_historical_tmx_obb": "api/v1/tmx/udf",
    "tmx_etf_historical_tmx_obb": "api/v1/tmx/udf",
    "tmx_index_historical_tmx_obb": "api/v1/tmx/udf",
    "tmx_derivatives_futures_historical_tmx_obb": "api/v1/tmx/udf",
    "tmx_currency_historical_tmx_obb": "api/v1/tmx/udf",
    "usda_psd_report_custom_obb": "/api/v1/usda/psd_report",
}


def catalogue():
    """The app and the widgets it serves, the providers' own widgets.json files included."""
    from openbb_core.api.rest_api import app
    from openbb_platform_api.service.widgets_service import get_widgets_json

    return app, get_widgets_json(True, app.openapi(), [], app=app)


class DomainExtensionsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, cls.widgets = catalogue()

    def test_the_domain_extensions_are_installed(self):
        from importlib.util import find_spec

        for name in ("commodity", "crypto", "currency", "derivatives", "economy", "equity", "etf",
                     "fixedincome", "index"):
            self.assertIsNotNone(find_spec(f"openbb_{name}"), name)

    def test_commands_without_a_standard_route_keep_their_provider_route(self):
        for widget_id, endpoint in PROVIDER_OWNED.items():
            with self.subTest(widget_id):
                self.assertEqual(self.widgets[widget_id]["endpoint"], endpoint)

    def test_tmx_charts_and_usda_viewer_keep_their_widget_types(self):
        for widget_id in [w for w in PROVIDER_OWNED if w.startswith("tmx_") and w.endswith("_historical_tmx_obb")]:
            self.assertEqual(self.widgets[widget_id]["type"], "advanced_charting", widget_id)
        self.assertEqual(self.widgets["usda_psd_report_custom_obb"]["type"], "multi_file_viewer")
        # The standard routes serve the same data as tables beside them.
        self.assertEqual(self.widgets["equity_price_historical_tmx_obb"]["type"], "table")

    def test_standard_routes_replace_provider_routes(self):
        self.assertIn("derivatives_options_chains_cboe_obb", self.widgets)
        self.assertIn("equity_price_historical_tmx_obb", self.widgets)
        self.assertNotIn("cboe_options_chains_cboe_obb", self.widgets)
        self.assertIn("equity_price_quote_tmx_obb", self.widgets)
        self.assertNotIn("tmx_equity_quote_tmx_obb", self.widgets)

    def test_every_provider_app_names_only_served_widgets(self):
        from openbb_platform_api.service.apps_service import get_additional_apps

        apps = [a for group in asyncio.run(get_additional_apps(self.app)).values() for a in group or []]
        self.assertGreater(len(apps), 30)
        for app in apps:
            named = set(re.findall(r'"(?:i|widgetId)"\s*:\s*"([^"]+)"', json.dumps(app)))
            with self.subTest(app.get("name")):
                self.assertEqual(sorted(i for i in named if i not in self.widgets), [])

    def test_ecb_key_rates_card_keeps_the_ecb_widget(self):
        from openbb_ecb.ecb_router import _OWNER_WIDGET_MAP

        self.assertNotIn("ecb_key_interest_rates_ecb_obb", _OWNER_WIDGET_MAP)
        self.assertIn("ecb_key_interest_rates_ecb_obb", self.widgets)
        self.assertNotIn("fixedincome_rate_ecb_ecb_obb", self.widgets)


if __name__ == "__main__":
    unittest.main()
