# Combined v10 snapshot qualification — 2026-12-03

PR75's prepared outgoing checks and the wire-conversion improvement work together. In a fresh four-variant comparison, combined snapshot preparation CPU is lower than release and each component alone in every matched block at both 2k and 8k. Correctness, ownership and authenticated native lifecycle checks pass. This supports retaining the independent wire patch alongside PR75; it is not a native latency or live-client capacity result.

## Source scope

- Release baseline: `96562d6dcb202a4462c6ab66a5c29731ca20f596`, including snapshot byte accounting, native owner lifecycle and cursor-batch validation.
- Prepared checks alone: PR75 head `12e5be75df88eb61fcf13c793a6baa98fb4bf28b`.
- Wire alone: baseline plus the peer's exact `chart_stream_pump.py` change. It copies normalized dictionaries/lists into private subscriber containers instead of normalizing the shared cached snapshot again. Direct/custom sources retain conversion through `wire`.
- Combined: PR75 plus that same wire patch and its two regression tests. Patch SHA256: `a9e0b2612ce66b6752b5c65eb5d461ce106143556f84dd6e4d1985e8c29fb566`.

The patch was supplied by the wire fork after explicit coordination; its checkout remains untouched. The category experiment was not included. Qualification uses a separate `codex/v10-combined-snapshot-qualification` branch in the existing isolated worktree. PR75's branch is unchanged. Both forks explicitly released the host before functional work and collection.

## Matched snapshot CPU

Milliseconds of process CPU for complete production `Connection.produce`/enqueue using prebuilt deterministic tick data and an in-memory source:

| Rows | Release | PR75 only | Wire only | Combined | Median paired combined vs release |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2,000 | 53.44 | 38.77 | 50.58 | 35.44 | −33.79% |
| 8,000 | 181.25 | 118.33 | 168.93 | 105.71 | −41.09% |

Combined is lower in **12/12 blocks per size** for each of the three contrasts. Relative to PR75 alone, median paired changes are **−8.71% at 2k and −10.42% at 8k**. Relative to wire alone they are −29.68% and −36.90%. These are new within-block comparisons, not sums of previously measured percentages.

Each size has 12 matched blocks, with all four variants in every block. A balanced four-order Williams design repeats three times; sizes alternate between blocks. Every observation runs in a fresh process with a complete untimed production warmup. One additional warmup block per size is retained but discarded as predeclared. All 104 observations are retained: 96 measured and eight warmups. Actual wire hashes and frame counts match across all four variants in every block; exact rows/order, chunk byte limits, queue byte-budget release and source cleanup are asserted outside CPU clocks.

Four separate same-release A/A pairs per size give median paired changes of −0.03% at 2k and +0.25% at 8k. The 8k control range includes a +7.93% outlier; it remains in the evidence. These 20 observations include 16 measured and four predeclared warmups. No observations were removed after collection. Combined-versus-release order-stratum medians range from −32.56% to −34.85% at 2k and −39.94% to −41.83% at 8k; the direction holds in all four positions.

Absolute CPU levels vary across this and earlier cohorts, so historical medians should not be subtracted from these results. The four variants are compared in the same blocks. A two-second observer found no pytest/Vitest processes in 67 samples during timing, but this limited filter does not establish host isolation. Measurements exclude fixture construction, startup/schema preparation, independent correctness reads and cleanup. There is no profiler/counter instrumentation in these CPU cohorts. No p95, socket latency, native speedup, memory or capacity claim follows from them.

## Correctness and ownership

- **741 live-grid tests pass**, with 14 network tests deselected and native q explicitly enabled. This includes both candidates' regression groups and the authenticated real q snapshot, late-candle, quiet-resume and close/reopen lifecycle probe.
- **198 kdb source tests pass**, with 21 skipped. All five relevant product/test files pass scoped Ruff; whitespace checks pass.
- A separate untimed integration guard uses eight production in-process connections with 8,000 rows each. They coalesce to one source read and produce exact matching frames, verified by the unchanged legacy schema interpreter. Chunk byte ceilings hold. A malformed final row after 7,999 valid rows rejects before queue/budget changes.
- Concurrent admissions preserve independent nested row IDs and metadata after mutation, including the original source's byte/tuple representation. Connection cleanup, explicit harness queue draining, source close and zero pending bytes pass. This is a synthetic in-process ownership guard, not eight authenticated socket clients or a capacity benchmark.
- A fresh independent reviewer found no actionable source, harness or evidence issue. It verified manifests against Git/current files, serial nonoverlapping observations, counts, balanced orders, all contrasts and the retained A/A outlier.

The unchanged release-locked Python 3.12.13 runtime and local q are used. Test tooling is supplied separately; the entire test environment is not claimed to be lock-identical. Source/lock/package identities and log hashes are retained. Native credentials/data are uniquely owned temporary fixtures and raw native logs remain local. No dependencies, wire schema, incoming validation, polling, quote backend or deployment changes were added for qualification.

## Reproduction and review artifacts

The adjacent directory contains `evidence.json`, an independent `audit.py`, the exact wire patch, the original production snapshot worker, the balanced collector, the A/A collector and the untimed integration guard. Absolute checkout locations in the receipt are replaced with role labels; content hashes are unchanged. Run:

```sh
python docs/v10/combined-snapshot-qualification-2026-12-03/audit.py
```

Extract `live-grid/app` with `git archive` for the baseline and PR75 commits into separate reference directories. For the wire reference, copy the baseline app and apply the included patch's product-file hunk. Use the actual combined checkout for the fourth variant. With the release-compatible Python interpreter, run `factorial.py --base BASE/live-grid --validator VALIDATOR/live-grid --wire WIRE/live-grid --combined COMBINED/live-grid --python PYTHON --output NEW_DIRECTORY --blocks 12`. The output directory must not exist. Run the adjacent `collect.py` separately with baseline reference, combined checkout, `--pairs 4 --control` and a fresh output directory. The snapshot worker derives the unchanged kdb source path from the combined checkout.

Functional commands from the combined repository root:

```sh
PYTHONPATH=live-grid:v10/kdb/source OPENBQ_TEST_Q=/path/to/q python -m pytest -q live-grid/tests
PYTHONPATH=v10/kdb/source python -m pytest -q v10/kdb/source/tests
```

PR75's existing CI is green, but these combined results are local qualification of the exact recorded sources. Neither candidate is merged by this qualification, and no service is deployed.
