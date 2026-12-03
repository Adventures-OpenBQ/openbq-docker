# Prepare outgoing schema checks once

On release/v10 `96562d6dcb202a4462c6ab66a5c29731ca20f596`, every outgoing enqueue recursively interpreted the pinned schema: resolving references, constructing type predicates, looking up constraints and matching patterns for each scalar. The cursor-batch improvement in PR74 is already included in this baseline. The serialization fork confirmed it had no validator changes; its separate wire-conversion experiment was queued afterward. Collection began only after the category-allocation fork's explicit cleanup release.

`chart_stream_validation.py` prepares the frozen schema metadata into reusable checks at module initialization. Only outgoing `Connection.enqueue` uses it. Each call still validates all field contents, items, conditional branches, numeric finiteness, exact bool/numeric distinctions and uint63 bounds before serialization or budget changes. No validation results or row identities are cached. Unusual Python containers/scalars fall back to the unchanged general interpreter for the affected subtree. Incoming requests and custom-schema checks continue using that interpreter.

This is the existing small schema dialect, not a general JSON Schema compiler. The private schema resource is frozen for the process lifetime. Both implementations must be reviewed together if its dialect changes. The generic interpreter remains an independent conformance reference. This change does not validate timestamps more strictly than the existing protocol, remove contextual pump checks or modify the wire schema.

## Snapshot results

Counter-free complete production `Connection.produce`/enqueue CPU, milliseconds. Fixture creation, wire/oracle reads and cleanup are outside the timer. Source is a deterministic in-memory provider, so these are Python snapshot preparation results rather than native IPC throughput, client capacity or end-to-end latency claims.

| Rows | Baseline median | Prepared median | Median paired change | Lower CPU pairs |
| --- | ---: | ---: | ---: | ---: |
| 2,000 | 39.03 | 28.54 | −27.55% | 12/12 |
| 8,000 | 136.74 | 91.80 | −32.82% | 12/12 |

Each variant runs in a fresh Python process with a full untimed warmup. A discarded warmup pair precedes 12 alternating AB/BA pairs per size. The complete baseline app was extracted from the immutable base commit, not reconstructed by monkeypatching the candidate. Actual encoded frame hashes match within every pair; row contents/order, chunk byte limits, queue byte-budget release and source cleanup are asserted. Same-baseline A/A controls have median paired changes −0.52% at 2k and +0.36% at 8k (four pairs each).

Separate direct-validation controls use four alternating pairs, with their own discarded warmup pair. An 8k chunk falls from 68.81 to 24.26 ms median (paired −64.57%). All 17 frozen example frames repeated 40 times fall from 21.43 to 9.76 ms. Empty chunks repeated 200 times fall from 3.77 to 1.71 ms. Root-dict-subclass fallback over 340 frame checks changes from 10.80 to 10.99 ms (paired +1.79%); the extra dispatcher has a small cost on that fallback. These controls are not pooled with snapshot CPU.

No samples were excluded. Process CPU is the primary measurement. A two-second observer found no pytest/Vitest process in 28 samples during collection; that sampling does not prove host isolation. The native lifecycle pass is functional coverage, not a measured native speedup. No p95 or capacity claim is made from these cohorts.

## Correctness and review

- The enqueue work-budget regression fails on the baseline after successful wire/cleanup assertions: 854 generic schema-node interpretations for a 64-item frame. It passes with the prepared checks.
- 22 focused cases cover all 17 frozen transcripts and path-by-path invalid type/value/key mutations, numeric/sequence constraints, same-object mutation, subclass fallback, an invalid last row after 7,999 valid rows, the array ceiling, and rejection before queue/budget consumption.
- Full live-grid: **739 passed, 14 network cases deselected**, including the real authenticated native snapshot, late candle, quiet resume and close/reopen lifecycle regression with `OPENBQ_TEST_Q` set.
- kdb source suite: **198 passed, 21 skipped**. An initial command targeted nonexistent `v10/kdb/tests` and collected zero tests; the corrected source-root run passed. That invocation is retained as a setup mistake, not counted as validation.
- Scoped Ruff, formatting and whitespace checks pass. An independent read-only reviewer found no actionable issues.

Python 3.12.13 used the existing release-locked runtime. Test-only pytest tools are supplied separately; the entire test environment is not claimed to be lock-identical. No dependency or lockfile changes are included. Raw native output remains local; only its enclosing successful suite result and log hash are published.

## Reproduction and evidence

The adjacent directory retains exact observation records including warmups, source/harness identities, validation log hashes and three executable benchmark helpers. Absolute checkout locations in the receipt are replaced with role labels; content hashes are unchanged. Run `python docs/v10/outgoing-validation-2026-12-03/audit.py` to recompute the tables and verify wire/cleanup counts and harness hashes.

Extract `git archive 96562d6dcb202a4462c6ab66a5c29731ca20f596 live-grid/app` into a separate reference directory. With a release-compatible Python environment, use `collect.py --python PYTHON --candidate CANDIDATE/live-grid --reference REFERENCE/live-grid --output NEW_DIRECTORY --pairs 12`, then a separate fresh directory with `--pairs 4 --control`. Output directories must not exist. `guard-worker.py --app-root APP/live-grid --output NEW_FILE` runs the separate direct-validation workloads; alternate reference/candidate in fresh processes for four pairs after a discarded warmup pair. No production fixture data or credentials are required.

Functional checks from the repository root:

```sh
PYTHONPATH=live-grid:v10/kdb/source OPENBQ_TEST_Q=/path/to/q python -m pytest -q live-grid/tests
cd v10/kdb/source
PYTHONPATH=. python -m pytest -q
```

The next wire-conversion experiment remains independently owned by the serialization fork. This patch leaves that code untouched. Both candidates were measured separately against the same base; their percentage improvements must not be added. A combined run is required before claiming integrated performance.
