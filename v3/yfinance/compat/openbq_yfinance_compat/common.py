# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Single-symbol queries for dashboard statements."""

from openbb_core.provider.abstract.query_params import QueryParams
from pydantic import Field, field_validator


class SymbolQuery(QueryParams):
    symbol: str = Field(
        description="One Yahoo Finance symbol, including its exchange suffix."
    )

    @field_validator("symbol")
    @classmethod
    def symbol_value(cls, value: str) -> str:
        value = value.strip().upper()
        if not value or "," in value:
            raise ValueError("Provide one non-empty Yahoo symbol.")
        return value
