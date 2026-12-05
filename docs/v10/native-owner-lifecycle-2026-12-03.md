# Native session lifecycle repair — 2026-12-03

The combined native chart probe crashed when it closed its first `KdbSession` and created the automatically wired chart/diagnostics session in the same Python process. The first authenticated snapshot, late-candle replacement and quiet resume completed, then the second session entered PyKX on another native thread and the process exited with SIGSEGV.

`session.py` documented process-lifetime native affinity but created and shut down a separate single-worker executor per session. A per-session mutex or executor does not preserve that process-wide ownership. Thread IDs can also be recycled after shutdown, so comparing integer IDs alone can hide the change.

## Change

One module-owned, lazily started executor now serves all sessions for the process lifetime. Thread-local dispatch permits nested calls across sessions on that owner without queuing work behind itself. Each session still owns its own credentials, connection, retry state and optional q child. Closing a session closes only its handle/child on the shared owner and makes future work on that session fail; it does not retire the native owner or disable peers. Queued work rechecks the closed gate before calling user work. If interpreter shutdown rejects submission, fallback cleanup reaps the owned q child without attempting a native connection close on the caller thread.

The owner is intentionally one bounded process-lifetime thread, joined by Python at interpreter exit. Separate sessions serialize their PyKX calls. This does not add support for inheriting an already initialized native runtime across `fork()` or bypass the existing rule that native objects must be constructed/converted on the owner.

## Evidence

- Original combined native test reproduced the SIGSEGV before the change and passes afterward, without removing phases, replacing sessions or relaxing assertions.
- Three new owner-affinity/reentrancy tests fail on the baseline and pass on the fix. They compare actual `Thread` objects for simultaneous and close/reopen sessions, and bound cross-session nested calls in a subprocess. A peer-close/closed-session regression also passes.
- The session suite passes 35 tests. On current `release/v10`, 215 kdb tests pass (21 skipped) and 707 live-grid tests pass (14 network tests deselected), including the combined native test. The adjacent receipt separates the initial and current-release checks.
- Three additional complete combined cycles run in one Python process, with a fresh disposable q server each cycle. All six native phases pass. Instrumentation records one actual owner thread for work and shutdown callbacks; the caller is not that thread.
- Independent read-only review found no blocking production defect. Scoped Ruff and whitespace checks pass. Optional queued-close/submission-rejection coverage was suggested; existing regression and native evidence qualify this repair without changing those contracts further.

Validation uses the unchanged release-locked Python 3.12.13 runtime, including PyKX 4.1.0, and local q 5.0 with uniquely owned temporary authentication/data files. Raw private crash/banner logs remain local; the receipt records their hashes rather than publishing their contents. This repair is separate from snapshot byte accounting. No production data, personal q process, provider credentials or deployed service is used.
