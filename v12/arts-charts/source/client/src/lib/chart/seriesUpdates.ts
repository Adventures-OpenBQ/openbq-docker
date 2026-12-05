// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { sharedPrefix } from "./derived";
import { measureSeriesUpdate, type SeriesUpdateResult } from "./renderMetrics";

type Point = Record<string, unknown>;
const record = (value: unknown): value is Point => value !== null && typeof value === "object";
function same(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (!record(a) || !record(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(k => Object.hasOwn(b, k) && Object.is(a[k], b[k]));
}
function sameShape(a: Point, b: Point): boolean {
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every(k => Object.hasOwn(b, k));
}
const snapshot = (point: unknown): unknown => record(point) ? { ...point } : point;
const time = (point: unknown): number | undefined =>
  record(point) && typeof point.time === "number" && Number.isFinite(point.time) ? point.time : undefined;

/** One updater per chart-series handle. Earlier corrections always use the reference setData path.
 * Keep private point snapshots so even a caller mutating its previous array is detected.
 * Tail updates copy only changed/new points. The retained prefix is compared point by point, except
 * that a FROZEN point handed back by the same reference is skipped: it cannot have changed (derived.ts).
 * Likewise the very frozen array it was handed last time is skipped without reading a point, and an
 * array recorded as sharing a prefix with that frozen array (derived.ts sharedPrefix) is read from there.
 */
export function createSeriesUpdater(
  setData: (data: readonly unknown[]) => void, update: (point: unknown) => void,
): (data: readonly unknown[]) => SeriesUpdateResult {
  let previous: unknown[] | undefined;
  // The caller's own point objects, beside the snapshots, for the frozen-reference skip.
  let held: unknown[] = [];
  let heldArray: readonly unknown[] | undefined;
  return data => measureSeriesUpdate(() => {
    let compared = 0, visited = 0;
    if (data === heldArray && Object.isFrozen(data)) return { mode: "skip", pointsSubmitted: 0, pointsCompared: 0, pointsVisited: 0 };
    const link = sharedPrefix.get(data);
    const shared = link !== undefined && link.base === heldArray && Object.isFrozen(heldArray) ? link.from : 0;
    heldArray = data;
    const replace = (): SeriesUpdateResult => {
      setData(data);
      previous = data.map(snapshot);
      held = [...data];
      return { mode: "replace", pointsSubmitted: data.length, pointsCompared: compared, pointsVisited: visited };
    };
    try {
      if (previous === undefined || data.length < previous.length) return replace();
      // Before `shared`, the points are the held frozen array's own: not read at all.
      let first = Math.min(shared, previous.length);
      while (first < previous.length) {
        visited++;
        const point = data[first];
        if (!(point === held[first] && Object.isFrozen(point))) {
          compared++;
          if (!same(previous[first], point)) break;
        }
        first++;
      }
      if (first === previous.length && first === data.length) {
        return { mode: "skip", pointsSubmitted: 0, pointsCompared: compared, pointsVisited: visited };
      }
      // A changed point before the old last, or a changed time/shape at that last point,
      // can be a repaint, a window reset or a removed style. update() cannot safely express it.
      if (first < previous.length) {
        const old = previous[first], next = data[first];
        if (first !== previous.length - 1 || time(old) === undefined || time(old) !== time(next)
            || !record(old) || !record(next) || !sameShape(old, next)) return replace();
      }
      // Validate the entire submitted tail before changing the chart. Empty-to-data uses setData.
      if (previous.length === 0) return replace();
      let lastTime = time(previous.at(-1));
      if (lastTime === undefined) return replace();
      for (let i = first; i < data.length; i++) {
        const nextTime = time(data[i]);
        if (nextTime === undefined || (i < previous.length ? nextTime !== lastTime : nextTime <= lastTime)) return replace();
        lastTime = nextTime;
      }
      for (let i = first; i < data.length; i++) {
        // Lightweight Charts update() adds a private original-time property to its argument.
        // Neither that mutation nor a caller's later edits may enter our comparison state.
        const retained = snapshot(data[i]);
        update(snapshot(retained));
        previous[i] = retained;
        held[i] = data[i];
      }
      return { mode: "tail", pointsSubmitted: data.length - first, pointsCompared: compared, pointsVisited: visited };
    } catch (error) {
      // An interrupted series write must seed fully on retry, not replay older tail points.
      previous = undefined;
      heldArray = undefined;
      throw error;
    }
  });
}
