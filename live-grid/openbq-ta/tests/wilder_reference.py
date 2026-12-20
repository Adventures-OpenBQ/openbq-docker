# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Wilder's studies exactly as his work sheets compute them. TEST REFERENCE ONLY.

J. Welles Wilder Jr., New Concepts in Technical Trading Systems (Trend Research,
1978) starts every average as the plain mean of its first `period` values. The
engine does not: it runs the same recurrence from the first value alone, which
agrees with this only after a long warm-up. Nothing here is imported by the
product; a study that used this start would have to say it follows Wilder's text.

Plain loops on purpose: this is the thing the expressions are checked against,
so it should be readable against the book, not clever.
"""

from __future__ import annotations


def wilder_average(values: list[float | None], period: int) -> list[float | None]:
    """Mean of the first `period` values, then (previous * (period - 1) + value) / period."""
    out: list[float | None] = []
    seen: list[float] = []
    average: float | None = None
    for value in values:
        if value is None:
            out.append(None)
            continue
        if average is None:
            seen.append(value)
            if len(seen) == period:
                average = sum(seen) / period
        else:
            average = (average * (period - 1) + value) / period
        out.append(average)
    return out


def true_ranges(bars: list[tuple[float, float, float]]) -> list[float]:
    """True range of (high, low, close) bars; the first bar has only high - low."""
    out = [bars[0][0] - bars[0][1]]
    for (_, _, prev_close), (high, low, _) in zip(bars, bars[1:]):
        out.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    return out


def rsi(closes: list[float], period: int) -> list[float | None]:
    """Section VI: `period` changes need `period + 1` closes."""
    changes = [b - a for a, b in zip(closes, closes[1:])]
    up = wilder_average([None] + [max(c, 0.0) for c in changes], period)
    down = wilder_average([None] + [max(-c, 0.0) for c in changes], period)
    return [None if u is None or d is None or u + d == 0 else 100 * u / (u + d)
            for u, d in zip(up, down)]


def average_true_range(bars: list[tuple[float, float, float]], period: int) -> list[float | None]:
    """Section III, Table 3.4: the first day's range counts."""
    return wilder_average(true_ranges(bars), period)


def directional(bars: list[tuple[float, float, float]], period: int) -> dict[str, list]:
    """Section IV: +DI, -DI and ADX.

    The work sheet has no true range for its first day yet divides the first
    totals by the full period, so day one counts as zero in all three averages
    and the first DI falls on bar `period`. ADX starts as the mean of the first
    `period` DX values.
    """
    plus, minus = [0.0], [0.0]
    for (h0, l0, _), (h1, l1, _) in zip(bars, bars[1:]):
        up, down = h1 - h0, l0 - l1
        plus.append(up if up > down and up > 0 else 0.0)
        minus.append(down if down > up and down > 0 else 0.0)
    tr = wilder_average([0.0] + true_ranges(bars)[1:], period)
    plus_avg, minus_avg = wilder_average(plus, period), wilder_average(minus, period)
    di_plus: list[float | None] = []
    di_minus: list[float | None] = []
    dx: list[float | None] = []
    for i, (t, p, m) in enumerate(zip(tr, plus_avg, minus_avg)):
        if i < period or not t:
            di_plus.append(None)
            di_minus.append(None)
            dx.append(None)
            continue
        dp, dm = 100 * p / t, 100 * m / t
        di_plus.append(dp)
        di_minus.append(dm)
        dx.append(100 * abs(dp - dm) / (dp + dm) if dp + dm else None)
    return {"di_plus": di_plus, "di_minus": di_minus, "adx": wilder_average(dx, period)}
