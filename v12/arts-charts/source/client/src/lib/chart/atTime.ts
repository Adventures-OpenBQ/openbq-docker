// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// Where a time is in a list of bars or points. Every list a card holds is in time order, so the place is found by
// halving; a list that is not (checked once per list, and remembered) is walked, as all of them used to be: with the
// pointer over a chart this is asked for the bars and for every study line on every move, 2,000 steps each.

const ordered = new WeakMap<object, boolean>();

function inOrder(list: ReadonlyArray<{ time: number }>): boolean {
  let known = ordered.get(list);
  if (known === undefined) {
    known = true;
    for (let i = 1; i < list.length; i++) if (!(list[i]!.time > list[i - 1]!.time)) { known = false; break; }
    ordered.set(list, known);
  }
  return known;
}

/** The index of the item at exactly `time`, or -1. */
export function indexAtTime(list: ReadonlyArray<{ time: number }>, time: number): number {
  if (!inOrder(list)) return list.findIndex((item) => item.time === time);
  let lo = 0, hi = list.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const t = list[mid]!.time;
    if (t === time) return mid;
    if (t < time) lo = mid + 1;
    else hi = mid - 1;
  }
  return -1;
}

/** The item at exactly `time`, or undefined. */
export function atTime<T extends { time: number }>(list: ReadonlyArray<T>, time: number): T | undefined {
  const i = indexAtTime(list, time);
  return i < 0 ? undefined : list[i];
}
