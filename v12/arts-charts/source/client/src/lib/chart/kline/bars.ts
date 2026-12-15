// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// Rules for live bars (spec "Live updates"): KLineChart keeps and mutates the array it is given and
// never copies bar objects. So each chart gets its own array of the SHARED bar objects (ownArray);
// a bar object is never edited after it is handed over; every tick is a new object ({ ...bar }).
export function ownArray<B>(bars: readonly B[]): B[] {
  return bars.slice();
}

export interface HeldOptions<T> {
  // Use this array as the held one (the caller keeps a reference to it).
  held?: T[];
}

export interface HeldResult<T, B> {
  calc: (list: readonly B[]) => T[];
  reset: () => void;
  since: (timestamp: number) => void;
  /**
   * The lowest and highest of the `high` and `low` of rows [lo, hi) -- what a price axis scans every visible row
   * for -- or undefined when `result` is not the held array. [Infinity, -Infinity] when no row has a number. The
   * rows before the newest two are read once and kept until one of them is written again.
   */
  span: (result: unknown, lo: number, hi: number) => [number, number] | undefined;
}

// The held-array pattern for an indicator `calc`: one persistent array, updated in place, never rebuilt
// (16 charts x 11 series x 20,000 bars at 50 ticks/s: rebuilding 105 ms frames / 95 MB, holding 10 ms / 34 MB).
// Each call maps only the bars past the held length plus the last held bar, because a tick replaces the
// newest bar with a new object. A shorter list or a changed first timestamp refills the same array.
// `map` gets the value held at that index (reusable) so it can fill in place.
// `since(t)` says the source changed in place at timestamp t and after, without refilling: the next calc maps from there.
export function heldResult<T, B extends { timestamp: number } = { timestamp: number }>(
  map: (bar: B, index: number, held: T | undefined) => T,
  opts: HeldOptions<T> = {},
): HeldResult<T, B> {
  const held = opts.held ?? [];
  let first: number | undefined;
  // The lowest `low` and highest `high` of rows [lo, to), kept from the last `span`: dropped by any write below `to`.
  let kept: { lo: number; to: number; min: number; max: number } | null = null;
  // The earliest timestamp whose value changed in place since the last calc: bars from it on are mapped again.
  let dirty = Infinity;
  return {
    calc: (list) => {
      const n = list.length;
      if (n < held.length || (n > 0 && list[0]!.timestamp !== first)) held.length = 0;
      first = list[0]?.timestamp;
      let from = Math.max(Math.min(held.length, n) - 1, 0);
      while (from > 0 && list[from - 1]!.timestamp >= dirty) from--;
      dirty = Infinity;
      if (kept !== null && from < kept.to) kept = null;
      for (let i = from; i < n; i++) held[i] = map(list[i]!, i, held[i]);
      held.length = n;
      return held;
    },
    reset: () => {
      held.length = 0;
      first = undefined;
      dirty = Infinity;
      kept = null;
    },
    since: (timestamp) => { dirty = Math.min(dirty, timestamp); },
    span: (result, lo, hi) => {
      if (result !== held) return undefined;
      lo = Math.max(lo, 0); hi = Math.min(hi, held.length);
      let min = Infinity, max = -Infinity, at = lo;
      if (kept !== null && kept.lo === lo && kept.to <= hi) ({ min, max, to: at } = kept);
      const scan = (from: number, to: number): void => {
        for (let i = from; i < to; i++) {
          const row = held[i] as { high?: unknown; low?: unknown } | null | undefined;
          if (row === null || row === undefined) continue;
          const { high, low } = row;
          if (typeof high === "number" && Number.isFinite(high)) { if (high < min) min = high; if (high > max) max = high; }
          if (typeof low === "number" && Number.isFinite(low)) { if (low < min) min = low; if (low > max) max = low; }
        }
      };
      // All but the newest two rows on screen are kept: a trade rewrites the last row, a new bar adds one.
      const to = Math.max(at, hi - 2);
      scan(at, to);
      kept = { lo, to, min, max };
      scan(to, hi);
      return [min, max];
    },
  };
}
