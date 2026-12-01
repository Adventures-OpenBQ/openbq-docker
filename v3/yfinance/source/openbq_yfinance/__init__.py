# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Original public-yfinance integration for the OpenBB V5 extension runtime."""
from openbb_core.provider.abstract.provider import Provider
from openbq_yfinance.models.prices import HistoricalFetcher, QuoteFetcher
from openbq_yfinance.models.statements import IncomeFetcher, BalanceFetcher, CashFetcher
from openbq_yfinance.models.options import ChainsFetcher, LongChainsFetcher
from openbq_yfinance.models.resources import RESOURCE_FETCHERS
from openbq_yfinance.models.standard_chains import (
    DERIVATIVES_INSTALLED,
    STANDARD_CHAINS_ALIAS,
    StandardChainsFetcher,
)
from openbq_yfinance.models.standard_statements import (
    EQUITY_INSTALLED,
    STANDARD_FETCHERS,
    STANDARD_STATEMENTS,
)

yfinance_provider = Provider(
    name='yfinance',
    website='https://ranaroussi.github.io/yfinance/',
    description='Public yfinance API integration for Yahoo Finance research data.',
    credentials=[],
    fetcher_dict={
        'YfinanceEquityHistorical': HistoricalFetcher,
        'YfinanceEtfHistorical': HistoricalFetcher,
        'YfinanceCryptoHistorical': HistoricalFetcher,
        'YfinanceCurrencyHistorical': HistoricalFetcher,
        'YfinanceIndexHistorical': HistoricalFetcher,
        'YfinanceFuturesHistorical': HistoricalFetcher,
        'YfinanceEquityQuote': QuoteFetcher,
        'YfinanceIncomeStatement': IncomeFetcher,
        'YfinanceBalanceSheet': BalanceFetcher,
        'YfinanceCashFlowStatement': CashFetcher,
        'YfinanceOptionsChains': ChainsFetcher,
        'YfinanceOptionsChainsLong': LongChainsFetcher,
        STANDARD_CHAINS_ALIAS: StandardChainsFetcher,
        **STANDARD_FETCHERS,
        **RESOURCE_FETCHERS,
    },
)

if DERIVATIVES_INSTALLED:
    # openbb-derivatives serves the standard model, so the chain joins its provider list there.
    yfinance_provider.fetcher_dict['OptionsChains'] = yfinance_provider.fetcher_dict.pop(STANDARD_CHAINS_ALIAS)
if EQUITY_INSTALLED:
    # openbb-equity serves the standard statements, so Yahoo joins their provider lists there.
    for _standard, _alias in STANDARD_STATEMENTS.items():
        yfinance_provider.fetcher_dict[_standard] = yfinance_provider.fetcher_dict.pop(_alias)
