# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Standard-field gate: every fetcher registered under a standard model name
returns data carrying that standard model's full field set."""

import importlib
import pkgutil

import openbb_core.provider.standard_models as std_models
import pytest
from openbb_core.provider.abstract.data import Data

from openbq_massive import massive_provider

# Standard model registry: <Name>Data classes defined in core's standard_models.
STANDARD: dict[str, type[Data]] = {}
for _m in pkgutil.iter_modules(std_models.__path__):
    _mod = importlib.import_module(f"{std_models.__name__}.{_m.name}")
    for _n, _o in vars(_mod).items():
        if (
            isinstance(_o, type)
            and issubclass(_o, Data)
            and _o.__module__ == _mod.__name__
            and _n.endswith("Data")
        ):
            STANDARD[_n[:-4]] = _o

FETCHERS = massive_provider.fetcher_dict
# Keys the __init__ alias loop adds: Massive<k> for each standard key k.
ALIASES = {f"Massive{k}" for k in FETCHERS if k in STANDARD}

# Massive-specific (non-standard) keys. Pinned so a new standard key cannot be
# silently skipped by this gate, and a Massive-specific one is a conscious add.
MASSIVE_SPECIFIC = {
    "MassivePreviousDayBar", "MassiveDailyMarketSummary", "MassiveDailyTickerSummary",
    "MassiveTrades", "MassiveLastTrade", "MassiveCryptoSnapshot", "MassiveTickerTypes",
    "MassiveTickerEvents", "MassiveMarketStatus", "MassiveMarketHolidays", "MassiveExchanges",
    "MassiveConditionCodes", "MassiveShortInterest", "MassiveReferenceDividends",
    "MassiveReferenceSplits", "MassiveTenKSections", "MassiveEightKText",
    "MassiveEightKDisclosures", "MassiveRiskFactors", "MassiveRiskCategories",
    "MassiveDisclosureCategories", "MassiveForm3", "MassiveInsiderHoldings",
    "MassiveInsiderActivity", "MassiveEtfFundFlows", "MassiveEtfAnalytics",
    "MassiveEtfTaxonomies", "MassiveFuturesSchedules", "MassiveFuturesSnapshot",
    "MassiveFuturesTrades", "MassiveFuturesQuotes", "MassiveFuturesMarketStatus",
    "MassiveFuturesExchanges", "MassiveCurrencyConversion", "MassiveCryptoLastTrade",
    "MassiveForexLastQuote", "MassiveSma", "MassiveEma", "MassiveRsi", "MassiveMacd",
    "MassiveUnifiedSnapshot", "MassiveCryptoTrades",
}  # fmt: skip

# EtfHistorical is served by the equity bars fetcher: all standard fields, but
# its Data subclasses EquityHistoricalData, not EtfHistoricalData.
NOT_SUBCLASS = {"EtfHistorical"}

STANDARD_KEYS = [k for k in FETCHERS if k in STANDARD]


def test_massive_specific_set_is_exactly_the_expected_names():
    assert set(FETCHERS) - set(STANDARD) - ALIASES == MASSIVE_SPECIFIC


def test_every_standard_key_has_its_alias():
    assert ALIASES <= set(FETCHERS)


@pytest.mark.parametrize("key", STANDARD_KEYS)
def test_each_standard_fetcher_returns_model_fields(key):
    data_type, std = FETCHERS[key].data_type, STANDARD[key]
    missing = set(std.model_fields) - set(data_type.model_fields)
    assert not missing, f"{key}: standard fields missing from {data_type.__name__}: {missing}"
    if key not in NOT_SUBCLASS:
        assert issubclass(data_type, std), f"{key}: {data_type.__name__} is not a {std.__name__}"
