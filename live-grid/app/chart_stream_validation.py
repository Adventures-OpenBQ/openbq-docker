"""Prepared frozen-schema checks for outgoing frames; no cached data/results."""

import math
import re
from . import chart_stream_protocol as protocol

_TYPE_BITS = {
    "object": 1,
    "array": 2,
    "string": 4,
    "integer": 8,
    "number": 16,
    "boolean": 32,
    "null": 64,
}


def _prepare(schema, memo):
    if "$ref" in schema:
        return _prepare(protocol._SCHEMA["$defs"][schema["$ref"].split("/")[-1]], memo)
    key = id(schema)
    if key in memo:
        return memo[key]
    one = tuple(_prepare(s, memo) for s in schema["oneOf"]) if "oneOf" in schema else None
    any_of = tuple(_prepare(s, memo) for s in schema["anyOf"]) if "anyOf" in schema else None
    has_const, constant = "const" in schema, schema.get("const")
    enum = tuple(schema["enum"]) if "enum" in schema else None
    types = schema.get("type", ())
    types = (types,) if isinstance(types, str) else types
    type_bits = 0
    for name in types:
        type_bits |= _TYPE_BITS[name]
    props = {k: _prepare(s, memo) for k, s in schema.get("properties", {}).items()}
    required, allowed = frozenset(schema.get("required", ())), frozenset(props)
    forbid_extra = schema.get("additionalProperties") is False
    max_items = schema.get("maxItems")
    item_check = _prepare(schema.get("items", {}), memo) if "items" in schema else None
    min_length, max_length = schema.get("minLength", 0), schema.get("maxLength")
    pattern = schema.get("pattern")
    match = re.compile(pattern).fullmatch if pattern else None
    sequence = pattern == "^(0|[1-9][0-9]{0,18})$"
    minimum, maximum = schema.get("minimum"), schema.get("maximum")
    conditions = tuple(
        (
            _prepare(c["if"], memo),
            _prepare(c.get("then", {}), memo),
            _prepare(c.get("else", {}), memo),
        )
        for c in schema.get("allOf", ())
    )
    not_check = _prepare(schema["not"], memo) if "not" in schema else None

    def check(value):
        value_type = type(value)
        # Identity checks avoid user-defined metaclass equality/hash hooks.
        if value_type is dict:
            kind = 1
            if any(type(k) is not str for k in value):
                return protocol.validate(value, schema)
        elif value_type is list:
            kind = 2
        elif value_type is str:
            kind = 4
        elif value_type is int:
            kind = 24  # integer and number; bool is deliberately separate.
        elif value_type is float:
            kind = 16
        elif value_type is bool:
            kind = 32
        elif value_type is type(None):
            kind = 64
        else:
            return protocol.validate(value, schema)
        if one is not None:
            hits = 0
            for candidate in one:
                try:
                    candidate(value)
                    hits += 1
                except ValueError:
                    pass
            if hits != 1:
                raise ValueError("invalid frame structure")
        if any_of is not None:
            for candidate in any_of:
                try:
                    candidate(value)
                    break
                except ValueError:
                    pass
            else:
                raise ValueError("invalid alternative")
        if has_const and (value_type is not type(constant) or value != constant):
            raise ValueError("invalid constant")
        if enum is not None and value not in enum:
            raise ValueError("invalid enum")
        if type_bits and not (kind & type_bits):
            raise ValueError("invalid type")
        if kind == 1:
            if not required.issubset(value):
                raise ValueError("missing field")
            if forbid_extra and value.keys() - allowed:
                raise ValueError("unknown field")
            for name, member in value.items():
                member_check = props.get(name)
                if member_check is not None:
                    member_check(member)
        if kind == 2:
            if max_items is not None and len(value) > max_items:
                raise ValueError("too many items")
            for member in value:
                if item_check is not None:
                    item_check(member)
                else:
                    # The reference dialect checks finite numbers even for {}.
                    protocol.validate(member, {})
        if kind == 4:
            n = len(value)
            if n < min_length or (max_length is not None and n > max_length):
                raise ValueError("invalid length")
            if match is not None and not match(value):
                raise ValueError("invalid string")
            if sequence and int(value) > protocol.MAX_SEQ:
                raise ValueError("sequence out of range")
        if kind in (16, 24):
            if (
                not math.isfinite(value)
                or (minimum is not None and value < minimum)
                or (maximum is not None and value > maximum)
            ):
                raise ValueError("invalid number")
        for condition, yes, no in conditions:
            try:
                condition(value)
            except ValueError:
                no(value)
            else:
                yes(value)
        if not_check is not None:
            try:
                not_check(value)
            except ValueError:
                pass
            else:
                raise ValueError("forbidden field")

    # A required key forbidden by the other closed object makes these
    # branches mutually exclusive. Snapshot rows are the tick/candle case.
    if set(schema) == {"oneOf"} and len(one) == 2:
        left, right = (
            protocol._SCHEMA["$defs"][part["$ref"].split("/")[-1]] if "$ref" in part else part
            for part in schema["oneOf"]
        )
        if (
            left.get("type") == right.get("type") == "object"
            and right.get("additionalProperties") is False
        ):
            marker = next(
                (k for k in left.get("required", ()) if k not in right.get("properties", {})), None
            )
            if marker is not None:

                def check_disjoint(value):
                    if type(value) is not dict or any(type(k) is not str for k in value):
                        return check(value)
                    selected = one[0] if marker in value else one[1]
                    try:
                        selected(value)
                    except ValueError:
                        raise ValueError("invalid frame structure") from None

                memo[key] = check_disjoint
                return check_disjoint

    memo[key] = check
    return check


_FRAME_CHECK = _prepare(protocol._SCHEMA, {})


def validate_outgoing_frame(value):
    """Check every value against the prepared, unchanged protocol-v1 schema."""
    return _FRAME_CHECK(value)
