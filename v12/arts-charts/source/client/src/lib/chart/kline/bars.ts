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

// The held-array pattern for an indicator `calc`: one persistent array, updated in place, never rebuilt
// (16 charts x 11 series x 20,000 bars at 50 ticks/s: rebuilding 105 ms frames / 95 MB, holding 10 ms / 34 MB).
// Each call maps only the bars past the held length plus the last held bar, because a tick replaces the
// newest bar with a new object. A shorter list or a changed first timestamp refills the same array.
// `map` gets the value held at that index (reusable) so it can fill in place.
export function heldResult<T, B extends { timestamp: number } = { timestamp: number }>(
  map: (bar: B, index: number, held: T | undefined) => T,
  opts: HeldOptions<T> = {},
): { calc: (list: readonly B[]) => T[]; reset: () => void } {
  const held = opts.held ?? [];
  let first: number | undefined;
  return {
    calc: (list) => {
      const n = list.length;
      if (n < held.length || (n > 0 && list[0]!.timestamp !== first)) held.length = 0;
      first = list[0]?.timestamp;
      for (let i = Math.max(held.length - 1, 0); i < n; i++) held[i] = map(list[i]!, i, held[i]);
      held.length = n;
      return held;
    },
    reset: () => {
      held.length = 0;
      first = undefined;
    },
  };
}
