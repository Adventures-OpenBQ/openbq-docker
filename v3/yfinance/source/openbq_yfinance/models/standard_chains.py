# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Yahoo's whole option chain in OpenBB's standard OptionsChains shape.

The standard shape is what openbb-derivatives serves on /derivatives/options/chains, and what
openbb-core's OptionsChainsProperties analyse (straddles, strangles, verticals, skew, open
interest and volume totals). The rows are the ones LongChainsFetcher already reads.
"""
from importlib.util import find_spec
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.options_chains import (
    OptionsChainsData,
    OptionsChainsQueryParams,
)
from openbq_yfinance.models.common import SymbolQuery
from openbq_yfinance.models.options import LongChainsFetcher

# With openbb-derivatives installed the fetcher is the standard OptionsChains model, served by
# that extension; without it, the alias below, served on this package's own route.
DERIVATIVES_INSTALLED = find_spec('openbb_derivatives') is not None
STANDARD_CHAINS_ALIAS = 'YfinanceDerivativesOptionsChains'

# Yahoo marks standard equity options "REGULAR": 100 shares of the underlying per contract.
CONTRACT_SIZES = {'REGULAR': 100}

# Standard column -> attribute of a LongChainsData row.
COLUMNS = {
    'underlying_symbol': 'underlying_symbol',
    'underlying_price': 'underlying_price',
    'contract_symbol': 'contract_symbol',
    'eod_date': 'eod_date',
    'expiration': 'expiration',
    'dte': 'dte',
    'strike': 'strike',
    'option_type': 'option_type',
    'open_interest': 'open_interest',
    'volume': 'volume',
    'last_trade_price': 'last_price',
    'last_trade_time': 'last_trade_date',
    'bid': 'bid',
    'ask': 'ask',
    'change': 'change',
    'change_percent': 'change_percent',
    'implied_volatility': 'implied_volatility',
}


class YfinanceStandardChainsQueryParams(OptionsChainsQueryParams):
    """One Yahoo symbol; every listed expiration is returned."""


class YfinanceStandardChainsData(OptionsChainsData):
    __doc__ = OptionsChainsData.__doc__


class StandardChainsFetcher(Fetcher[YfinanceStandardChainsQueryParams, YfinanceStandardChainsData]):
    """Every expiration, one column per field, as OpenBB's standard model defines it."""
    require_credentials = False

    @staticmethod
    def transform_query(params):
        # The Yahoo symbol rules (one symbol, trimmed), then the standard model's own.
        return YfinanceStandardChainsQueryParams(symbol=SymbolQuery(**params).symbol)

    @staticmethod
    async def aextract_data(query, credentials, **kwargs):
        return await LongChainsFetcher.aextract_data(query, credentials, **kwargs)

    @staticmethod
    def transform_data(query, data, **kwargs):
        rows = LongChainsFetcher.transform_data(query, data, **kwargs)
        rows.sort(key=lambda row: (row.expiration, row.strike, row.option_type))
        columns = {column: [getattr(row, field) for row in rows] for column, field in COLUMNS.items()}
        columns['contract_size'] = [CONTRACT_SIZES.get(row.contract_size) for row in rows]
        return YfinanceStandardChainsData.model_validate(columns)
