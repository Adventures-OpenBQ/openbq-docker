# SPDX-License-Identifier: Apache-2.0
"""A dynamic provider model has no title or properties to match."""
import unittest

from openbb_platform_api.utils.openapi import data_schema_to_columns_defs


def columns(models, provider, config=False):
    refs = [{"$ref": "#/components/schemas/" + name} for name in models]
    result = {"anyOf": [{"type": "array", "items": {"oneOf": refs}}]}
    wrapper = {"properties": {"results": result}}
    response = {"schema": {"$ref": "#/components/schemas/OBBject_TreasuryPrices"}}
    operation = {"responses": {"200": {"content": {"application/json": response}}}}
    document = {
        "paths": {"/prices": {"get": operation}},
        "components": {"schemas": {"OBBject_TreasuryPrices": wrapper, **models}},
    }
    return data_schema_to_columns_defs(document, "prices", provider, "/prices", config)


class ProviderUnionColumns(unittest.TestCase):
    def test_treasury_models_in_either_order(self):
        dynamic = {"additionalProperties": True, "type": "object"}
        typed = {
            "title": "TmxTreasuryPricesData",
            "properties": {"issuer": {"type": "string"}, "bid": {"type": "number"}},
            "x-widget_config": {"name": "TMX prices"},
        }
        models = {"TmxTreasuryPricesData": typed, "UsTreasuryPricesData": dynamic}
        for names in (models, reversed(models)):
            ordered = {name: models[name] for name in names}
            with self.subTest(order=list(ordered)):
                self.assertEqual(columns(ordered, "us_treasury"), [])
                self.assertEqual(columns(ordered, "us_treasury", True), {})
                self.assertEqual([c["field"] for c in columns(ordered, "tmx")], ["issuer", "bid"])
                self.assertEqual(columns(ordered, "tmx", True), typed["x-widget_config"])

    def test_ambiguous_and_unmatched_names_retain_legacy_selection(self):
        models = {
            "AlphaFirst": {"additionalProperties": True, "x-widget_config": {"name": "first"}},
            "AlphaSecond": {"description": "Alpha model", "x-widget_config": {"name": "second"}},
        }
        self.assertEqual(columns(models, "alpha", True), {"name": "second"})
        self.assertEqual(columns(models, "unknown", True), {"name": "first"})


if __name__ == "__main__":
    unittest.main()
