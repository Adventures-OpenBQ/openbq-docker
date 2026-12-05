// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Candle } from "../../hooks/useTickCache";

/**
 * Series data derived client-side from the loaded bars (spec: panels and
 * series) -- volume, close line/area, OHLC bars and performance are not
 * their own studies; they read straight off `Candle[]`. Colours come in
 * from the theme adapter (no chart file names a colour: createChartTheme.
 * test.ts greps for exactly that).
 */

/**
 * One frozen point per source object, so an unchanged bar hands the series updater the very point it
 * holds and the updater need not compare it (seriesUpdates.ts). Sound because no producer mutates a bar
 * or study point in place: a changed one is always a new object (tick cache, stream reader, parsers).
 */
export function keptPoints<S extends object, P extends object>(derive: (source: S) => P): (source: S) => Readonly<P> {
  const cache = new WeakMap<S, Readonly<P>>();
  return (source) => {
    let point = cache.get(source);
    if (point === undefined) cache.set(source, point = Object.freeze(derive(source)));
    return point;
  };
}

/** Arrays built from an earlier one: their first `from` entries are `base`'s own (the merge and mapTail record this). */
export const sharedPrefix = new WeakMap<readonly unknown[], { base: readonly unknown[]; from: number }>();

/**
 * The entries of `next` past those it is recorded to share with `prev` -- or null when it is not linked to
 * `prev`, or may have dropped or moved one of `prev`'s times (shorter, or a retained slot's time changed).
 */
export function tailSince<T extends { time: number }>(prev: readonly T[], next: readonly T[]): readonly T[] | null {
  if (next === prev) return [];
  const link = sharedPrefix.get(next);
  if (link?.base !== prev || next.length < prev.length) return null;
  for (let i = link.from; i < prev.length; i++) if (next[i].time !== prev[i].time) return null;
  return next.slice(link.from);
}

export type Mapped<S, P> = { source: readonly S[]; out: readonly P[] };
/**
 * `source.filter(keep).map(point)` as a frozen array, reusing `prev`'s output for the leading sources it
 * shares with `prev.source` (found through `sharedPrefix` when recorded, then by reference) and recording
 * that for the output, so a delta derives -- and the series updater reads -- only the tail. `keep` must
 * answer as it did for `prev` (the caller's slot key carries what it reads); sources and outputs ascend
 * by unique `time`, one output per kept source.
 */
export function mapTail<S extends { time: number }, P extends { time: number }>(
  prev: Mapped<S, P> | undefined, source: readonly S[], point: (source: S) => P, keep?: (source: S) => boolean,
): Mapped<S, P> {
  const derive = (from: number, out: P[]) => {
    // Frozen points in a frozen array: what lets the series updater trust the recorded prefix.
    for (let i = from; i < source.length; i++) if (keep === undefined || keep(source[i])) out.push(Object.freeze(point(source[i])));
    return Object.freeze(out);
  };
  if (prev === undefined) return { source, out: derive(0, []) };
  if (prev.source === source) return prev;
  const link = sharedPrefix.get(source);
  const shared = Math.min(prev.source.length, source.length);
  let from = link?.base === prev.source ? Math.min(link.from, shared) : 0;
  while (from < shared && prev.source[from] === source[from]) from++;
  // The outputs of the shared sources: all of them, or those before the first unshared source's time.
  let kept = from;
  if (keep !== undefined) {
    if (from >= prev.source.length) kept = prev.out.length;
    else {
      const time = prev.source[from].time;
      let lo = 0, hi = prev.out.length;
      while (lo < hi) { const mid = (lo + hi) >> 1; if (prev.out[mid].time < time) lo = mid + 1; else hi = mid; }
      kept = lo;
    }
  }
  const out = derive(from, prev.out.slice(0, kept));
  sharedPrefix.set(out, { base: prev.out, from: kept });
  return { source, out };
}
/** One series' last mapping, held by its caller across passes (`key`: what else the points depend on). */
export type MappedSlot<P, S = Candle> = { mapped?: Mapped<S, P>; key?: string };
const viaSlot = <P extends { time: number }>(bars: Candle[], point: (b: Candle) => P, slot?: MappedSlot<P>, key = ""): readonly P[] => {
  if (slot === undefined) return bars.map(point);
  if (slot.key !== key) slot.mapped = undefined;
  slot.key = key;
  slot.mapped = mapTail(slot.mapped, bars, point);
  return slot.mapped.out;
};

type VolumePoint = { time: number; value: number; color: string };
const volumePoints = new WeakMap<Candle, Readonly<VolumePoint>>();
export function volumeData(bars: Candle[], up: string, down: string, slot?: MappedSlot<Readonly<VolumePoint>>): readonly Readonly<VolumePoint>[] {
  return viaSlot(bars, (b) => {
    const color = b.close >= b.open ? up : down;
    let point = volumePoints.get(b);
    // The colour comes from the theme, not the bar: a theme change re-derives.
    if (point?.color !== color) volumePoints.set(b, point = Object.freeze({ time: b.time, value: b.volume, color }));
    return point;
  }, slot, `${up}|${down}`);
}

type ClosePoint = Readonly<{ time: number; value: number }>;
const closePoint = keptPoints((b: Candle) => ({ time: b.time, value: b.close }));
export function closeData(bars: Candle[], slot?: MappedSlot<ClosePoint>): readonly ClosePoint[] {
  return viaSlot(bars, closePoint, slot);
}

type OhlcPoint = Readonly<{ time: number; open: number; high: number; low: number; close: number }>;
const ohlcPoint = keptPoints((b: Candle) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
export function ohlcData(bars: Candle[], slot?: MappedSlot<OhlcPoint>): readonly OhlcPoint[] {
  return viaSlot(bars, ohlcPoint, slot);
}

/**
 * Percent change of the close, rebased at the first bar whose time is at or
 * after `anchorTime`. Bars before the anchor are omitted, not drawn against
 * it. A null anchor, an anchor past the last bar, or a zero rebase close
 * all yield `[]` -- the last so this never divides by zero.
 */
export function performanceData(bars: Candle[], anchorTime: number | null): { time: number; value: number }[] {
  if (anchorTime === null) return [];
  const startIndex = bars.findIndex((b) => b.time >= anchorTime);
  if (startIndex === -1) return [];
  const base = bars[startIndex]!.close;
  if (base === 0) return [];
  return bars.slice(startIndex).map((b) => ({ time: b.time, value: (b.close / base - 1) * 100 }));
}
