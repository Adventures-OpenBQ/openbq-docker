# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Pandas comparison bounds must reach PyKX through its exact NumPy bridge."""
from datetime import datetime
import sys
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from openbq_kdb.store import _q_timestamp


@pytest.mark.parametrize('stamp', [
    pd.Timestamp('2025-01-01T00:00:00.000000123'),
    pd.Timestamp('1969-12-31T23:59:59.999999999'),
    pd.Timestamp('2025-01-01T02:00:00.000000123+02:00'),
    pd.Timestamp('2025-01-01').as_unit('s'),
    pd.Timestamp('2025-01-01T00:00:00.123').as_unit('ms'),
    pd.Timestamp('2025-01-01T00:00:00.123456').as_unit('us'),
])
def test_pandas_timestamp_bound_uses_exact_numpy_value(monkeypatch, stamp):
    calls = []
    atom = object()

    def construct(value):
        assert type(value) is np.datetime64
        calls.append(value)
        return atom

    monkeypatch.setitem(sys.modules, 'pykx', SimpleNamespace(TimestampAtom=construct))
    assert _q_timestamp(stamp) is atom
    assert len(calls) == 1
    assert pd.Timestamp(calls[0]).value == stamp.value


def test_ordinary_datetime_bound_keeps_the_existing_constructor_input(monkeypatch):
    stamp = datetime(2025, 1, 1)
    calls = []
    monkeypatch.setitem(sys.modules, 'pykx', SimpleNamespace(TimestampAtom=lambda value: calls.append(value)))
    _q_timestamp(stamp)
    assert len(calls) == 1 and calls[0] is stamp
