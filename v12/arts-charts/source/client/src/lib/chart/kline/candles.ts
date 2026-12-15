// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, type Chart, type IndicatorTemplate, type KLineData } from "klinecharts";
import { refreshAxisLabels } from "./axisLabel";
import { heldResult, ownArray } from "./bars";
import { spanSource } from "./figureSpan";
import { glLayer } from "./glPlot";
import { cleanDirty, drawHeld, dropHeld, noteDirty, type Dirty } from "./heldPicture";

// Grid items carry a timestamp only; KLineChart's built-in price series is collapsed and unused.
// Candles are drawn by ART_CANDLES in its own pane (a price-less item gives the built-in pane no scale).
export const CANDLE_PANE_ID = "candle_pane";
export const ART_PANE_ID = "arts_pane";
export const ART_CANDLES_NAME = "ART_CANDLES";

export interface Ohlc { open: number; high: number; low: number; close: number }
type Row = Partial<Ohlc>;
// Per-chart state. ohlcByTime is owned by the renderer; held is ours. klinecharts deep-clones
// extendData (a Map becomes {}), so the indicator carries only the chart id and state lives here.
export interface CandleHold {
  ohlcByTime: Map<number, Ohlc>; held: Row[]; dirty?: Dirty;
  /** The map was empty when it was last read whole: handed over empty again, nothing has changed. */
  empty?: boolean;
}
export const candleHolds = new Map<string, CandleHold>();

export type CandleStyle = "filled" | "hollow";
// Per chart; absent means filled. Kept apart from candleHolds so it can be set before data arrives.
const candleStyles = new Map<string, CandleStyle>();

const heldCalcs = new WeakMap<CandleHold, ReturnType<typeof heldResult<Row>>>();
const OHLC_KEYS = ["open", "high", "low", "close"] as const;
// reads hold.ohlcByTime per call: setCandleData swaps the map on the same hold
const rowFor = (hold: CandleHold) => (bar: { timestamp: number }, _i: number, row: Row = {}): Row => {
  const v = hold.ohlcByTime.get(bar.timestamp);
  // field by field: this runs for every bar on every tick, and Object.assign cost 20 ms a frame at 8 x 20,000 bars
  if (v) { row.open = v.open; row.high = v.high; row.low = v.low; row.close = v.close; }
  else if (row.open !== undefined || row.high !== undefined) for (const k of OHLC_KEYS) delete row[k];
  return row;
};

const UP = "#26a69a";
const DOWN = "#ef5350";
export interface CandleColors { up: string; down: string }
// Per chart; absent means the UP/DOWN defaults.
const candleColorsByChart = new Map<string, CandleColors>();

spanSource(ART_CANDLES_NAME, (ask, from, to) => {
  const hold = candleHolds.get(ask.extendData as string);
  return hold && heldCalcs.get(hold)?.span(ask.result, from, to);
});

export const ART_CANDLES: IndicatorTemplate<Row, unknown, string> = {
  name: ART_CANDLES_NAME,
  shortName: "",
  series: "normal",
  // high/low feed the pane's y-scale; a gap row has neither and is skipped.
  figures: [{ key: "high" }, { key: "low" }],
  calc: (list, indicator) => {
    const hold = candleHolds.get(indicator.extendData);
    if (!hold) return []; // released or never set: nothing to draw
    // Held rows: only new bars plus the last bar are re-mapped per call. ohlcByTime is renderer-owned, so an
    // old bar changing (history back-fill) is signalled by handing the map over again via setCandleData,
    // which resets the held result (same array, refilled in place).
    let h = heldCalcs.get(hold);
    if (!h) heldCalcs.set(hold, (h = heldResult(rowFor(hold), { held: hold.held })));
    return h.calc(list);
  },
  draw: ({ ctx, chart, indicator, xAxis, yAxis }) => {
    const colors = candleColorsByChart.get(indicator.extendData);
    const hollow = candleStyles.get(indicator.extendData) === "hollow", up = colors?.up ?? UP, down = colors?.down ?? DOWN;
    const hold = candleHolds.get(indicator.extendData);
    if (!hold || hold.ohlcByTime.size === 0) return true; // a chart whose candlestick is elsewhere: nothing to draw
    const { from, to } = chart.getVisibleRange();
    drawHeld({
      slot: hold, ctx, chart, count: indicator.result.length, lo: Math.max(from, 0), hi: Math.min(to, indicator.result.length),
      xAt: (i) => xAxis.convertToPixel(i), yAxis, look: `candles|${hollow}|${up}|${down}`, dirty: (hold.dirty ??= cleanDirty()),
      paint: (c, lo, hi) => paintCandles(c, chart, indicator.result, xAxis, yAxis, hollow, up, down, { from: lo, to: hi }),
    });
    return true;
  },
};

// The visible candles of a result array (open/high/low/close per bar; a gap row has none). Shared with series.ts.
export function paintCandles(
  ctx: CanvasRenderingContext2D, chart: Chart, result: ReadonlyArray<Row | undefined>,
  xAxis: { convertToPixel: (i: number) => number }, yAxis: { convertToPixel: (v: number) => number },
  hollow: boolean, upColor: string, downColor: string, range?: { from: number; to: number },
): void {
  const { from, to } = range ?? chart.getVisibleRange();
  const half = Math.max(chart.getBarSpace().gapBar / 2, 0.5);
  // The same rectangles either way: as rows for the graphics card where that drawing is on (glPlot.ts), else as 2D
  // calls, with the fill colour set only when it changes.
  const gl = glLayer(ctx);
  let style = "";
  if (half <= 0.5) {
    // Bodies no wider than a wick (zoomed far out): one high-to-low column per pixel, coloured by the column's first
    // open against its last close. A rectangle call per wick and body of every bar (48,000 a frame on eight
    // 2,000-bar charts) cost the browser more to take in than a frame allows.
    let col = NaN, top = 0, bottom = 0, open = 0, close = 0;
    const put = (): void => {
      if (Number.isNaN(col)) return;
      const color = close >= open ? upColor : downColor;
      if (gl) { gl.rect(col - 0.5, top, 1, Math.max(bottom - top, 1), color); return; }
      if (color !== style) ctx.fillStyle = style = color;
      ctx.fillRect(col - 0.5, top, 1, Math.max(bottom - top, 1));
    };
    for (let i = Math.max(from, 0); i < to; i++) {
      const r = result[i];
      if (r?.open === undefined || r.high === undefined || r.low === undefined || r.close === undefined) continue; // gap
      const x = Math.round(xAxis.convertToPixel(i));
      const yh = yAxis.convertToPixel(r.high), yl = yAxis.convertToPixel(r.low);
      if (x !== col) { put(); col = x; top = yh; bottom = yl; open = r.open; }
      else { top = Math.min(top, yh); bottom = Math.max(bottom, yl); }
      close = r.close;
    }
    put();
    gl?.flush();
    return;
  }
  for (let i = Math.max(from, 0); i < to; i++) {
    const r = result[i];
    if (r?.open === undefined || r.high === undefined || r.low === undefined || r.close === undefined) continue; // gap
    const x = xAxis.convertToPixel(i);
    const yo = yAxis.convertToPixel(r.open), yh = yAxis.convertToPixel(r.high), yl = yAxis.convertToPixel(r.low), yc = yAxis.convertToPixel(r.close);
    const up = r.close >= r.open;
    const color = up ? upColor : downColor;
    const bx = x - half, by = Math.min(yo, yc), bw = half * 2, bh = Math.max(Math.abs(yc - yo), 1);
    if (gl) {
      gl.rect(x - 0.5, yh, 1, Math.max(yl - yh, 1), color);
      if (up && hollow) {
        // a 1px stroke centred on the body's edge
        gl.rect(bx - 0.5, by - 0.5, bw + 1, 1, color); gl.rect(bx - 0.5, by + bh - 0.5, bw + 1, 1, color);
        gl.rect(bx - 0.5, by + 0.5, 1, bh - 1, color); gl.rect(bx + bw - 0.5, by + 0.5, 1, bh - 1, color);
      } else gl.rect(bx, by, bw, bh, color);
      continue;
    }
    if (color !== style) ctx.fillStyle = ctx.strokeStyle = style = color;
    ctx.fillRect(x - 0.5, yh, 1, Math.max(yl - yh, 1));
    if (up && hollow) ctx.strokeRect(bx, by, bw, bh);
    else ctx.fillRect(bx, by, bw, bh);
  }
  gl?.flush();
}

export function registerCandles(): void {
  registerIndicator(ART_CANDLES);
}

// Minimizing the pane gives it no height; transparent bars keep the (empty) built-in series invisible.
export function collapseBuiltInPrice(chart: Chart): void {
  chart.setPaneOptions({ id: CANDLE_PANE_ID, minHeight: 0, state: "minimize" });
  const t = "transparent";
  chart.setStyles({
    candle: {
      bar: {
        upColor: t, downColor: t, noChangeColor: t,
        upBorderColor: t, downBorderColor: t, noChangeBorderColor: t,
        upWickColor: t, downWickColor: t, noChangeWickColor: t,
      },
    },
  });
}

// How far the view is scrolled: the library's own count of bars between the newest bar and the plot's right edge
// (negative: scrolled back). Read off the chart's store, which the public API does not expose: every pixel estimate of
// it is off by a pixel (the plot's width and the store's differ), and a view re-seated from an estimate creeps a pixel a
// tick. Null where the store is not there (a fake, another build): the view is then the library's to place.
let storeMissingSaid = false;
export function viewOffset(chart: Chart): number | null {
  // shortcut: private field of the pinned klinecharts 10.1.1 (no public getter, and a pixel estimate creeps); re-check on any bump, the test and a null here (view snaps to the live edge) show it.
  const store = (chart as unknown as { _chartStore?: { getLastBarRightSideDiffBarCount?: () => number } })._chartStore;
  if (typeof store?.getLastBarRightSideDiffBarCount !== "function" && import.meta.env.DEV && !storeMissingSaid) {
    storeMissingSaid = true;
    console.warn("klinecharts _chartStore.getLastBarRightSideDiffBarCount is not there (pinned 10.1.1): a panned chart will snap to the live edge on reload");
  }
  const off = store?.getLastBarRightSideDiffBarCount?.();
  return typeof off === "number" && Number.isFinite(off) ? off : null;
}

const seated = new WeakMap<Chart, number>();

// Seats the view at `off` bars past the newest bar. The library's init load (resetData) re-seats it at the initial
// right offset, so the next reload keeps it. Skipped when it is already what was last written (a steady tick).
export function seatView(chart: Chart, off: number): void {
  const distance = off * chart.getBarSpace().bar;
  if (seated.get(chart) === distance) return;
  seated.set(chart, distance);
  chart.setOffsetRightDistance(distance);
}

// Keeps the view where it is across the reloads that follow (setDataLoader and resetData both reload).
export function holdView(chart: Chart): void {
  const off = viewOffset(chart);
  if (off !== null) seatView(chart, off);
}

// resetData that leaves the view where it was (a tick or a new study value must not move a panned chart).
export function resetKeepingView(chart: Chart): void {
  holdView(chart);
  chart.resetData();
}

// Per chart: the grid last handed to the library and the library's own tick callback (subscribeBar), set once its
// load has landed. A reload (resetData) unsubscribes, which drops both.
const liveFeeds = new Map<string, { bars: ReadonlyArray<{ timestamp: number }>; push?: (bar: KLineData) => void }>();

// Recompute and repaint after a series was handed new values and the bars did not change (a study frame). Through the
// library's own update where its load has landed: the newest bar is pushed again, which recomputes every indicator
// (each held result re-maps what changed) and repaints, without the reload's walk over every bar (50 ms a frame on
// eight 20,000-bar charts). A reload otherwise.
export function refreshData(chart: Chart): void {
  const feed = liveFeeds.get(chart.id);
  const newest = feed?.bars[feed.bars.length - 1];
  if (feed?.push && newest) feed.push(newest as KLineData);
  else resetKeepingView(chart);
}

// How many leading bars of `next` are the very objects of `prev`, when `next` is `prev` with only its newest bar
// replaced and/or bars appended (a live tick); -1 otherwise. The renderer reuses a bar object per instant, the newest excepted.
export function tickFrom(prev: ReadonlyArray<{ timestamp: number }>, next: ReadonlyArray<{ timestamp: number }>): number {
  const same = prev.length - 1;
  if (same < 0 || next.length < prev.length || next[same]!.timestamp !== prev[same]!.timestamp) return -1;
  for (let i = 0; i < same; i++) if (next[i] !== prev[i]) return -1;
  return same;
}

// The library's time axis re-reads the calendar parts of EVERY bar whenever the bar count changes (its tick cache is
// keyed on the count), through Intl formatToParts: about 5 ms a chart per new bar at 2,000 bars, a skipped frame on
// eight charts. The parts of an instant never change, so they are kept per timezone and shared by every chart.
const partsByZone = new Map<string, Map<number, Intl.DateTimeFormatPart[]>>();
const memoised = new WeakSet<object>();
export function memoDateParts(chart: Chart): void {
  // shortcut: private store of the pinned klinecharts 10.1.1 (no public getter for its formatter); on a bump that drops it this is a no-op and a new bar costs the extra frame again.
  const fmt = (chart as unknown as { _chartStore?: { getDateTimeFormat?: () => Intl.DateTimeFormat } })._chartStore?.getDateTimeFormat?.();
  if (!fmt || memoised.has(fmt)) return; // a timezone change makes a new formatter, memoised on the next call
  memoised.add(fmt);
  const zone = fmt.resolvedOptions().timeZone;
  let memo = partsByZone.get(zone);
  if (!memo) partsByZone.set(zone, (memo = new Map()));
  const real = fmt.formatToParts.bind(fmt);
  fmt.formatToParts = (date) => {
    if (date === undefined) return real();
    const at = +date;
    let parts = memo.get(at);
    if (!parts) {
      if (memo.size > 100000) memo.clear();
      memo.set(at, (parts = real(date)));
    }
    return parts;
  };
}

// Loads the shared spine grid (timestamp-only items, own array per chart) and the renderer's OHLC map.
// `since` (ms): the map is the one handed over last, changed in place at that time and after, so only those bars are
// read again; without it every bar is.
export function setCandleData(chart: Chart, ohlcByTime: Map<number, Ohlc>, grid: ReadonlyArray<{ timestamp: number }>, since?: number): void {
  memoDateParts(chart);
  let hold = candleHolds.get(chart.id);
  if (!hold) candleHolds.set(chart.id, (hold = { ohlcByTime, held: [], empty: ohlcByTime.size === 0 }));
  // A chart with no candlestick of its own is handed the same empty map on every trade: its rows are already empty.
  else if (hold.empty && hold.ohlcByTime === ohlcByTime && ohlcByTime.size === 0) { /* nothing changed */ }
  else if (since !== undefined && hold.ohlcByTime === ohlcByTime) { heldCalcs.get(hold)?.since(since); noteDirty((hold.dirty ??= cleanDirty()), since); hold.empty = false; }
  else {
    hold.ohlcByTime = ohlcByTime; // also when it is the same Map after an in-place change
    heldCalcs.get(hold)?.reset();
    noteDirty((hold.dirty ??= cleanDirty()));
    hold.empty = ohlcByTime.size === 0;
  }
  // A live tick goes through the library's own update (one recompute and repaint): reloading on every tick cost two
  // or more frames a batch (docs/v12/live-rendering-performance.md). Each update recomputes every indicator.
  const feed = liveFeeds.get(chart.id);
  const same = feed?.push ? tickFrom(feed.bars, grid) : -1;
  if (feed?.push && same >= 0) {
    const had = feed.bars.length;
    feed.bars = grid;
    for (let i = same; i < grid.length; i++) feed.push(grid[i] as KLineData);
    if (grid.length !== had) refreshAxisLabels(chart.id); // a new bar: the tags were read against the bars before it
    return;
  }
  holdView(chart); // setDataLoader below reloads, and a reload re-seats the view
  // each chart gets its own array of the shared bar objects; they are never edited afterwards
  const bars = ownArray(grid) as KLineData[];
  const mine: { bars: ReadonlyArray<{ timestamp: number }>; push?: (bar: KLineData) => void } = { bars };
  liveFeeds.set(chart.id, mine);
  chart.setDataLoader({
    getBars: ({ callback }) => callback(ownArray(mine.bars) as KLineData[]), // the newest grid: a later reload must not go back to the one before the ticks
    subscribeBar: ({ callback }) => { mine.push = callback; },
    unsubscribeBar: () => { delete mine.push; },
  });
  if (!chart.getIndicators({ name: ART_CANDLES_NAME, paneId: ART_PANE_ID }).length) {
    chart.createIndicator({ name: ART_CANDLES_NAME, paneId: ART_PANE_ID, extendData: chart.id }, true);
  }
  if (chart.getSymbol()) chart.resetData();
  else {
    chart.setSymbol({ ticker: "ART" });
    chart.setPeriod({ type: "day", span: 1 });
  }
}

export function setCandleStyle(chart: Chart, style: CandleStyle): void {
  candleStyles.set(chart.id, style);
  chart.resize(); // overrideIndicator with unchanged fields is a no-op (nothing to repaint); resize re-lays-out and repaints
}

export function setCandleColors(chart: Chart, colors: CandleColors): void {
  candleColorsByChart.set(chart.id, { ...colors });
  chart.resize(); // same repaint route as setCandleStyle
}

export function releaseCandleData(chart: Chart): void {
  candleColorsByChart.delete(chart.id);
  candleStyles.delete(chart.id);
  const hold = candleHolds.get(chart.id);
  if (hold) dropHeld(hold);
  candleHolds.delete(chart.id);
  liveFeeds.delete(chart.id);
}
