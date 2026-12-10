# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive stock news as the standard CompanyNews model."""

from typing import Any

from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.standard_models.company_news import (
    CompanyNewsData,
    CompanyNewsQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get

NEWS = "/v2/reference/news"


class MassiveCompanyNewsData(CompanyNewsData):
    """Massive Company News Data."""

    id: str | None = Field(default=None, description="Unique identifier of the article.")
    publisher: dict | None = Field(default=None, description="Publisher name, logo and URLs.")
    keywords: list[str] | None = Field(default=None, description="Keywords of the article.")
    insights: list[dict] | None = Field(default=None, description="Per-ticker sentiment insights.")


class MassiveCompanyNewsFetcher(Fetcher[CompanyNewsQueryParams, list[MassiveCompanyNewsData]]):
    """Most recent news articles, newest first."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/news",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CompanyNewsQueryParams:
        """Validate query params."""
        return CompanyNewsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CompanyNewsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return article rows."""
        params = {
            "ticker": query.symbol,
            "published_utc.gte": query.start_date.isoformat() if query.start_date else None,
            "published_utc.lte": query.end_date.isoformat() if query.end_date else None,
            "sort": "published_utc",
            "order": "desc",
            "limit": min(query.limit, 1000) if query.limit else 100,
        }
        return await massive_get(credentials, NEWS, params, limit=query.limit or 100)

    @staticmethod
    def transform_data(
        query: CompanyNewsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCompanyNewsData]:
        """Map articles to the standard fields."""
        return [
            MassiveCompanyNewsData(
                date=r["published_utc"],
                title=r["title"],
                author=r.get("author"),
                excerpt=r.get("description"),
                images=r.get("image_url"),
                url=r["article_url"],
                symbols=",".join(r.get("tickers") or []) or None,
                id=r.get("id"),
                publisher=r.get("publisher"),
                keywords=r.get("keywords"),
                insights=r.get("insights"),
            )
            for r in data
        ]
