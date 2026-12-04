# Reduce builtin wire-conversion work — 2026-12-03

The merged backend's next largest measured native 8k region was recursive wire conversion. Exact Python scalars and containers repeatedly went through native attribute discovery even after the native result had become ordinary Python data. An eleven-line exact-type fast path reduces that work while preserving the original fallback and allocating fresh containers.

Base is merged `release/v10` **b8c131f808c77e62df348dddcba80cd6fa88a336**, including PR75 and PR76. The original combined-qualification branch/report are preserved. This branch starts at that actual merge and carries its prior qualification receipts as documentation; the only new production change is `live-grid/app/chart_stream_protocol.py:wire`.

## Profile and choice

A frozen Git archive of the merged app was profiled through direct synthetic sources, the production StoreChartSource adapter with an in-memory store, and authenticated disposable native q containing 8,000 nanosecond-distinct ticks.

Two native coarse diagnostics put the two wire passes at 40.74/157.78 ms and 61.24/237.06 ms: about **26% of Python client process CPU** in each. In the expanded diagnostic, other exclusive regions were native snapshot RPC 49.41 ms, outgoing validation 34.18 ms, admission identity/view checks 32.83 ms, result decoding 23.89 ms and chunk construction 15.02 ms. The encompassing source-read/admit spans contain these regions and must not be added to them. Independent Store-adapter coarse samples rank wire first too; separate cProfile runs corroborate call concentration. Profiler absolute times are perturbed and are not the performance result.

Removing another normalization pass would require a stronger provider ownership contract. Changing cursor/schema checks would target smaller regions in the real native path. The retained approach dispatches exact builtins before discovery: immutable scalars return unchanged, exact bytes decode strict UTF-8, and exact dict/list/tuple values recursively rebuild private containers. Subclasses and unknown/native objects continue through the complete original `.py()`, bytes/container and `.item()` fallback. Every child still gets converted. There are no trusted-row markers, result caches, new dependencies, coercions or ownership changes.

The separate backend fork owns the next-largest native RPC read/conversion investigation. Its candidate is not included here, and its independently measured percentage must not be added to this one.

## Counter-free production CPU

Process CPU milliseconds through complete production Connection.produce/enqueue. Setup, fixtures, warmup, independent validation, hashing and cleanup are outside the timer.

| Source path | Rows | Merged baseline median | Candidate median | Median paired change | Lower CPU pairs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Direct synthetic | 2,000 | 25.85 | 23.16 | −9.71% | 12/12 |
| Direct synthetic | 8,000 | 79.33 | 71.65 | −11.42% | 12/12 |
| Store adapter, in-memory store | 2,000 | 24.42 | 20.28 | −17.64% | 12/12 |
| Store adapter, in-memory store | 8,000 | 106.24 | 86.60 | −18.54% | 12/12 |
| Authenticated native q | 2,000 | 36.90 | 32.64 | −12.11% | 6/6 |
| Authenticated native q | 8,000 | 163.62 | 142.76 | −12.00% | 6/6 |

Each observation uses a fresh client process with an untimed full production warmup. Direct/store cohorts alternate sizes between pairs and AB/BA order within pairs. Native cohorts share one uniquely owned authenticated q and fixed dataset per size; fresh client processes alternate AB/BA against that same epoch/data. A discarded warmup pair precedes every cohort. There are 192 main/control observations: 120 measured A/B, 48 measured A/A and 24 predeclared warmups. A separate four-observation native smoke remains retained. All loaded application source identities match the selected variant; sources and harnesses are stable before/after collection.

Native numbers are **client process CPU**, including client conversion work on its threads, excluding the q server process. They are not socket latency, total-system CPU or live-client capacity. Provider cohorts run at different times; absolute levels should not be subtracted across providers or earlier sessions.

### Output and clock oracle

Direct/store encoded output hashes match exactly, with row order/count, chunk ceilings and zero pending-byte accounting checked. Native q generates `coverage.available_to` from `.z.p` per RPC, so this timestamp legitimately varies even on the same server. Native comparisons replace **only that field** when computing the comparison hash. The raw encoded hash and actual timestamp remain retained. Each native worker also captures the actual decoded snapshot returned by the store, asserts its coverage is forwarded exactly, and checks the timestamp at nanosecond resolution between wall-clock bounds around produce. The audit independently parses the timestamp with integer nanoseconds. Every other field, including epoch, precise row timestamps, IDs, prices and chunk contents, must match. This is not a blanket metadata exclusion.

### Controls and adverse evidence

Four same-code A/A pairs per source/size are retained. Median paired changes are direct +1.81%/+0.03%, Store −0.10%/+1.21%, and native −4.16%/+1.85% at 2k/8k. Individual controls are noisy: direct 8k ranges −17.19% to +11.13%; native 2k ranges −15.68% to +3.51%. The native primary gain holds in both orders (2k AB/BA −12.22%/−11.20%; 8k −10.88%/−17.39%), but its six pairs per size remain a limited cohort. No p95 or universal speed claim is made.

A two-second host observer recorded two process entries matching its pytest command filter in one of 61 samples during collection. Commands were not retained, so actual test activity and attribution cannot be determined from that sample. All observations remain included. Coordinated forks were held, but the host was not isolated; results are paired process CPU on this shared host.

The first nine-line prototype improved plain values but regressed a separate byte-heavy control about 10%. It was not retained. A new failing bytes-discovery budget led to the exact-bytes branch. The corrected four-pair controls improve median paired CPU by 13.39% for native bytes and 12.30% for the same tree behind a native root hook. Both complete ten-observation cohorts and the rejected prototype patch are retained separately. They are not pooled into the production results. No main-cohort observation was excluded after collection.

## Correctness and review

- Initial RED passes content/private-container assertions, then reports 2,315 unnecessary native-discovery probes on a 64-item plain fixture. The nine-line prototype passes that budget; adding bytes gives a second expected RED with one remaining probe. The final path passes with zero probes.
- **14 focused cases pass:** independent nested copies, alias mutation, large integer IDs, nanosecond datetime scalars, non-finite numpy values, native-hook precedence, builtin subclasses including bytes, unsupported dates/objects and invalid UTF-8. Unsupported values retain their existing errors.
- **755 live-grid tests pass**, with 14 network tests deselected, authenticated native q enabled and the complete lifecycle regression included. The earlier nine-line run had 754 passes; it does not substitute for this final run.
- **198 kdb source tests pass**, with 21 skipped. Scoped Ruff/format and whitespace checks pass.
- Fresh independent source/bytes-correction and evidence reviews find no actionable issue. Counts, exact source manifests, timing boundaries, matched outputs, clock handling, controls and the adverse prototype were checked.

The first native diagnostic failed before q launch because its bootstrap child lacked the kdb PYTHONPATH. It was corrected before accepted native observations; its private log hash remains recorded as harness setup evidence. Raw native logs and synthetic authentication files are not published. All owned q/client/observer/test processes exited, and backend publication work waited for the other forks' timing releases.

## Evidence and reproduction

The adjacent directory contains `evidence.json`, `audit.py`, exact profiling stages, the counter-free worker/collectors and both fallback controls. Absolute checkout paths become role labels; byte hashes are unchanged. Run `python docs/v10/wire-builtins-2026-12-03/audit.py` to recompute tables, parse native clock proofs and verify counts, loaded source identities and executable hashes.

Extract `live-grid/app` from Git revision b8c131f into a fresh reference directory. With a release-compatible Python environment, use `compare.py --reference REFERENCE/live-grid --candidate CANDIDATE/live-grid --kdb-root CANDIDATE/v10/kdb/source --output NEW_DIRECTORY --pairs 12`; repeat separately with `--pairs 4 --control`. Run `compare-native.py` with the same paths, `--native-probe CANDIDATE/live-grid/tests/support/native_chart_probe.py --rows 2000 --pairs 6`, then 8000, setting `OPENBQ_TEST_Q` to the authorized local q executable. Each native control uses `--pairs 4 --control` and a fresh output directory. Its fixture creates temporary credentials, seeds owned data and closes q after all clients. Never substitute a personal q service. The release runtime/lock hashes and package versions are recorded; test-only tooling is supplied separately.

The change is ready for a reviewable PR. It is not merged or deployed by this qualification.
