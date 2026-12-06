# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
from datetime import datetime, timedelta, tzinfo

import pytest

from app import series


def clear_cache():
    cache = getattr(series, "_iso_datetime", None)
    if cache is not None:
        cache.cache_clear()


def test_repeated_iso_comparisons_parse_once_without_caching_history_rows(monkeypatch):
    calls = []
    clear_cache()

    class CountingDatetime(datetime):
        @classmethod
        def fromisoformat(cls, text):
            calls.append(text)
            return datetime.fromisoformat(text)

    monkeypatch.setattr(series, "datetime", CountingDatetime)
    text = "2026-12-02T12:34:56.123456+02:00"
    try:
        assert series._row_dt(text) == series._row_dt(text) == datetime(2026, 12, 2, 10, 34, 56, 123456)
        assert calls == [text]
    finally:
        clear_cache()


def test_date_reuse_keeps_provider_price_corrections_and_original_wire_text():
    text = "2024-01-01T02:00:00+02:00"
    row = {"date": text, "close": 1}
    tick = {"date": datetime(2024, 1, 1, 0, 1), "close": 2}
    assert series.stitch([row], [tick], tick["date"])[0]["close"] == 1
    row["close"] = 99
    result = series.stitch([row], [tick], tick["date"])
    assert result[0] is row and result[0]["close"] == 99 and result[0]["date"] == text


def test_nanosecond_strings_keep_values_without_sharing_mutable_timestamp_objects():
    import pandas as pd
    text = "2024-01-01T02:00:00.000123789+02:00"
    first = series._row_dt(text)
    if hasattr(first, "__dict__"):
        first.caller_notes = ["private"]
    second = series._row_dt(text)
    assert not hasattr(second, "caller_notes")
    assert isinstance(first, pd.Timestamp) and first is not second
    assert first.value == second.value == 1704067200000123789
    assert first.tzinfo is second.tzinfo is None


def test_native_datetime_with_mutable_timezone_is_normalized_each_time():
    class Offset(tzinfo):
        hours = 2

        def utcoffset(self, stamp):
            return timedelta(hours=self.hours)

        def dst(self, stamp):
            return timedelta(0)

    zone = Offset()
    stamp = datetime(2024, 1, 1, 2, tzinfo=zone)
    assert series._row_dt(stamp) == datetime(2024, 1, 1)
    zone.hours = 1
    assert series._row_dt(stamp) == datetime(2024, 1, 1, 1)


def test_string_coercion_is_not_cached_by_mutable_source_identity():
    class MutableText:
        text = "2024-01-01"

        def __str__(self):
            return self.text

    value = MutableText()
    assert series._row_dt(value) == datetime(2024, 1, 1)
    value.text = "2024-01-02"
    assert series._row_dt(value) == datetime(2024, 1, 2)


def test_custom_string_hash_is_not_used_for_cache_keys():
    class Text(str):
        def __hash__(self):
            raise AssertionError("mutable/custom keys must not enter cache")

    class Value:
        def __str__(self):
            return Text("2024-01-01")

    assert series._row_dt(Value()) == datetime(2024, 1, 1)


def test_invalid_dates_and_precision_errors_are_not_retained():
    clear_cache()
    try:
        for _ in range(2):
            for text in ["invalid", "2500-01-01T00:00:00.000000123", "2024-01-01T00:00:00.0000001234"]:
                with pytest.raises(ValueError):
                    series._row_dt(text)
        cache = getattr(series, "_iso_datetime", None)
        if cache is not None:
            assert cache.cache_info().currsize == 0
    finally:
        clear_cache()


def test_parse_cache_is_bounded_and_eviction_does_not_change_values():
    cache = getattr(series, "_iso_datetime", None)
    assert cache is not None, "bounded parse cache is absent"
    cache.cache_clear()
    try:
        capacity = cache.cache_info().maxsize
        assert capacity == 32768
        start = datetime(2024, 1, 1)
        for i in range(capacity+1):
            stamp = start+timedelta(minutes=i)
            assert series._row_dt(stamp.isoformat()) == stamp
        assert cache.cache_info().currsize == capacity
        before = cache.cache_info().misses
        assert series._row_dt(start.isoformat()) == start
        assert cache.cache_info().misses == before+1
    finally:
        cache.cache_clear()


def test_successful_oversized_parse_is_not_retained(monkeypatch):
    # Exercise the admission bound even if a future ISO parser accepts longer text.
    cache = getattr(series, "_iso_datetime", None)
    assert cache is not None
    cache.cache_clear()
    calls = []

    class ExtendedDatetime(datetime):
        @classmethod
        def fromisoformat(cls, text):
            calls.append(text)
            return datetime(2024, 1, 1)

    monkeypatch.setattr(series, "datetime", ExtendedDatetime)
    text = "extended-date:" + "x"*128
    try:
        assert series._row_dt(text) == series._row_dt(text) == datetime(2024, 1, 1)
        assert calls == [text, text]
        assert cache.cache_info().currsize == cache.cache_info().hits == 0
    finally:
        cache.cache_clear()


def test_native_timezone_truthiness_cannot_skip_utc_normalization():
    class Offset(tzinfo):
        def __bool__(self):
            return False

        def utcoffset(self, stamp):
            return timedelta(hours=2)

        def dst(self, stamp):
            return timedelta(0)

    stamp = datetime(2024, 1, 1, 2, tzinfo=Offset())
    assert series._row_dt(stamp) == datetime(2024, 1, 1)
    assert series._row_dt(stamp).tzinfo is None
