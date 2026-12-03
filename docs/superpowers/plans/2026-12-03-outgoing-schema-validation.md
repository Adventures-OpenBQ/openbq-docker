# Outgoing schema-validation CPU plan

Goal: reduce per-frame validation CPU in current v10 without weakening the frozen wire schema or changing payloads, budgets, ownership or failure handling.

Base: release/v10 96562d6, including cursor-batch PR74. Fork check confirms the serialization fork has no validator work; it separately owns repeated wire conversion. Category-allocation benchmarks own the current timing lane. No tests/builds/timings here until their explicit cleanup release.

Approach: precompile the fixed schema metadata and references into reusable checks for outgoing enqueue only. Keep the generic interpreter unchanged for incoming/custom-schema validation and unusual Python objects. Cache schema structure only; every value is checked again on every call. Check all oneOf/anyOf/conditional/not branches with the same acceptance semantics. Retain full per-item cursor/epoch/finite-number/type/key/length/count checks; do not trust prior admission as sufficient outgoing validation.

1. Run the prepared enqueue metadata-work budget test on the baseline and confirm its failure. Existing outgoing frames must still be queued and released correctly.
2. Implement the precompiled frozen-schema checker and route only Connection.enqueue through it. Run differential tests over every frozen transcript plus path mutations, invalid numeric/sequence values, extra/missing keys, changed same-object contents, mixed tick/candle snapshots and unusual-object fallback. Preserve the old interpreter as the independent reference.
3. Run full live-grid and kdb suites with the locked runtime; include the combined native lifecycle regression and authenticated TCP checks. Obtain independent read-only review before retaining the candidate.
4. After category cleanup, collect separate-process alternating baseline/candidate2k/8k complete snapshot CPU pairs (12 per size), four same-code A/A control pairs per size, small/empty/control/live-frame guards and independent validation-only attribution. Timers exclude fixture creation, parity reads and operation counters. Preserve exact frame hashes, chunk/byte/count/order/queue cleanup and source/harness identities. Keep any failures/adverse results separate, never silently discard.
5. Retain only if complete-snapshot CPU improves with correctness parity and no material small-frame/fallback regression. Record shared-host limits, native/late-update behavior and all raw evidence. Publish a reviewable PR after fresh gates; no merge or deployment without authorization.

The native owner lifecycle fix remains separate and is already merged. Borrowed/prevalidated row shortcuts, new binary protocols, serializer swaps and result caches are outside this experiment.

Completed: expected RED, prepared checker GREEN, full/native suites, paired and A/A cohorts, direct/fallback controls and independent reviews. The category lane was explicitly released before collection. Results and limitations are retained in docs/v10/outgoing-validation-2026-12-03.md. The wire-conversion fork received the next slot and has completed independently; combined qualification remains a follow-up.
