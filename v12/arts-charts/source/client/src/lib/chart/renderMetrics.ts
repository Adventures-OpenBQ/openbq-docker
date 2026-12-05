// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/** Local aggregate diagnostics only: no series IDs, payloads, samples or network writes. */
export type SeriesUpdateResult = {
  mode: "replace" | "tail" | "skip";
  pointsSubmitted: number;
  pointsCompared: number;
  /** Retained-prefix points looked at, by reference or by comparison. */
  pointsVisited: number;
};
function empty(enabled: boolean) {
  return { enabled, operations: 0, replacements: 0, tailUpdates: 0, skips: 0,
    pointsSubmitted: 0, pointsCompared: 0, pointsVisited: 0, totalMs: 0, maxMs: 0 };
}
let metrics = empty(false);
/** Enabling or disabling starts a new measurement interval. Off by default. */
export function configureRenderMetrics(enabled: boolean): void { metrics = empty(enabled); }
export function readRenderMetrics(): ReturnType<typeof empty> { return { ...metrics }; }

export function measureSeriesUpdate(run: () => SeriesUpdateResult): SeriesUpdateResult {
  if (!metrics.enabled) return run();
  const start = performance.now();
  const result = run();
  const elapsed = performance.now() - start;
  metrics.operations++;
  metrics[result.mode === "replace" ? "replacements" : result.mode === "tail" ? "tailUpdates" : "skips"]++;
  metrics.pointsSubmitted += result.pointsSubmitted;
  metrics.pointsCompared += result.pointsCompared;
  metrics.pointsVisited += result.pointsVisited;
  metrics.totalMs += elapsed;
  metrics.maxMs = Math.max(metrics.maxMs, elapsed);
  return result;
}
