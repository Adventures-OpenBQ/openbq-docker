// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/** Local aggregate diagnostics only: no series IDs, payloads, samples or network writes. */
// Kept for hosts that import them from the package entry: since the KLineChart port no drawing path reports here, so
// every counter reads 0.
function empty(enabled: boolean) {
  return { enabled, operations: 0, replacements: 0, tailUpdates: 0, skips: 0,
    pointsSubmitted: 0, pointsCompared: 0, totalMs: 0, maxMs: 0 };
}
let metrics = empty(false);
/** Enabling or disabling starts a new measurement interval. Off by default. */
export function configureRenderMetrics(enabled: boolean): void { metrics = empty(enabled); }
export function readRenderMetrics(): ReturnType<typeof empty> { return { ...metrics }; }

