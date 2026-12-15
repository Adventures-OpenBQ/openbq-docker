// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/** Every time the lists hold, once each, ascending. */
export function unionTimes(lists: Iterable<readonly { time: number }[]>): number[] {
  const times = new Set<number>();
  for (const list of lists) for (const point of list) times.add(point.time);
  return [...times].sort((a, b) => a - b);
}

/**
 * The card's shared grid: the bars' own times plus every other time (`others`: ascending, unique) that falls inside
 * the bars' span. With no bars there is nothing to clamp to and the others stand.
 *
 * Bars arrive in time order, so this is one merge of two sorted lists: it runs on every live tick, where building a
 * set of every time and sorting it cost about half a millisecond a card. Bars out of order take the set and the sort.
 */
export function spineOf(bars: readonly { time: number }[], others: readonly number[]): number[] {
  const n = bars.length;
  if (n === 0) return others.slice();
  const first = bars[0]!.time, last = bars[n - 1]!.time;
  let ascending = true;
  for (let i = 1; ascending && i < n; i++) ascending = bars[i]!.time > bars[i - 1]!.time;
  if (!ascending) {
    const times = new Set<number>();
    for (const bar of bars) times.add(bar.time);
    for (const time of others) if (time >= first && time <= last) times.add(time);
    return [...times].sort((a, b) => a - b);
  }
  const out: number[] = [];
  let j = 0;
  while (j < others.length && others[j]! < first) j++;
  for (let i = 0; i < n; i++) {
    const time = bars[i]!.time;
    while (j < others.length && others[j]! < time) out.push(others[j++]!);
    if (others[j] === time) j++;
    out.push(time);
  }
  return out;
}

/** `next`, or `held` itself when it holds the same numbers: a tick that moves no bar keeps the grid it had. */
export function sameOrNext(held: number[], next: number[]): number[] {
  if (held.length !== next.length) return next;
  for (let i = 0; i < next.length; i++) if (held[i] !== next[i]) return next;
  return held;
}
