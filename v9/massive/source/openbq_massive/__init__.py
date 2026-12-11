# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive provider module for OpenBB."""

from openbb_core.provider.abstract.provider import Provider

from openbq_massive.models.aggregates_extra import (
    MassiveDailyMarketSummaryFetcher,
    MassiveDailyTickerSummaryFetcher,
    MassivePreviousDayBarFetcher,
)
from openbq_massive.models.calendar import (
    MassiveCalendarDividendFetcher,
    MassiveCalendarIpoFetcher,
    MassiveCalendarSplitsFetcher,
)
from openbq_massive.models.corporate_actions import (
    MassiveHistoricalDividendsFetcher,
    MassiveHistoricalSplitsFetcher,
    MassiveReferenceDividendsFetcher,
    MassiveReferenceSplitsFetcher,
)
from openbq_massive.models.crypto_search import MassiveCryptoSearchFetcher
from openbq_massive.models.crypto_historical import MassiveCryptoHistoricalFetcher
from openbq_massive.models.currency import (
    MassiveCurrencyPairsFetcher,
    MassiveCurrencySnapshotsFetcher,
)
from openbq_massive.models.currency_historical import MassiveCurrencyHistoricalFetcher
from openbq_massive.models.equity_historical import MassiveEquityHistoricalFetcher
from openbq_massive.models.filings import MassiveCompanyFilingsFetcher, MassiveForm13FHRFetcher
from openbq_massive.models.filings_text import (
    MassiveDisclosureCategoriesFetcher,
    MassiveEightKDisclosuresFetcher,
    MassiveEightKTextFetcher,
    MassiveForm3Fetcher,
    MassiveInsiderActivityFetcher,
    MassiveInsiderHoldingsFetcher,
    MassiveRiskCategoriesFetcher,
    MassiveRiskFactorsFetcher,
    MassiveTenKSectionsFetcher,
)
from openbq_massive.models.insider import MassiveInsiderTradingFetcher
from openbq_massive.models.news import MassiveCompanyNewsFetcher
from openbq_massive.models.conversion import (
    MassiveCryptoLastTradeFetcher,
    MassiveCurrencyConversionFetcher,
    MassiveForexLastQuoteFetcher,
)
from openbq_massive.models.futures import (
    MassiveFuturesExchangesFetcher,
    MassiveFuturesInfoFetcher,
    MassiveFuturesInstrumentsFetcher,
    MassiveFuturesMarketStatusFetcher,
    MassiveFuturesQuotesFetcher,
    MassiveFuturesSchedulesFetcher,
    MassiveFuturesSnapshotFetcher,
    MassiveFuturesTradesFetcher,
)
from openbq_massive.models.technical import (
    MassiveEmaFetcher,
    MassiveMacdFetcher,
    MassiveRsiFetcher,
    MassiveSmaFetcher,
)
from openbq_massive.models.futures_historical import MassiveFuturesHistoricalFetcher
from openbq_massive.models.fundamental import (
    MassiveBalanceSheetFetcher,
    MassiveCashFlowStatementFetcher,
    MassiveIncomeStatementFetcher,
)
from openbq_massive.models.metrics import MassiveFinancialRatiosFetcher
from openbq_massive.models.ownership_stats import (
    MassiveShareStatisticsFetcher,
    MassiveShortInterestFetcher,
    MassiveShortVolumeFetcher,
)
from openbq_massive.models.index_historical import MassiveIndexHistoricalFetcher
from openbq_massive.models.index import (
    MassiveAvailableIndicesFetcher,
    MassiveIndexSearchFetcher,
    MassiveIndexSnapshotsFetcher,
)
from openbq_massive.models.market_operations import (
    MassiveConditionCodesFetcher,
    MassiveExchangesFetcher,
    MassiveMarketHolidaysFetcher,
    MassiveMarketStatusFetcher,
)
from openbq_massive.models.movers import MassiveMarketMoversFetcher
from openbq_massive.models.nbbo import MassiveEquityNBBOFetcher
from openbq_massive.models.etf import (
    MassiveEtfHoldingsFetcher,
    MassiveEtfInfoFetcher,
    MassiveEtfSearchFetcher,
)
from openbq_massive.models.etf_global import (
    MassiveEtfAnalyticsFetcher,
    MassiveEtfFundFlowsFetcher,
    MassiveEtfTaxonomiesFetcher,
)
from openbq_massive.models.options import (
    MassiveOptionsChainsFetcher,
    MassiveOptionsSnapshotsFetcher,
    MassiveOptionsUnusualFetcher,
)
from openbq_massive.models.quote import MassiveEquityQuoteFetcher
from openbq_massive.models.reference import (
    MassiveEquityInfoFetcher,
    MassiveEquityPeersFetcher,
    MassiveEquitySearchFetcher,
    MassiveTickerEventsFetcher,
    MassiveTickerTypesFetcher,
)
from openbq_massive.models.snapshots import (
    MassiveCryptoSnapshotFetcher,
    MassiveMarketSnapshotsFetcher,
)
from openbq_massive.models.unified import (
    MassiveCryptoTradesFetcher,
    MassiveUnifiedSnapshotFetcher,
)
from openbq_massive.models.trades import MassiveLastTradeFetcher, MassiveTradesFetcher

massive_provider = Provider(
    name="massive",
    website="https://massive.com",
    description=(
        "Massive market-data APIs: US stocks, options, indices, forex and crypto "
        "aggregates, snapshots, reference data, corporate actions, fundamentals "
        "and news, served over a single REST API with Bearer-token auth."
    ),
    credentials=["api_key"],
    fetcher_dict={
        "EquityHistorical": MassiveEquityHistoricalFetcher,
        "EtfHistorical": MassiveEquityHistoricalFetcher,
        "CryptoHistorical": MassiveCryptoHistoricalFetcher,
        "CurrencyHistorical": MassiveCurrencyHistoricalFetcher,
        "IndexHistorical": MassiveIndexHistoricalFetcher,
        "FuturesHistorical": MassiveFuturesHistoricalFetcher,
        "MassivePreviousDayBar": MassivePreviousDayBarFetcher,
        "MassiveDailyMarketSummary": MassiveDailyMarketSummaryFetcher,
        "MassiveDailyTickerSummary": MassiveDailyTickerSummaryFetcher,
        "EquityQuote": MassiveEquityQuoteFetcher,
        "MarketSnapshots": MassiveMarketSnapshotsFetcher,
        "MarketMovers": MassiveMarketMoversFetcher,
        "EquityNBBO": MassiveEquityNBBOFetcher,
        "MassiveTrades": MassiveTradesFetcher,
        "MassiveLastTrade": MassiveLastTradeFetcher,
        "MassiveCryptoSnapshot": MassiveCryptoSnapshotFetcher,
        "EquityInfo": MassiveEquityInfoFetcher,
        "EquitySearch": MassiveEquitySearchFetcher,
        "EquityPeers": MassiveEquityPeersFetcher,
        "CurrencyPairs": MassiveCurrencyPairsFetcher,
        "CurrencySnapshots": MassiveCurrencySnapshotsFetcher,
        "CryptoSearch": MassiveCryptoSearchFetcher,
        "AvailableIndices": MassiveAvailableIndicesFetcher,
        "IndexSearch": MassiveIndexSearchFetcher,
        "IndexSnapshots": MassiveIndexSnapshotsFetcher,
        "MassiveTickerTypes": MassiveTickerTypesFetcher,
        "MassiveTickerEvents": MassiveTickerEventsFetcher,
        "MassiveMarketStatus": MassiveMarketStatusFetcher,
        "MassiveMarketHolidays": MassiveMarketHolidaysFetcher,
        "MassiveExchanges": MassiveExchangesFetcher,
        "MassiveConditionCodes": MassiveConditionCodesFetcher,
        "IncomeStatement": MassiveIncomeStatementFetcher,
        "BalanceSheet": MassiveBalanceSheetFetcher,
        "CashFlowStatement": MassiveCashFlowStatementFetcher,
        "FinancialRatios": MassiveFinancialRatiosFetcher,
        "ShortVolume": MassiveShortVolumeFetcher,
        "ShareStatistics": MassiveShareStatisticsFetcher,
        "MassiveShortInterest": MassiveShortInterestFetcher,
        "HistoricalDividends": MassiveHistoricalDividendsFetcher,
        "CalendarDividend": MassiveCalendarDividendFetcher,
        "HistoricalSplits": MassiveHistoricalSplitsFetcher,
        "CalendarSplits": MassiveCalendarSplitsFetcher,
        "CalendarIpo": MassiveCalendarIpoFetcher,
        "MassiveReferenceDividends": MassiveReferenceDividendsFetcher,
        "MassiveReferenceSplits": MassiveReferenceSplitsFetcher,
        "CompanyNews": MassiveCompanyNewsFetcher,
        "CompanyFilings": MassiveCompanyFilingsFetcher,
        "InsiderTrading": MassiveInsiderTradingFetcher,
        "Form13FHR": MassiveForm13FHRFetcher,
        "MassiveTenKSections": MassiveTenKSectionsFetcher,
        "MassiveEightKText": MassiveEightKTextFetcher,
        "MassiveEightKDisclosures": MassiveEightKDisclosuresFetcher,
        "MassiveRiskFactors": MassiveRiskFactorsFetcher,
        "MassiveRiskCategories": MassiveRiskCategoriesFetcher,
        "MassiveDisclosureCategories": MassiveDisclosureCategoriesFetcher,
        "MassiveForm3": MassiveForm3Fetcher,
        "MassiveInsiderHoldings": MassiveInsiderHoldingsFetcher,
        "MassiveInsiderActivity": MassiveInsiderActivityFetcher,
        "EtfHoldings": MassiveEtfHoldingsFetcher,
        "EtfInfo": MassiveEtfInfoFetcher,
        "EtfSearch": MassiveEtfSearchFetcher,
        "MassiveEtfFundFlows": MassiveEtfFundFlowsFetcher,
        "MassiveEtfAnalytics": MassiveEtfAnalyticsFetcher,
        "MassiveEtfTaxonomies": MassiveEtfTaxonomiesFetcher,
        "OptionsChains": MassiveOptionsChainsFetcher,
        "OptionsUnusual": MassiveOptionsUnusualFetcher,
        "OptionsSnapshots": MassiveOptionsSnapshotsFetcher,
        "FuturesInstruments": MassiveFuturesInstrumentsFetcher,
        "FuturesInfo": MassiveFuturesInfoFetcher,
        "MassiveFuturesSchedules": MassiveFuturesSchedulesFetcher,
        "MassiveFuturesSnapshot": MassiveFuturesSnapshotFetcher,
        "MassiveFuturesTrades": MassiveFuturesTradesFetcher,
        "MassiveFuturesQuotes": MassiveFuturesQuotesFetcher,
        "MassiveFuturesMarketStatus": MassiveFuturesMarketStatusFetcher,
        "MassiveFuturesExchanges": MassiveFuturesExchangesFetcher,
        "MassiveCurrencyConversion": MassiveCurrencyConversionFetcher,
        "MassiveCryptoLastTrade": MassiveCryptoLastTradeFetcher,
        "MassiveForexLastQuote": MassiveForexLastQuoteFetcher,
        "MassiveSma": MassiveSmaFetcher,
        "MassiveEma": MassiveEmaFetcher,
        "MassiveRsi": MassiveRsiFetcher,
        "MassiveMacd": MassiveMacdFetcher,
        "MassiveUnifiedSnapshot": MassiveUnifiedSnapshotFetcher,
        "MassiveCryptoTrades": MassiveCryptoTradesFetcher,
    },
    repr_name="Massive",
)

__all__ = ["massive_provider"]

# --- obb.massive.* mirror namespace ------------------------------------------
# Register every STANDARD fetcher under a SECOND, massive-only model key
# `Massive<Std>`, so the mirror commands generated in massive_router.py have a
# model no other provider offers. Keys already starting with "Massive" are the
# Massive-specific models (no standard path, no mirror) and are not re-aliased
# (that would mint MassiveMassiveTrades). Must stay the last statement.
for _std_key, _fetcher in list(massive_provider.fetcher_dict.items()):
    if not _std_key.startswith("Massive"):
        assert f"Massive{_std_key}" not in massive_provider.fetcher_dict, (
            f"alias collision: standard key {_std_key!r} would overwrite the existing "
            f"Massive-specific key 'Massive{_std_key}'"
        )
        massive_provider.fetcher_dict[f"Massive{_std_key}"] = _fetcher
