# Exact history-window bounds and reusable timestamp interpretation

This port targets public release/v10 at f38a893. Its chart-stream, interval,
resampling, wire-format and quote-delivery implementation is preserved.

Python's ISO parser discards fractional digits beyond microseconds. History
clipping could include neighboring timestamps around a precise start/end.
Date-only end bounds also excluded the day's final 999 nanoseconds. Comparisons
now retain 7–9 fractional digits as exact UTC nanoseconds and cover the complete
inclusive day. Unsupported precise ranges/formats raise ValueError instead of
rounding; the lower-bound helper propagates that precision error instead of
widening the window. Ordinary invalid-input fallbacks remain.

Interpretation reuse is bounded to 32,768 exact string keys, each at most 128
characters. Values are immutable datetime interpretations or integer ns, never
bars, prices or mutable Timestamp objects. Precise callers receive fresh Timestamp
instances. Mutable native timezones are normalized on every call, including
timezone objects with false truthiness. Provider price corrections and mutable
source string coercions remain visible.

Native-leading joins prepare compatible naive comparison bounds once per call.
Only exact Timestamp row operands use them; custom datetime operands, aware
inputs, wide bounds and unsupported containers retain their original behavior.
Original rows, timestamp text, stable duplicate ordering and sorting keys remain.

Lake read-back also prepares request bounds once, rather than reconstructing them
inside every trade/bar filter and q range calculation. A 1,200-trade regression
fixture originally evaluated its lower bound 1,221 times; filtering plus final
clipping now requires at most two evaluations. This is a deterministic work-budget
check, not an end-to-end latency measurement.

## The q boundary bridge is part of the fix

Exact bounds can be pandas Timestamp objects. Actual PyKX conversion rejected
these through its Python-datetime path, even though mock store tests accepted
them. _q_timestamp now converts only exact pandas Timestamp inputs to their exact
NumPy datetime64 representation before calling the existing TimestampAtom
constructor. Ordinary datetime inputs are forwarded unchanged; K-object
construction stays in the existing owner-thread path.

Eight real local scalar roundtrips pass with release-pinned pandas 3.0.6,
NumPy 2.5.3 and PyKX 4.1.0: ns fractions, the final ns of a day, a negative Unix
epoch instant, a UTC offset, and s/ms/us/ns resolutions. The original direct
constructor raises TypeError in this pinned environment. This verifies the scalar
bridge, not remote-q/chart transport or a new wire precision contract.

## Verification

The public baseline passes 663 live-grid tests. The final port passes **699
live-grid tests**, with one skip and 14 network tests deselected, plus **201 kdb
tests**, with 21 skips. These pass with the release-pinned primary runtime above;
unchanged test/tool dependencies are inherited from the existing validation
environment. CI checks the complete repository lock environment.

Forty-three added regression cases cover exact window endpoints, UTC/ns parsing,
date-only coverage, range/precision rejection, cache bounds/eviction/privacy,
source corrections, custom callbacks, native fallback, lake filtering work, and
the q scalar bridge. Precision/cache guards first failed on the public base;
bridge and bound-hoisting guards likewise failed before their fixes.

The current build_series and lake join are exercised with synthetic history and
no vendor requests. Scoped Ruff and whitespace checks pass. Fresh read-only
review found no remaining issue in all three production files.

## Component CPU evidence

The checked-in benchmark loads complete baseline/candidate series modules into
separate namespaces. Six alternating pairs per shape/size execute twelve joins
per observation after one untimed warm-up. Original row identities and full output
ordering are checked outside timing. Hash seed is fixed to zero.

Release-pinned medians for twelve 8k joins:

| Shape | Baseline | Port | Difference |
|---|---:|---:|---:|
| Naive native Timestamp | 54.233 ms | 22.022 ms | −59.4% |
| Native plus string tail | 55.084 ms | 23.162 ms | −58.0% |
| Repeated ISO strings | 17.107 ms | 16.260 ms | −5.0% |
| Python datetime | 8.298 ms | 8.529 ms | +2.8% |
| Aware Timestamp | 202.157 ms | 202.612 ms | +0.2% |

Small adverse controls remain disclosed; no universal speedup is claimed.
At 2k, native is 13.634 → 5.493 ms; ISO strings 4.233 → 3.970 ms, Python datetime
2.039 → 2.085 ms and aware Timestamp 48.819 → 48.690 ms.

The initial development-runtime cohort had a 12.1% adverse aware control. We
retained the original public native normalization statements and collected fresh
same-code A/A and final comparisons. The final development aware ratio is 0.980;
its identical-baseline A/A ratio is 1.027. Neither qualifies an aware-input gain.
Native improvement repeats on both development and release-pinned runtimes.

All four cohorts remain separate: initial development, same-code A/A, final
development and release-pinned. Compressed evidence includes all 480 observations/
240 pairs, source/harness snapshots, hashes and scalar bridge receipts. No
observation is selectively removed. These are warm component thread-CPU
measurements, not application latency, total server CPU or chart capacity claims.
The unfinished reconstruction/copy experiment is excluded.

Reproduce the final comparison:

    PYTHONHASHSEED=0 python scripts/benchmark-series-timestamps.py \
      --baseline-ref f38a893 --output /tmp/series-benchmark.json

Adding --current-ref f38a893 runs an identical-code control. The manifest binds
the final files and compressed evidence. The archive contains only evidence.json
with a relative member path and has no deployment details or local home paths.
