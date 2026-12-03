# Combined snapshot qualification plan

**Goal:** qualify PR75 together with the separately measured wire-conversion patch, without adding their isolated percentages.

**Spec:** user request: “run the combined qualification of PR #75 and the wire-conversion improvement.”

**Architecture:** freeze four app variants: base release96562d6, PR75 alone12e5be7, wire patch alone, and both. Reuse this isolated checkout on codex/v10-combined-snapshot-qualification; leave PR75 and the peer checkout unchanged. Exact peer patch SHA256: a9e0b2612ce66b6752b5c65eb5d461ce106143556f84dd6e4d1985e8c29fb566. No production changes beyond the two qualified candidates.

**Tech stack:** release-locked Python3.12 runtime, pytest, authenticated disposable native q, production ChartService/Connection and frozen schema.

## Gates

- [x] Confirm both forks have released the host; announce actual collection start.
- [x] Apply byte-identical peer patch; verify only intended product/tests files differ from PR75.
- [x] Full live-grid with native q, including lifecycle and both regression groups; kdb suite and scoped Ruff/format checks.
- [x] Untimed eight-subscriber 8k guard: coalesced source read, exact row/order/wire, chunk limits, zero pending bytes, private nested containers and invalid late-item rejection.
- [x] Counter-free production CPU:12matched blocks per size, four variants per block, balanced four-order Williams design repeated three times. Discard warmup block per size; full untimed warmup in every fresh process. Alternate sizes between blocks. Compare combined with base and each component within block; retain all failures/observations.
- [x] Four separate same-base A/A pairs per size; host observer and frozen source/harness identities. No profiler/counters/oracle reads in clocks and no native latency/capacity claim.
- [x] Independent fresh combined-source/evidence review; durable report, raw observations, reproduction helpers and source manifest. Explicit timing cleanup release.

Do not merge or change PR75's branch. Keep qualification on its separate branch. Retain and diagnose any failure before replacement collection.

Outcome: all gates pass; report and limitations in docs/v10/combined-snapshot-qualification-2026-12-03.md. No new production behavior beyond the exact two candidates.
