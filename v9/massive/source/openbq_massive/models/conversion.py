# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Massive-specific cross-asset point lookups: currency conversion, crypto last trade, forex last quote."""

from datetime import datetime, timezone
from typing import Any

from openbb_core.provider.abstract.data import Data
from openbb_core.provider.abstract.fetcher import Q, R
from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field, field_validator

from openbq_massive.models._base import PassthroughFetcher, api_params
from openbq_massive.models._client import massive_get_object


class MassivePairQueryParams(QueryParams):
    """A currency pair, upper-cased."""

    from_currency: str = Field(description="Base currency, e.g. AUD or BTC.")
    to_currency: str = Field(description="Quote currency, e.g. USD.")

    @field_validator("from_currency", "to_currency", mode="before")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class MassiveCurrencyConversionQueryParams(MassivePairQueryParams):
    """Currency conversion query."""

    amount: float | None = Field(default=None, description="Amount to convert.")
    precision: int | None = Field(default=None, description="Decimal places of the result.")


class _PairData(Data):
    """Pair symbol and the exchange timestamp of the underlying quote/trade."""

    symbol: str | None = Field(default=None, description="Evaluated pair.")
    exchange: int | None = Field(default=None, description="Exchange id.")
    timestamp: datetime | None = Field(default=None, description="Time of the quote/trade.")

    @field_validator("timestamp", mode="before")
    @classmethod
    def _ms(cls, v: Any) -> Any:
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc) if isinstance(v, int) else v


class MassiveCurrencyConversionData(_PairData):
    """Conversion result."""

    from_currency: str | None = Field(default=None, description="Base currency.")
    to_currency: str | None = Field(default=None, description="Quote currency.")
    initial_amount: float | None = Field(default=None, description="Amount converted.")
    converted: float | None = Field(default=None, description="Converted amount.")
    bid: float | None = Field(default=None, description="Bid used.")
    ask: float | None = Field(default=None, description="Ask used.")


class MassiveCryptoLastTradeData(_PairData):
    """Last crypto trade."""

    price: float | None = Field(default=None, description="Trade price.")
    size: float | None = Field(default=None, description="Trade size.")
    conditions: list[int] | None = Field(default=None, description="Condition codes.")


class MassiveForexLastQuoteData(_PairData):
    """Last forex quote."""

    bid: float | None = Field(default=None, description="Bid.")
    ask: float | None = Field(default=None, description="Ask.")


class _PairFetcher(PassthroughFetcher[Q, R]):
    """GET ``path`` for a pair and flatten the ``last`` object onto the row."""

    @classmethod
    async def aextract_data(cls, query: Q, credentials: dict[str, str] | None, **kwargs: Any) -> dict:
        """Return the raw response body."""
        params = api_params(query.model_dump())
        path = cls.path.format(**{k: params.pop(k) for k in ("from_currency", "to_currency")})
        return await massive_get_object(credentials, path, params)

    @classmethod
    def transform_data(cls, query: Q, data: dict, **kwargs: Any) -> list[Data]:
        """Flatten ``last`` into a single row."""
        row = {k: v for k, v in data.items() if k not in ("last", "request_id", "status", "from", "to", "initialAmount")}
        row.update(data.get("last") or {}, from_currency=data.get("from"), to_currency=data.get("to"),
                   initial_amount=data.get("initialAmount"))
        return [cls.data_type(**row)]


class MassiveCurrencyConversionFetcher(
    _PairFetcher[MassiveCurrencyConversionQueryParams, list[MassiveCurrencyConversionData]]
):
    """Convert an amount between currencies at the last quote."""

    doc_endpoints: tuple[str, ...] = ("rest/forex/currency-conversion",)
    path = "/v1/conversion/{from_currency}/{to_currency}"


class MassiveCryptoLastTradeFetcher(_PairFetcher[MassivePairQueryParams, list[MassiveCryptoLastTradeData]]):
    """Last trade for a crypto pair."""

    doc_endpoints: tuple[str, ...] = ("rest/crypto/trades/last-trade",)
    path = "/v1/last/crypto/{from_currency}/{to_currency}"


class MassiveForexLastQuoteFetcher(_PairFetcher[MassivePairQueryParams, list[MassiveForexLastQuoteData]]):
    """Last quote for a forex pair (needs a plan that includes it; 403 otherwise)."""

    doc_endpoints: tuple[str, ...] = ("rest/forex/quotes/last-quote",)
    path = "/v1/last_quote/currencies/{from_currency}/{to_currency}"
