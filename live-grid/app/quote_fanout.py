# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Reuse immutable JSON text across quote sockets, without a shared send queue."""
import json
from collections import OrderedDict

_SCALARS = {str, int, float, bool, type(None)}


def _identity(row):
    fields = []
    for key, value in row.items():
        kind = type(value)
        if type(key) is not str or kind not in _SCALARS:
            return None  # nested/mutable values are serialized fresh, never retained
        # Preserve JSON distinctions that ordinary equality erases: 1/1.0/True and -0.0/0.0.
        fields.append((key, kind, repr(value) if kind is float and value == 0.0 else value))
    return tuple(fields)


class QuoteFanout:
    def __init__(self, *, max_entries=2048, max_bytes=2 * 1024 * 1024):
        if min(max_entries, max_bytes) <= 0:
            raise ValueError("quote fanout limits must be positive")
        self.max_entries, self.max_bytes = max_entries, max_bytes
        self._clients, self._bytes = 0, 0
        self._cache = OrderedDict()
        self._counts = dict(encode_attempts=0, cache_hits=0, sent_rows=0, evictions=0)

    def connect(self):
        self._clients += 1

    def disconnect(self):
        self._clients -= 1
        if self._clients < 2:
            self._cache.clear()
            self._bytes = 0

    def stats(self):
        return {**self._counts, "active_sockets": self._clients,
                "retained_rows": len(self._cache), "retained_bytes": self._bytes}

    def _text(self, symbol, row):
        snapshot = dict(row)
        identity = _identity(snapshot)
        held = self._cache.get(symbol)
        if identity is not None and held is not None and held[0] == identity:
            self._cache.move_to_end(symbol)
            self._counts["cache_hits"] += 1
            return held[1]
        self._counts["encode_attempts"] += 1
        # These are Starlette WebSocket.send_json's exact text-mode options.
        text = json.dumps(snapshot, separators=(",", ":"), ensure_ascii=False)
        size = len(text.encode("utf-8"))
        if identity is not None and size <= self.max_bytes:
            previous = self._cache.pop(symbol, None)
            if previous is not None:
                self._bytes -= previous[2]
            self._cache[symbol] = (identity, text, size)
            self._bytes += size
            while len(self._cache) > self.max_entries or self._bytes > self.max_bytes:
                _, removed = self._cache.popitem(last=False)
                self._bytes -= removed[2]
                self._counts["evictions"] += 1
        return text

    async def send(self, ws, symbol, row):
        if self._clients < 2:
            # Keep the original path when there is nobody to share an encoding with.
            self._counts["encode_attempts"] += 1
            await ws.send_json(row)
        else:
            text = self._text(symbol, row)  # no await until immutable text is ready
            await ws.send_text(text)
        self._counts["sent_rows"] += 1

    async def send_batch(self, ws, rows):
        if self._clients < 2:
            self._counts["encode_attempts"] += 1
            await ws.send_json(rows)
        else:
            text = "[" + ",".join(self._text(row["symbol"], row) for row in rows) + "]"
            await ws.send_text(text)
        self._counts["sent_rows"] += len(rows)
