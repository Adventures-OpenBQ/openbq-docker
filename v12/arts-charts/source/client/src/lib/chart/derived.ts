// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { fromDate } from "@internationalized/date";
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
 * The bar of a day or longer that contains `anchorTime` (ON-15), else -1. The anchor is read as its date in the
 * exchange's `zone` (UTC without one) and each bar as its own date, so a bar stamped at 00:00 UTC and one stamped at
 * the exchange's midnight (05:00 UTC for New York) read alike (ON-15 m2). A bar runs to the next bar or its own
 * length (a calendar month for a month bar), whichever is first: a weekend is in no bar.
 */
function containingBar(bars: readonly { time: number }[], anchorTime: number, barSeconds: number, zone: string | undefined): number {
  const local = fromDate(new Date(anchorTime * 1000), zone ?? "UTC");
  const date = Date.UTC(local.year, local.month - 1, local.day) / 1000;
  // shortcut: a bar's date is the UTC midnight nearest its stamp -- right for stamps within 12 h of it (every zone's
  // local midnight); a source stamping a daily bar mid-day would need its date sent instead.
  const dayOf = (i: number) => Math.round(bars[i].time / 86_400) * 86_400;
  let i = -1;
  while (i + 1 < bars.length && dayOf(i + 1) <= date) i += 1;
  if (i === -1) return -1;
  const start = new Date(dayOf(i) * 1000);
  const own = barSeconds >= 28 * 86_400 ? Date.UTC(start.getUTCFullYear(), start.getUTCMonth() + 1, 1) / 1000 : dayOf(i) + barSeconds;
  return date < Math.min(own, i + 1 < bars.length ? dayOf(i + 1) : Infinity) ? i : -1;
}

/**
 * Percent change of the close, rebased at the first bar whose time is at or
 * after `anchorTime` -- on bars of a day or longer (`barSeconds`), at the bar
 * that contains it when one does. Bars before the base are omitted, not drawn
 * against it. A null anchor, an anchor past the last bar, or a zero rebase
 * close all yield `[]` -- the last so this never divides by zero.
 */
export function performanceData(
  bars: Candle[], anchorTime: number | null, barSeconds = 0, zone?: string,
): { time: number; value: number }[] {
  if (anchorTime === null) return [];
  const inside = barSeconds >= 86_400 ? containingBar(bars, anchorTime, barSeconds, zone) : -1;
  const startIndex = inside !== -1 ? inside : bars.findIndex((b) => b.time >= anchorTime);
  if (startIndex === -1) return [];
  const base = bars[startIndex]!.close;
  if (base === 0) return [];
  return bars.slice(startIndex).map((b) => ({ time: b.time, value: (b.close / base - 1) * 100 }));
}

/**
 * A range's ends moved to the bars of a day or longer that contain them (ON-15b): the chart maps a time between bars
 * to the NEXT bar, so an end inside Wednesday showed Thursday and a start inside it skipped it. An end in no bar, and
 * any intraday range, is returned as it was.
 */
export function snapToBars(
  range: { from: number; to: number }, bars: readonly { time: number }[], barSeconds: number, zone?: string,
): { from: number; to: number } {
  if (barSeconds < 86_400) return range;
  const snap = (t: number) => { const i = containingBar(bars, t, barSeconds, zone); return i === -1 ? t : bars[i].time; };
  return { from: snap(range.from), to: snap(range.to) };
}
