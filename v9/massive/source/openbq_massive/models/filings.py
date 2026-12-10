# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive SEC filings index (CompanyFilings) and 13F-HR holdings (Form13FHR)."""

from typing import Any

from openbb_core.app.model.abstract.error import OpenBBError
from openbb_core.provider.abstract.fetcher import Fetcher
from openbb_core.provider.utils.errors import EmptyDataError
from openbb_core.provider.standard_models.company_filings import (
    CompanyFilingsData,
    CompanyFilingsQueryParams,
)
from openbb_core.provider.standard_models.form_13FHR import (
    Form13FHRData,
    Form13FHRQueryParams,
)
from pydantic import Field

from openbq_massive.models._client import massive_get

INDEX = "/stocks/filings/vX/index"
FORM_13F = "/stocks/filings/vX/13-F"
MAX_13F_ROWS = 20000  # shortcut: Massive has no period filter; a filer with more rows than this is truncated


class MassiveCompanyFilingsData(CompanyFilingsData):
    """Massive Company Filings Data."""

    symbol: str | None = Field(default=None, description="Ticker of the filing entity.")
    cik: str | None = Field(default=None, description="SEC Central Index Key.")
    issuer_name: str | None = Field(default=None, description="Name of the filing entity.")
    accession_number: str | None = Field(default=None, description="SEC accession number.")


class MassiveCompanyFilingsFetcher(
    Fetcher[CompanyFilingsQueryParams, list[MassiveCompanyFilingsData]]
):
    """SEC filing index, newest first (up to 1000 rows)."""

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/index",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> CompanyFilingsQueryParams:
        """Validate query params."""
        return CompanyFilingsQueryParams(**params)

    @staticmethod
    async def aextract_data(
        query: CompanyFilingsQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return index rows; a comma list of symbols uses ``ticker.any_of``."""
        key = "ticker.any_of" if query.symbol and "," in query.symbol else "ticker"
        params = {key: query.symbol, "sort": "filing_date.desc", "limit": 1000}
        return await massive_get(credentials, INDEX, params, limit=1000)

    @staticmethod
    def transform_data(
        query: CompanyFilingsQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveCompanyFilingsData]:
        """Map index rows to the standard fields."""
        return [
            MassiveCompanyFilingsData(
                filing_date=r["filing_date"],
                report_type=r.get("form_type"),
                report_url=r["filing_url"],
                symbol=r.get("ticker"),
                cik=r.get("cik"),
                issuer_name=r.get("issuer_name"),
                accession_number=r.get("accession_number"),
            )
            for r in data
        ]


class MassiveForm13FHRData(Form13FHRData):
    """Massive Form 13F-HR Data (one holding)."""

    filer_name: str | None = Field(default=None, description="Institutional manager name.")
    filer_cik: str | None = Field(default=None, description="Manager CIK.")
    accession_number: str | None = Field(default=None, description="SEC accession number.")
    filing_date: str | None = Field(default=None, description="Date the filing was submitted.")


class MassiveForm13FHRFetcher(Fetcher[Form13FHRQueryParams, list[MassiveForm13FHRData]]):
    """13F-HR holdings of one manager, identified by CIK.

    Massive has no period filter, so rows are paged newest-filing-first and paging stops once the
    requested period(s) are covered; a filer with more than 20000 rows is truncated.
    """

    doc_endpoints: tuple[str, ...] = ("rest/stocks/filings/13-f-filings",)

    @staticmethod
    def transform_query(params: dict[str, Any]) -> Form13FHRQueryParams:
        """Validate query params; Massive filters 13F by filer CIK only."""
        query = Form13FHRQueryParams(**params)
        if not query.symbol.isdigit():
            raise OpenBBError("Massive 13F-HR lookup needs the manager's CIK as `symbol`.")
        return query

    @staticmethod
    async def aextract_data(
        query: Form13FHRQueryParams, credentials: dict[str, str] | None, **kwargs: Any
    ) -> list[dict]:
        """Return holdings of the requested period(s), newest first."""
        params = {"filer_cik": query.symbol.zfill(10), "sort": "filing_date.desc", "limit": 1000}
        want = query.limit or 1
        target = query.date.isoformat() if query.date else None

        def enough(rows: list[dict]) -> bool:
            # rows are newest filing first, which is assumed to track period order (an amendment
            # filed late for an old period could break this); stop once past the wanted period(s)
            if not rows:
                return False
            if target:
                return rows[-1].get("period", "") < target
            return len({r["period"] for r in rows}) > want

        rows = await massive_get(credentials, FORM_13F, params, limit=MAX_13F_ROWS, stop=enough)
        if target:
            rows = [r for r in rows if r.get("period") == target]
        else:
            periods = sorted({r["period"] for r in rows}, reverse=True)[:want]
            rows = [r for r in rows if r["period"] in periods]
        if not rows:
            raise EmptyDataError()
        return rows

    @staticmethod
    def transform_data(
        query: Form13FHRQueryParams, data: list[dict], **kwargs: Any
    ) -> list[MassiveForm13FHRData]:
        """Map holdings; ``asset_class`` is Massive's ``title_of_class`` (e.g. COM)."""
        return [
            MassiveForm13FHRData(
                period_ending=r["period"],
                issuer=r["issuer_name"],
                cusip=r["cusip"],
                asset_class=r.get("title_of_class") or "",
                security_type=r.get("shares_or_principal_type"),
                option_type=r.get("put_call"),
                investment_discretion=r.get("investment_discretion"),
                voting_authority_sole=r.get("voting_authority_sole"),
                voting_authority_shared=r.get("voting_authority_shared"),
                voting_authority_none=r.get("voting_authority_none"),
                principal_amount=r["shares_or_principal_amount"],
                value=r["market_value"],
                filer_name=r.get("filer_name"),
                filer_cik=r.get("filer_cik"),
                accession_number=r.get("accession_number"),
                filing_date=r.get("filing_date"),
            )
            for r in data
        ]
