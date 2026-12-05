# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Exact timestamp boundaries for history clipping and live handoff."""
from datetime import datetime

import pandas as pd
import pytest

from app.series import clip_window, stitch, window_start

D = datetime.fromisoformat


def bar(stamp, close=1.):
    return {'date': D(stamp), 'open': close, 'high': close, 'low': close,
            'close': close, 'volume': 1.}


def test_window_end_keeps_nanoseconds_and_utc_instant():
    import pandas as pd
    from app.series import window_end
    for text in ['2024-01-01T00:00:00.000123789', '2024-01-01T02:00:00.000123789+02:00',
                 '2024-01-01T00:00:00,000123789Z', '20240101T000000.000123789Z']:
        actual = window_end(text)
        assert pd.Timestamp(actual).value == 1704067200000123789
        assert actual.tzinfo is None

def test_date_only_window_end_covers_final_nanosecond():
    import pandas as pd
    from app.series import window_end
    assert pd.Timestamp(window_end('2024-01-01')).value == 1704153599999999999

def test_window_end_keeps_ordinary_inputs_and_wide_date_range():
    from app.series import window_end
    assert window_end('2024-01-01T00:00:00.000123') == D('2024-01-01T00:00:00.000123')
    assert window_end('invalid') == datetime.max
    assert window_end('1600-01-01') == D('1600-01-01T23:59:59.999999')
    assert window_end('2500-01-01') == D('2500-01-01T23:59:59.999999')

@pytest.mark.parametrize('text', ['2500-01-01T00:00:00.000123789',
                                  '2024-01-01T00:00:00.0001237891',
                                  '1677-09-21T00:12:43.145224192',
                                  '2262-04-11T23:47:16.854775808'])
def test_window_end_rejects_unrepresentable_precision(text):
    from app.series import window_end
    with pytest.raises(ValueError, match='nanosecond'):
        window_end(text)

@pytest.mark.parametrize(('text', 'expected'), [
    ('1677-09-21T00:12:43.145224193', -(2**63)+1),
    ('2262-04-11T23:47:16.854775807', 2**63-1),
])
def test_window_end_preserves_pandas_nanosecond_range_endpoints(text, expected):
    from app.series import window_end
    assert window_end(text).value == expected

def test_date_only_window_end_keeps_existing_upper_calendar_rejection():
    from app.series import window_end
    with pytest.raises(OverflowError):
        window_end('9999-12-31')

def test_row_timestamp_comparison_preserves_native_ns_and_timezone_instant():
    import pandas as pd
    from app.series import _row_dt
    expected = 1704067200000123789
    for value in ['2024-01-01T00:00:00.000123789',
                  '2024-01-01T02:00:00.000123789+02:00',
                  pd.Timestamp('2024-01-01T02:00:00.000123789+02:00')]:
        actual = _row_dt(value)
        assert pd.Timestamp(actual).value == expected and actual.tzinfo is None

@pytest.mark.parametrize('through_lake', [False, True])
def test_history_join_uses_exact_ns_for_seam_comparison(through_lake):
    import pandas as pd
    history = [{**bar('2024-01-01'), 'date': f'2024-01-01T00:00:00.00012345{i}'}
               for i in (6, 8)]
    boundary = pd.Timestamp('2024-01-01T00:00:00.000123457')
    tick = {**bar('2024-01-01', 2.), 'date': boundary}
    if through_lake:
        from app.lake import join
        result = join(history, [], [], [tick], boundary)
    else:
        result = stitch(history, [tick], boundary)
    assert result == [history[0], tick]


@pytest.mark.parametrize('offset', ['', '+00:00'])
def test_clip_window_keeps_only_exact_inclusive_ns_endpoint(offset):
    prefix = '2024-01-01T00:00:00.00012345'
    rows = [{'date': prefix+str(i)+offset, 'close': i} for i in [6, 7, 8]]
    boundary = prefix+'7'+offset
    result = clip_window(rows, boundary, boundary)
    assert len(result) == 1 and result[0] is rows[1]
    assert window_start(boundary).value == pd.Timestamp(boundary).value


def test_date_only_clip_window_covers_final_nanosecond():
    rows = [{'date': '2024-01-01T23:59:59.999999999'}, {'date': '2024-01-02T00:00:00'}]
    assert clip_window(rows, '2024-01-01', '2024-01-01') == rows[:1]


@pytest.mark.parametrize('text', ['2500-01-01T00:00:00.000123789',
                                  '2024-01-01T00:00:00.0001237891'])
def test_unrepresentable_start_precision_cannot_widen_the_window(text):
    with pytest.raises(ValueError, match='nanosecond'):
        window_start(text)
    with pytest.raises(ValueError, match='nanosecond'):
        clip_window([], text, '2025-01-01')


def test_invalid_ordinary_start_keeps_existing_unbounded_fallback():
    assert window_start('invalid') == datetime.min


def test_native_dispatch_does_not_add_custom_class_property_callbacks():
    calls = []

    class Date:
        @property
        def __class__(self):
            calls.append('class')
            return Date

        def __str__(self):
            calls.append('str')
            return '2024-01-01'

    row = {'date': Date()}
    tick = {'date': datetime(2024, 1, 2)}
    assert stitch([row], [tick], tick['date']) == [row, tick]
    assert calls == ['class', 'str', 'class', 'str']


def test_native_stitch_preserves_ns_order_duplicates_and_source_changes():
    boundary = datetime(2025, 1, 1)
    earlier = {'date': pd.Timestamp(boundary)-pd.Timedelta(1, unit='ns')}
    later = {'date': pd.Timestamp(boundary)+pd.Timedelta(1, unit='ns')}
    ticks = [{'date': boundary, 'close': 2}, {'date': boundary, 'close': 3}]
    result = stitch([later, earlier], ticks, boundary)
    assert len(result) == 3 and all(a is b for a, b in zip(result, [earlier, *ticks]))
    earlier['date'] = later['date']
    assert stitch([earlier], ticks, boundary) == ticks


def test_native_stitch_uses_original_bound_for_custom_datetime_subclass():
    boundary = datetime(2025, 1, 1, 0, 2)
    seen = []

    class Date(datetime):
        def __lt__(self, other):
            seen.append(other)
            return super().__lt__(other)

    rows = [{'date': pd.Timestamp('2025-01-01')}, {'date': Date(2025, 1, 1, 0, 1)}]
    result = stitch(rows, [{'date': boundary}], boundary)
    assert len(result) == 3 and seen[0] is boundary


def test_stitch_without_ticks_does_not_parse_arbitrary_dates():
    row = {'date': object()}
    history = [row]
    result = stitch(history, [], object())
    assert result is not history and result[0] is row


@pytest.mark.asyncio
async def test_current_build_series_clips_history_at_exact_ns(monkeypatch):
    from datetime import timedelta
    from app import main

    prefix = '2024-01-01T00:00:00.00012345'
    rows = [{**bar('2024-01-01'), 'date': prefix+str(i), 'close': i} for i in [6, 7, 8]]

    async def history(*args):
        return rows, {'cache': 'fixture'}

    monkeypatch.setattr(main, 'fetch_history', history)
    result, meta = await main.build_series('AAPL', '1m', prefix+'7', prefix+'7',
                                           None, timedelta(hours=6))
    assert len(result) == 1 and result[0] is rows[1]
    assert meta['rows_from_ticks'] == 0 and meta['seam'] is None
