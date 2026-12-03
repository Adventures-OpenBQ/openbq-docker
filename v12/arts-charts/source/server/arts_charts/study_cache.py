# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""Process-local shared Polars work, keyed by full input content rather than clock time."""
from __future__ import annotations

import asyncio
import hashlib
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from copy import deepcopy
from dataclasses import dataclass

import polars as pl

Result = tuple[pl.DataFrame, list]


def _revision(frames: Mapping[str, pl.DataFrame | None]) -> str:
    digest = hashlib.sha256()
    for name, frame in sorted(frames.items()):
        label = name.encode()
        digest.update(len(label).to_bytes(8, "big"))
        digest.update(label)
        if frame is None:
            digest.update(b"N")
        else:
            data = frame.serialize()
            digest.update(b"F" + len(data).to_bytes(8, "big"))
            digest.update(data)
    return digest.hexdigest()


@dataclass
class _Entry:
    revision: str
    result: Result
    size: int
    sequence: int


def _copy(result: Result) -> Result:
    # Polars clone is cheap, sharing immutable Arrow buffers with copy-on-write operations.
    return result[0].clone(), deepcopy(result[1])


class SharedCalculations:
    """One newest completed revision per context, plus shielded in-flight work.

    Both hashing and engine jobs occupy the same bounded worker slots. A cancelled
    subscriber cannot release a slot while its worker thread is still running.
    Aggregate stats contain no cache keys, inputs, symbols or study parameters.
    """

    def __init__(self, *, max_entries=128, max_bytes=64 * 1024 * 1024,
                 max_input_bytes=16 * 1024 * 1024, max_pending=32, workers=4):
        if min(max_entries, max_bytes, max_input_bytes, max_pending, workers) <= 0:
            raise ValueError("study cache limits must be positive")
        self.max_entries, self.max_bytes = max_entries, max_bytes
        self.max_input_bytes, self.max_pending = max_input_bytes, max_pending
        self._slots = asyncio.Semaphore(workers)
        self._preparing: set[asyncio.Task] = set()
        self._inflight: dict[tuple[str, str], asyncio.Task] = {}
        self._cache: OrderedDict[str, _Entry] = OrderedDict()
        self._latest: dict[str, int] = {}
        self._bytes, self._sequence = 0, 0
        self._counts = dict(hits=0, shared=0, misses=0, computations=0, failures=0,
                            evictions=0, rejected=0)

    def stats(self) -> dict[str, int]:
        return {**self._counts, "entries": len(self._cache), "bytes": self._bytes,
                "inflight": len(self._inflight), "preparing": len(self._preparing)}

    def _forget_unused(self, context: str) -> None:
        if context not in self._cache and not any(key[0] == context for key in self._inflight):
            self._latest.pop(context, None)

    async def get(self, context: str, frames: Mapping[str, pl.DataFrame | None],
                  compute: Callable[[], Awaitable[Result]], *, valid=lambda: True) -> Result:
        if sum(f.estimated_size() for f in frames.values() if f is not None) > self.max_input_bytes:
            self._counts["rejected"] += 1
            raise ValueError("STUDY_INPUT_LIMIT")
        if len(self._preparing) >= self.max_pending or (
            len(self._inflight) >= self.max_pending
            and not any(key[0] == context for key in self._inflight)
        ):
            self._counts["rejected"] += 1
            raise ValueError("STUDY_BUSY")

        async def prepare():
            async with self._slots:
                return await asyncio.to_thread(_revision, frames)

        preparation = asyncio.create_task(prepare())
        self._preparing.add(preparation)

        def prepared(done):
            self._preparing.discard(done)
            if not done.cancelled():
                done.exception()  # consume failures even if its only subscriber disconnected

        preparation.add_done_callback(prepared)
        revision = await asyncio.shield(preparation)
        if not valid():
            raise ValueError("STUDY_DEFINITION_CHANGED")
        cached = self._cache.get(context)
        if cached is not None and cached.revision == revision:
            self._cache.move_to_end(context)
            self._counts["hits"] += 1
            return _copy(cached.result)
        key = context, revision
        task = self._inflight.get(key)
        if task is not None:
            self._counts["shared"] += 1
        else:
            if len(self._inflight) >= self.max_pending:
                self._counts["rejected"] += 1
                raise ValueError("STUDY_BUSY")
            self._counts["misses"] += 1
            self._sequence += 1
            sequence = self._sequence
            self._latest[context] = sequence

            async def calculate():
                async with self._slots:
                    if not valid():
                        raise ValueError("STUDY_DEFINITION_CHANGED")
                    self._counts["computations"] += 1
                    result = await compute()
                    if not valid():
                        raise ValueError("STUDY_DEFINITION_CHANGED")
                    return result

            task = asyncio.create_task(calculate())
            self._inflight[key] = task

            def completed(done):
                self._inflight.pop(key, None)
                try:
                    if done.cancelled() or done.exception() is not None:
                        self._counts["failures"] += 1
                        return
                    result = done.result()
                    # A custom study can report a transient error as a note. Retry next time.
                    if result[1] or self._latest.get(context) != sequence:
                        return
                    size = result[0].estimated_size() + len(context.encode()) + len(revision)
                    if size > self.max_bytes:
                        return
                    previous = self._cache.pop(context, None)
                    if previous is not None:
                        self._bytes -= previous.size
                    self._cache[context] = _Entry(revision, _copy(result), size, sequence)
                    self._bytes += size
                    while len(self._cache) > self.max_entries or self._bytes > self.max_bytes:
                        evicted_context, evicted = self._cache.popitem(last=False)
                        self._bytes -= evicted.size
                        self._counts["evictions"] += 1
                        self._forget_unused(evicted_context)
                finally:
                    # Keep a watermark after eviction only while an older task can still finish.
                    self._forget_unused(context)

            task.add_done_callback(completed)
        return _copy(await asyncio.shield(task))
