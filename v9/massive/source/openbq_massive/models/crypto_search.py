# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive crypto ticker search."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.crypto_search import (
    CryptoSearchData,
    CryptoSearchQueryParams,
)

from openbq_massive.models._bars import strip_prefix
from openbq_massive.models.reference import list_tickers


class MassiveCryptoSearchFetcher(
    Fetcher[CryptoSearchQueryParams, list[CryptoSearchData]]
):
    """Search crypto tickers (all pages)."""

    doc_endpoints: tuple[str, ...] = ("rest/crypto/tickers/all-tickers",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CryptoSearchQueryParams:
        """Validate query params."""
        return CryptoSearchQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CryptoSearchQueryParams,
        credentials: dict[str, str] | None,
        **kwargs: Any,
    ) -> list[dict]:
        """Return crypto ticker rows."""
        return await list_tickers(credentials, "crypto", query.query)

    @staticmethod
    def transform_data(
        query: CryptoSearchQueryParams, data: list[dict], **kwargs: Any
    ) -> list[CryptoSearchData]:
        """Map tickers to the standard model."""
        return [
            CryptoSearchData(symbol=strip_prefix(r["ticker"]), name=r.get("name"))
            for r in data
        ]
