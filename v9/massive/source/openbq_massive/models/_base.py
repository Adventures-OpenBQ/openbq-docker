# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Shared pieces for Massive passthrough fetchers: query-to-parameter mapping and a generic base."""

from collections.abc import Mapping
from datetime import date as dateType
from typing import Any, ClassVar

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Fetcher, Q, R

from openbq_massive.models._client import massive_get


def api_params(values: Mapping[str, Any], rename: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Massive request parameters: None dropped, dates ISO, bools lowercase, keys renamed."""
    out: dict[str, Any] = {}
    for k, v in values.items():
        if v is None:
            continue
        if isinstance(v, dateType):
            v = v.isoformat()
        elif isinstance(v, bool):
            v = str(v).lower()
        out[(rename or {}).get(k, k)] = v
    return out


class PassthroughFetcher(Fetcher[Q, R]):
    """GET ``prefix + path`` (``{symbol}`` is substituted) and map rows onto the row model.

    Concrete classes subclass ``PassthroughFetcher[Query, list[Row]]`` so openbb's type
    resolution (``query_params_type``, ``data_type``) sees their own types. Families override
    ``aextract_data`` and/or ``transform_data`` where the endpoint shape differs.
    """

    path: ClassVar[str]
    prefix: ClassVar[str] = ""
    page_max: ClassVar[int] = 1000
    rename: ClassVar[dict[str, str]] = {}

    @classmethod
    def transform_query(cls, params: dict[str, Any]) -> Q:
        """Validate query params."""
        return cls.query_params_type(**params)

    @classmethod
    async def aextract_data(cls, query: Q, credentials: dict[str, str] | None, **kwargs: Any) -> list[dict]:
        """Return the endpoint's rows, paging ``limit`` rows total."""
        params = api_params(query.model_dump(), cls.rename)
        path = cls.path.format(symbol=params.pop("ticker", "")) if "{symbol}" in cls.path else cls.path
        limit = params["limit"]
        params["limit"] = min(limit, cls.page_max)
        return await massive_get(credentials, cls.prefix + path, params, limit=limit)

    @classmethod
    def transform_data(cls, query: Q, data: list[dict], **kwargs: Any) -> list[Data]:
        """Map rows onto the row model; Massive's ``ticker`` becomes ``symbol``."""
        out = []
        for r in data:
            r = dict(r)
            if "ticker" in r:
                r["symbol"] = r.pop("ticker")
            out.append(cls.data_type(**r))
        return out
