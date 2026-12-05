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

type VolumePoint = { time: number; value: number; color: string };
const volumePoints = new WeakMap<Candle, Readonly<VolumePoint>>();
export function volumeData(bars: Candle[], up: string, down: string): Readonly<VolumePoint>[] {
  return bars.map((b) => {
    const color = b.close >= b.open ? up : down;
    let point = volumePoints.get(b);
    // The colour comes from the theme, not the bar: a theme change re-derives.
    if (point?.color !== color) volumePoints.set(b, point = Object.freeze({ time: b.time, value: b.volume, color }));
    return point;
  });
}

const closePoint = keptPoints((b: Candle) => ({ time: b.time, value: b.close }));
export function closeData(bars: Candle[]): Readonly<{ time: number; value: number }>[] {
  return bars.map(closePoint);
}

const ohlcPoint = keptPoints((b: Candle) => ({ time: b.time, open: b.open, high: b.high, low: b.low, close: b.close }));
export function ohlcData(bars: Candle[]): Readonly<{ time: number; open: number; high: number; low: number; close: number }>[] {
  return bars.map(ohlcPoint);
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
