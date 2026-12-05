# Builtin wire conversion plan

Goal: reduce the largest measured merged native8k client-CPU region while preserving lossless native conversion, fallback behavior and private subscriber data.

Profile: frozen release/v10 b8c131f. Native coarse samples put two snapshot wire passes at~26% of client process CPU; RPC is a separate~21% and delegated to the wire fork. Store-adapter profiles/cProfile corroborate wire as the largest region. Direct-provider costs differ; retain all fixtures and instrumentation separately from counter-free measurements.

Approaches: removing additional normalization passes assumes provider ownership/type contracts; changing schema/cursor checks tackles a smaller native region. Selected approach adds exact-builtin scalar/container dispatch before native attribute discovery, retaining the complete old fallback for subclasses/unknown objects and rebuilding every dict/list/tuple container. No bypass markers or validated-result cache.

1. RED: plain-data discovery work budget, after exact contents/private-container assertions. Existing native hooks, numpy nanosecond scalars, unsupported dates and invalid UTF8 must already match existing behavior.
2. GREEN: only protocol.wire gets exact type dispatch; no ownership, schema, incoming/outgoing validation, RPC or cursor changes.
3. Full live-grid incl authenticated native lifecycle and kdb suites, scoped Ruff and independent review.
4. Serial alternating2k/8k base/candidate CPU, native paired control, exact outputs/chunks/budgets and fingerprints, same-code A/A; no profiler in primary measurements. Keep failures/adverse cohorts.
5. Retain only with whole-production CPU gain and preserved native/date/nested fallback. Publish a small reviewable PR; merged baseline and all raw evidence identified. Coordinate category/RPC forks and explicitly release host.

Outcome: byte-heavy guard rejected the initial9linevariant; exactbytes correction passed a newRED/GREEN andfinal755app/198kdb checks.192main/controlobs retained; no posthocexclusions. Finalsource11lines,14focusedcases, independentreviews clean. Results/limitations in docs/v10/wire-builtins-2026-12-03.md. Publicationhooks wait for RPC/category cleanup.
