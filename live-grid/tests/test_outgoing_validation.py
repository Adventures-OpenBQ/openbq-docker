"""Frozen-schema conformance and enqueue work-budget regressions."""

import copy
import json
import math
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import chart_stream_protocol as protocol
from app.chart_stream import Connection

EXAMPLES = json.loads(
    (Path(__file__).parents[1] / "app/resources/chart-stream-v1.examples.json").read_text()
)
FRAMES = [frame for example in EXAMPLES for frame in example["frames"]]


def test_outgoing_enqueue_does_not_reinterpret_schema_per_scalar(monkeypatch):
    frame = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    frame["items"] *= 64
    interpreted = []
    original = protocol.validate

    def observe(value, schema=None):
        interpreted.append(schema)
        return original(value, schema)

    monkeypatch.setattr(protocol, "validate", observe)
    connection = Connection(SimpleNamespace(pending_bytes=0), None)
    connection.enqueue(frame)
    assert json.loads(connection.pending[0]["text"]) == frame
    connection.release(connection.pending[0])
    assert connection.bytes == connection.service.pending_bytes == 0
    # Performance budget: valid plain-data frames still get checked, without
    # rebuilding/interpreting schema metadata at each nested value.
    assert interpreted == []


def outcome(check, value):
    try:
        check(copy.deepcopy(value))
    except (ValueError, TypeError, OverflowError, KeyError) as exc:
        return type(exc)
    return None


def paths(value, prefix=()):
    yield prefix, value
    if isinstance(value, dict):
        for key, child in value.items():
            yield from paths(child, prefix + (key,))
    elif isinstance(value, list):
        for key, child in enumerate(value):
            yield from paths(child, prefix + (key,))


def replace(value, path, replacement):
    if not path:
        return replacement
    result = copy.deepcopy(value)
    parent = result
    for key in path[:-1]:
        parent = parent[key]
    parent[path[-1]] = replacement
    return result


@pytest.mark.parametrize("frame", FRAMES)
def test_frozen_examples_and_adversarial_mutations_match_reference(frame):
    from app.chart_stream_validation import validate_outgoing_frame

    assert outcome(validate_outgoing_frame, frame) is None
    for path, value in paths(frame):
        alternatives = [
            None,
            True,
            False,
            0,
            1,
            -1,
            1.25,
            "",
            "x",
            [],
            {},
            math.nan,
            math.inf,
            -math.inf,
        ]
        if isinstance(value, dict):
            alternatives += [dict(value, unexpected="extra")]
            for key in value:
                missing = dict(value)
                del missing[key]
                alternatives.append(missing)
        if isinstance(value, str):
            alternatives += [
                "0",
                "00",
                "-1",
                "1.0",
                str(2**63 - 1),
                str(2**63),
                "9" * 100,
                "x" * 129,
                "2026-99-99T99:99:99Z",
            ]
        for alternative in alternatives:
            changed = replace(frame, path, alternative)
            assert outcome(validate_outgoing_frame, changed) == outcome(
                protocol.validate, changed
            ), (path, alternative)


def test_outgoing_checks_mutations_again_instead_of_caching_valid_data():
    from app.chart_stream_validation import validate_outgoing_frame

    frame = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    validate_outgoing_frame(frame)
    frame["items"][0]["tick_id"]["seq"] = str(2**63)
    with pytest.raises(ValueError):
        validate_outgoing_frame(frame)


def test_unusual_containers_and_scalars_keep_reference_checks():
    from app.chart_stream_validation import validate_outgoing_frame

    class Mapping(dict):
        pass

    class Text(str):
        pass

    class Number(float):
        pass

    for original in FRAMES:
        for frame in [Mapping(original), dict(original, type=Text(original["type"]))]:
            assert outcome(validate_outgoing_frame, frame) == outcome(protocol.validate, frame)
    tick = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    for price in [Number(1.5), Number(math.nan), Number(math.inf)]:
        tick["items"][0]["price"] = price
        assert outcome(validate_outgoing_frame, tick) == outcome(protocol.validate, tick)


def test_outgoing_checks_last_item_and_array_ceiling():
    from app.chart_stream_validation import validate_outgoing_frame

    frame = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    good = frame["items"][0]
    bad = copy.deepcopy(good)
    bad["tick_id"]["seq"] = "00"
    for items in [[good] * 7999 + [bad], [good] * 10001]:
        frame["items"] = items
        with pytest.raises(ValueError):
            validate_outgoing_frame(frame)
        assert outcome(validate_outgoing_frame, frame) == outcome(protocol.validate, frame)


def test_invalid_outgoing_frame_does_not_consume_queue_budget():
    frame = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    frame["items"][0]["price"] = True
    connection = Connection(SimpleNamespace(pending_bytes=0), None)
    with pytest.raises(ValueError):
        connection.enqueue(frame)
    assert connection.bytes == connection.service.pending_bytes == 0
    assert not connection.pending and connection.queue.empty()


def test_valid_tick_does_not_raise_a_schema_mismatch_per_item():
    import sys
    from app import chart_stream_validation as validators

    frame = copy.deepcopy(next(f for f in FRAMES if f["type"] == "snapshot_chunk"))
    tick = frame["items"][0]
    assert "tick_id" in tick
    filename = validators.__file__

    def failures(count):
        exceptions = []

        def observe(call_frame, event, arg):
            if call_frame.f_code.co_filename != filename:
                return None
            if event == "exception" and arg[0] is ValueError:
                exceptions.append(arg[1])
            return observe

        frame["items"] = [tick] * count
        previous = sys.gettrace()
        sys.settrace(observe)
        try:
            validators.validate_outgoing_frame(frame)
        finally:
            sys.settrace(previous)
        return len(exceptions)

    assert failures(32) == failures(1)
