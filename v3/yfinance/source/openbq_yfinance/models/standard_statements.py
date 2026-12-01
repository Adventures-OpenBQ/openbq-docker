# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Yahoo's financial statements in OpenBB's standard statement shape.

The standard IncomeStatement, BalanceSheet and CashFlowStatement models are wide: one row
per reporting period (`period_ending`, `fiscal_period`, `fiscal_year`), one column per line
item. That is the shape SEC, Nasdaq, TMX and EODHD return on openbb-equity's
/equity/fundamental/income, /balance and /cash, so with openbb-equity installed Yahoo joins
their provider lists. Line items keep Yahoo's own names, snake_cased, with no guessed
mapping; the long-form routes (YfinanceIncomeStatement and the others) are unchanged.
"""
from datetime import date
from importlib.util import find_spec
from typing import Literal
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.balance_sheet import BalanceSheetData, BalanceSheetQueryParams
from openbb_core.provider.standard_models.cash_flow import CashFlowStatementData, CashFlowStatementQueryParams
from openbb_core.provider.standard_models.income_statement import IncomeStatementData, IncomeStatementQueryParams
from openbb_core.provider.utils.errors import EmptyDataError
from pydantic import Field, field_validator
from openbq_yfinance.client import call, ticker
from openbq_yfinance.models.common import SymbolQuery
from openbq_yfinance.records import clean, snake

# With openbb-equity installed each fetcher is the standard model and that extension serves
# it; without it, it is the alias, served on this package's own /equity/fundamental routes.
EQUITY_INSTALLED = find_spec('openbb_equity') is not None
STANDARD_STATEMENTS = {  # standard model -> alias model
    'IncomeStatement': 'YfinanceStandardIncomeStatement',
    'BalanceSheet': 'YfinanceStandardBalanceSheet',
    'CashFlowStatement': 'YfinanceStandardCashFlowStatement',
}
FREQUENCY = {'annual': 'yearly', 'quarter': 'quarterly', 'ttm': 'trailing'}
FISCAL_PERIOD = {'annual': 'FY', 'ttm': 'TTM'}  # Yahoo names no fiscal quarter
PERIOD = 'Time period of the statements. Yahoo serves about four years or five quarters.'
LIMIT = 'The number of most recent periods to return; all that Yahoo serves when omitted.'


def _symbol(value: str) -> str:
    return SymbolQuery(symbol=value).symbol


class YfinanceStandardIncomeStatementQueryParams(IncomeStatementQueryParams):
    """One Yahoo symbol."""
    period: Literal['annual', 'quarter', 'ttm'] = Field(default='annual', description=PERIOD)
    limit: int | None = Field(default=None, ge=1, le=100, description=LIMIT)

    @field_validator('symbol', mode='after')
    @classmethod
    def yahoo_symbol(cls, value: str) -> str:
        return _symbol(value)


class YfinanceStandardBalanceSheetQueryParams(BalanceSheetQueryParams):
    """One Yahoo symbol; balance sheets have no trailing (ttm) period."""
    period: Literal['annual', 'quarter'] = Field(default='annual', description=PERIOD)
    limit: int | None = Field(default=None, ge=1, le=100, description=LIMIT)

    @field_validator('symbol', mode='after')
    @classmethod
    def yahoo_symbol(cls, value: str) -> str:
        return _symbol(value)


class YfinanceStandardCashFlowStatementQueryParams(CashFlowStatementQueryParams):
    """One Yahoo symbol."""
    period: Literal['annual', 'quarter', 'ttm'] = Field(default='annual', description=PERIOD)
    limit: int | None = Field(default=None, ge=1, le=100, description=LIMIT)

    @field_validator('symbol', mode='after')
    @classmethod
    def yahoo_symbol(cls, value: str) -> str:
        return _symbol(value)


class YfinanceStandardIncomeStatementData(IncomeStatementData):
    """One period; each further field is a Yahoo line item, snake_cased."""


class YfinanceStandardBalanceSheetData(BalanceSheetData):
    """One period; each further field is a Yahoo line item, snake_cased."""


class YfinanceStandardCashFlowStatementData(CashFlowStatementData):
    """One period; each further field is a Yahoo line item, snake_cased."""


def wide_rows(frame, period: str, limit: int | None) -> list[dict]:
    """One row per period, newest first; NaN line items are null."""
    if frame is None or frame.empty:
        raise EmptyDataError('Yahoo Finance returned no financial statement.')
    rows = []
    for stamp in sorted(frame.columns, reverse=True)[:limit]:
        ending: date = stamp.date()
        row = {'period_ending': ending, 'fiscal_period': FISCAL_PERIOD.get(period),
               'fiscal_year': ending.year if period == 'annual' else None}
        for label, value in frame[stamp].items():
            row.setdefault(snake(label), clean(value))
        rows.append(row)
    return rows


def standard_fetcher(method: str, query_type, data_type, name: str):
    class StandardStatementFetcher(Fetcher[query_type, list[data_type]]):
        require_credentials = False

        @staticmethod
        def transform_query(params):
            return query_type(**params)

        @staticmethod
        async def aextract_data(query, credentials, **kwargs):
            return await call(lambda: getattr(ticker(query.symbol), method)(freq=FREQUENCY[query.period]))

        @staticmethod
        def transform_data(query, data, **kwargs):
            return [data_type.model_validate(row) for row in wide_rows(data, query.period, query.limit)]
    StandardStatementFetcher.__name__ = name
    return StandardStatementFetcher


StandardIncomeFetcher = standard_fetcher('get_income_stmt', YfinanceStandardIncomeStatementQueryParams,
                                         YfinanceStandardIncomeStatementData, 'StandardIncomeFetcher')
StandardBalanceFetcher = standard_fetcher('get_balance_sheet', YfinanceStandardBalanceSheetQueryParams,
                                          YfinanceStandardBalanceSheetData, 'StandardBalanceFetcher')
StandardCashFetcher = standard_fetcher('get_cashflow', YfinanceStandardCashFlowStatementQueryParams,
                                       YfinanceStandardCashFlowStatementData, 'StandardCashFetcher')
STANDARD_FETCHERS = {
    'YfinanceStandardIncomeStatement': StandardIncomeFetcher,
    'YfinanceStandardBalanceSheet': StandardBalanceFetcher,
    'YfinanceStandardCashFlowStatement': StandardCashFetcher,
}
