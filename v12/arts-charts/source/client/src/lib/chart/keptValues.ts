// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/**
 * A series' values held across passes. A live tick hands over the same points with the newest replaced and perhaps a
 * few appended; building every map again for it cost more than drawing the chart (twelve cards of 2,000 bars). So
 * the held values are written in place from the first point that differs, and the caller is told from which time:
 *
 * - `since: undefined` -- new values (the first call, fewer points, or an earlier point changed): hand them over whole.
 * - `since: <time>` -- the same `values` object, changed at that time and after. `Infinity`: nothing changed.
 *
 * Points are compared by identity, which holds because an unchanged bar yields the very same point on every pass
 * (`keptPoints` in derived.ts). Points that are made new each pass are rebuilt each pass, as before.
 */
export function keptValues<P extends { time: number }, V>(
  fresh: () => V, write: (values: V, point: P) => void, drop: (values: V, time: number) => void,
): (data: readonly P[]) => { values: V; since: number | undefined } {
  let last: readonly P[] = [];
  let values: V | null = null;
  return (data) => {
    const n = last.length;
    let same = values !== null && n > 0 && data.length >= n;
    for (let i = 0; same && i < n - 1; i++) same = data[i] === last[i];
    if (!same || values === null) {
      values = fresh();
      for (const point of data) write(values, point);
      last = data;
      return { values, since: undefined };
    }
    const was = last[n - 1]!, now = data[n - 1]!;
    let since = Infinity;
    if (was !== now || data.length > n) {
      since = Math.min(was.time, now.time);
      if (was.time !== now.time) drop(values, was.time);
      for (let i = n - 1; i < data.length; i++) write(values, data[i]!);
    }
    last = data;
    return { values, since };
  };
}
