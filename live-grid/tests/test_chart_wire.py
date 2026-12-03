"""Lossless wire conversion, native fallbacks and builtin discovery budget."""

import builtins
import math
from datetime import date, datetime

import numpy as np
import pytest

from app import chart_stream_protocol as protocol


def test_plain_snapshot_copies_containers_without_native_discovery(monkeypatch):
    row = {
        "tick_id": {"epoch": "owned", "seq": "9007199254740993"},
        "time": "2026-11-20T14:30:00.123456789Z",
        "sym": "AAPL",
        "price": 1.25,
        "size": 2,
        "optional": None,
        "flag": False,
    }
    original = {"items": [row] * 64, "metadata": ("unicode-é", True, b"bytes")}
    probes = []

    def observed(value, name):
        probes.append(name)
        return builtins.hasattr(value, name)

    monkeypatch.setattr(protocol, "hasattr", observed, raising=False)
    result = protocol.wire(original)
    assert result == {"items": [row] * 64, "metadata": ["unicode-é", True, "bytes"]}
    assert result is not original and result["items"] is not original["items"]
    assert result["items"][0] is not result["items"][1]
    result["items"][0]["tick_id"]["seq"] = "0"
    assert original["items"][0]["tick_id"]["seq"] == "9007199254740993"
    assert result["items"][1]["tick_id"]["seq"] == "9007199254740993"
    assert probes == []


@pytest.mark.parametrize(
    "base,value",
    [
        (str, "ignored"),
        (bytes, b"ignored"),
        (int, 42),
        (float, 1.25),
        (list, ["ignored"]),
        (dict, {"ignored": 1}),
    ],
)
def test_builtin_subclasses_still_use_native_hook_before_container_or_scalar(base, value):
    proxy = type("NativeProxy", (base,), {"py": lambda self: {b"selected": (b"native",)}})
    assert protocol.wire(proxy(value)) == {"selected": ["native"]}


def test_nested_native_hooks_preserve_precedence_and_full_precision():
    calls = []

    class Scalar:
        def item(self):
            calls.append("item")
            return 9007199254740993

    class Native:
        def py(self):
            calls.append("py")
            return {b"nested": ({b"value": Scalar()},)}

        def item(self):
            raise AssertionError("py takes precedence")

    assert protocol.wire(Native()) == {"nested": [{"value": 9007199254740993}]}
    assert calls == ["py", "item"]


def test_numpy_scalars_and_submillisecond_datetime_keep_existing_conversion():
    stamp = np.datetime64("2026-11-20T14:30:00.123456789", "ns")
    assert protocol.wire(stamp) == stamp.astype("int64").item()
    assert type(protocol.wire(np.int64(9007199254740993))) is int
    assert protocol.wire(np.int64(9007199254740993)) == 9007199254740993
    assert type(protocol.wire(np.float64(1.25))) is float
    for value in (math.nan, math.inf, -math.inf):
        result = protocol.wire(np.float64(value))
        assert math.isnan(result) if math.isnan(value) else result == value


@pytest.mark.parametrize(
    "value",
    [date(2026, 11, 20), datetime(2026, 11, 20), np.datetime64("2026-11-20", "D"), object()],
)
def test_unsupported_native_dates_and_values_still_reject(value):
    with pytest.raises(ValueError, match="unsupported native value"):
        protocol.wire({"nested": [value]})


def test_invalid_native_utf8_still_rejects():
    with pytest.raises(UnicodeDecodeError):
        protocol.wire({"nested": (b"\xff",)})
