# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive insider transactions (Form 4) as the standard InsiderTrading model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.insider_trading import (
    InsiderTradingData,
    InsiderTradingQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get

FORM4 = "/stocks/filings/vX/form-4"
DEFAULT_LIMIT = 100


class MassiveInsiderTradingData(InsiderTradingData):
    """Massive Insider Trading Data (one Form 4 row)."""

    accession_number: str | None = Field(default=None, description="SEC accession number.")
    form_type: str | None = Field(default=None, description="'4' or '4/A'.")
    transaction_value: float | None = Field(default=None, description="Shares times price, USD.")
    is_director: bool | None = Field(default=None, description="Owner is a director.")
    is_officer: bool | None = Field(default=None, description="Owner is an officer.")
    is_ten_percent_owner: bool | None = Field(default=None, description="Owner holds 10% or more.")


class MassiveInsiderTradingFetcher(
    Fetcher[InsiderTradingQueryParams, list[MassiveInsiderTradingData]]
):
    """Form 4 insider transactions for one ticker, newest first."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/form-4",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> InsiderTradingQueryParams:
        """Validate query params."""
        return InsiderTradingQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: InsiderTradingQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return Form 4 rows."""
        limit = query.limit or DEFAULT_LIMIT
        params = {"tickers": query.symbol, "sort": "filing_date.desc", "limit": min(limit, 1000)}
        return await massive_get(credentials, FORM4, params, limit=limit)

    @staticmethod
    def transform_data(
        query: InsiderTradingQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveInsiderTradingData]:
        """Map Form 4 rows to the standard fields."""
        return [
            MassiveInsiderTradingData(
                symbol=query.symbol,
                company_cik=r.get("issuer_cik"),
                filing_date=r.get("filing_date"),
                transaction_date=r.get("transaction_date"),
                owner_cik=r.get("owner_cik"),
                owner_name=r.get("owner_name"),
                owner_title=r.get("officer_title"),
                ownership_type=r.get("direct_or_indirect"),
                transaction_type=r.get("transaction_code"),
                acquisition_or_disposition=r.get("transaction_acquired_disposed"),
                security_type=r.get("security_title"),
                securities_owned=r.get("shares_owned_following_transaction"),
                securities_transacted=r.get("transaction_shares"),
                transaction_price=r.get("transaction_price_per_share"),
                filing_url=r.get("filing_url"),
                **{k: r.get(k) for k in (
                    "accession_number", "form_type", "transaction_value",
                    "is_director", "is_officer", "is_ten_percent_owner",
                )},
            )
            for r in data
        ]  # fmt: skip
