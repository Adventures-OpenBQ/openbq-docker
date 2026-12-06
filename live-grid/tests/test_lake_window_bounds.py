# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Request-constant clipping bounds must not be rebuilt for every trade."""
from datetime import date, timedelta

import pandas as pd
import pytest

from app import lake, series


@pytest.mark.parametrize('count', [120, 1200])
@pytest.mark.asyncio
async def test_lake_filters_prepare_each_request_bound_at_most_twice(monkeypatch, count):
    day = date(2025, 1, 1)
    ticks = pd.DataFrame({'time': pd.date_range('2025-01-01T14:00:00', periods=count, freq='s'),
                          'price': [100.+i % 7 for i in range(count)], 'size': [1.]*count})

    class Reader:
        def wanted_days(self, *args):
            return [day]

        def read_day(self, *args):
            return ticks

    calls = {'start': 0, 'end': 0}
    start, end = series.window_start, series.window_end

    def lower(value):
        calls['start'] += 1
        return start(value)

    def upper(value):
        calls['end'] += 1
        return end(value)

    monkeypatch.setattr(series, 'window_start', lower)
    monkeypatch.setattr(series, 'window_end', upper)
    rows, meta = await lake.series_with_lake('AAPL', '1m', str(day), str(day), None,
                                            timedelta(days=1), [], {}, Reader(),
                                            today=day+timedelta(days=1))
    assert rows and meta['rows_from_lake'] == len(rows)
    assert all(row['date'].date() == day for row in rows)
    assert calls['start'] <= 2 and calls['end'] <= 2
