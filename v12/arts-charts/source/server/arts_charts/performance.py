# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""Opt-in phase durations. No market payloads, identifiers, credentials or retained samples."""
import logging
import os
import time
from contextlib import contextmanager
from typing import Literal

log = logging.getLogger("arts_charts.performance")


@contextmanager
def measure_phase(phase: Literal["study_compute", "socket_send"], revision: int):
    if os.getenv("ARTS_CHARTS_PERF") != "1":
        yield
        return
    start = time.perf_counter()
    try:
        yield
    finally:
        log.info("arts_charts_perf phase=%s revision=%d elapsed_ms=%.3f",
                 phase, revision, (time.perf_counter() - start) * 1000)
