# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive financial ratios (latest trading day, TTM financials)."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.financial_ratios import (
    FinancialRatiosData,
    FinancialRatiosQueryParams,
)

from openbq_massive.models._client import massive_get


class MassiveFinancialRatiosFetcher(Fetcher[FinancialRatiosQueryParams, list[FinancialRatiosData]]):
    """Valuation, profitability, liquidity and leverage ratios."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/fundamentals/ratios",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> FinancialRatiosQueryParams:
        """Validate query params."""
        return FinancialRatiosQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: FinancialRatiosQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return ratio rows."""
        return await massive_get(
            credentials,
            "/stocks/financials/v1/ratios",
            {"ticker": query.symbol, "limit": min(query.limit or 100, 50000)},
            limit=query.limit or None,
        )

    @staticmethod
    def transform_data(
        query: FinancialRatiosQueryParams, data: list[dict], **kwargs: Any
    ) -> list[FinancialRatiosData]:
        """Map rows to the standard model."""
        return [
            FinancialRatiosData(
                symbol=r["ticker"],
                period_ending=r.get("date"),
                **{k: v for k, v in r.items() if k not in {"ticker", "date"} and v is not None},
            )
            for r in data
        ]
