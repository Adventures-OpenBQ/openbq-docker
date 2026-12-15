// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, type Chart, type IndicatorTemplate, type KLineData } from "klinecharts";
import { heldResult } from "./bars";
import { spanSource } from "./figureSpan";
import { ART_PANE_ID, paintCandles, refreshData } from "./candles";
import { glLayer } from "./glPlot";
import { cleanDirty, drawHeld, dropHeld, noteDirty, type Dirty } from "./heldPicture";

// Every non-first-candle series on the shared grid: lines (plain, stepped, dots), areas, volume bars, OHLC bars and
// extra candlesticks, one registered indicator per series in the arts pane, on the axis it names. Grid items carry
// a timestamp only; the renderer owns each series' per-timestamp value map and hands it over by reference.
export const ART_SERIES_NAME = "ART_SERIES";

export type SeriesKind = "line" | "area" | "volume" | "ohlc" | "candle";

export interface SeriesPoint { value?: number; open?: number; high?: number; low?: number; close?: number; color?: string }
type Values = ReadonlyMap<number, SeriesPoint>;

export interface SeriesLook {
  color: string;
  width: number;
  /** A width-1 dash pattern (penDash); multiplied by the width here. Empty: solid. */
  dash: readonly number[];
  /** Hold each level until the next point (a sessioned study). */
  step: boolean;
  /** Draw the connecting line (false with `points`: a dots-only study such as SAR). */
  line: boolean;
  /** Mark each point with a dot (a one-point line would otherwise be a dash). */
  points: boolean;
  /** Area fill, top and bottom colour. */
  fillTop: string;
  fillBottom: string;
  /** Candle colours and style, for an extra candlestick series. */
  up: string;
  down: string;
  hollow: boolean;
}

export const DEFAULT_LOOK: SeriesLook = {
  color: "#888888", width: 1, dash: [], step: false, line: true, points: false,
  fillTop: "rgba(136,136,136,0.15)", fillBottom: "rgba(136,136,136,0)", up: "#26a69a", down: "#ef5350", hollow: false,
};

// What one bar of the result array holds: `high`/`low` feed the pane's scale; the rest is what draw reads.
type Row = SeriesPoint;
const KEYS = ["value", "open", "high", "low", "close", "color"] as const;

const finite = (v: number | undefined): v is number => typeof v === "number" && Number.isFinite(v);

// Fills `row` in place and deletes only what must go: this runs for every bar of a series handed new values, and
// deleting all six keys first (which also de-optimises the row objects) cost three times the candles' mapping.
export function rowOf(kind: SeriesKind, p: SeriesPoint | undefined, row: Row = {}): Row {
  if (kind === "candle" || kind === "ohlc") {
    if (p && finite(p.open) && finite(p.high) && finite(p.low) && finite(p.close)) {
      row.open = p.open; row.high = p.high; row.low = p.low; row.close = p.close;
      if (row.value !== undefined) delete row.value;
      if (row.color !== undefined) delete row.color;
      return row;
    }
  } else if (p && finite(p.value)) {
    row.value = p.value;
    row.high = p.value;
    row.low = kind === "volume" ? 0 : p.value; // volume grows off the floor of its scale
    if (p.color !== undefined) row.color = p.color;
    else if (row.color !== undefined) delete row.color;
    if (row.open !== undefined) delete row.open;
    if (row.close !== undefined) delete row.close;
    return row;
  }
  for (const k of KEYS) if (row[k] !== undefined) delete row[k]; // a gap
  return row;
}

interface State {
  kind: SeriesKind;
  look: SeriesLook;
  values: Values;
  calc: ReturnType<typeof heldResult<Row>>;
  held: Row[];
  /** How far back the values changed since the kept picture was made (heldPicture.ts), and the look as its key. */
  dirty: Dirty;
  lookKey: string;
}
// klinecharts deep-clones extendData, so the indicator carries this key only.
const states = new Map<string, State>();
let nextId = 0;

// Runs of consecutive bars that have a value, as pixel points; a missing bar ends a run.
function runs(result: readonly (Row | undefined)[], lo: number, hi: number, xAt: (i: number) => number, yAt: (v: number) => number): [number, number][][] {
  const out: [number, number][][] = [];
  let run: [number, number][] = [];
  for (let i = lo; i < hi; i++) {
    const v = result[i]?.value;
    if (v === undefined) { if (run.length) out.push(run); run = []; continue; }
    run.push([xAt(i), yAt(v)]);
  }
  if (run.length) out.push(run);
  return out;
}

// Points of a run with a stepped join: level held to the next x, then the vertical.
export function stepped(run: readonly [number, number][]): [number, number][] {
  const out: [number, number][] = [];
  run.forEach(([x, y], k) => { if (k) out.push([x, run[k - 1]![1]]); out.push([x, y]); });
  return out;
}

spanSource(ART_SERIES_NAME, (ask, from, to) => states.get(ask.extendData as string)?.calc.span(ask.result, from, to));

export const ART_SERIES: IndicatorTemplate<Row, unknown, string> = {
  name: ART_SERIES_NAME,
  shortName: "",
  series: "normal",
  figures: [{ key: "high" }, { key: "low" }],
  calc: (_list: KLineData[], indicator) => {
    const s = states.get(indicator.extendData);
    return s ? s.calc.calc(_list) : [];
  },
  draw: ({ ctx, chart, indicator, bounding, xAxis, yAxis }) => {
    const s = states.get(indicator.extendData);
    if (!s) return true;
    const { from, to } = chart.getVisibleRange();
    const result = indicator.result;
    const [lo, hi] = [Math.max(from - 1, 0), Math.min(to + 1, result.length)];
    const { look } = s;
    const paint = (c: CanvasRenderingContext2D, a: number, b: number): void => paintSeries(c, chart, s, result, bounding.height, xAxis, yAxis, a, b);
    // Kept as a picture up to the newest bars (heldPicture.ts): separate bars, and a solid line or area, which is
    // split at one pixel column. A dash takes its phase from the run's start, so a dashed one is drawn whole.
    const bars = s.kind === "candle" || s.kind === "ohlc" || s.kind === "volume";
    if (!bars && look.dash.length > 0) { paint(ctx, lo, hi); return true; }
    let shade: number | undefined;
    if (s.kind === "area") {
      // An area's fill is shaded from its highest point, which both parts of a split drawing must agree on: found
      // here over every bar on screen. An area with a gap is shaded run by run, and drawn whole.
      let min = Infinity, max = -Infinity;
      for (let i = lo; i < hi; i++) {
        const v = result[i]?.value;
        if (v === undefined) { min = NaN; break; }
        if (v < min) min = v;
        if (v > max) max = v;
      }
      if (!(min <= max)) { paint(ctx, lo, hi); return true; }
      shade = Math.min(yAxis.convertToPixel(min), yAxis.convertToPixel(max));
    }
    const drawn = shade === undefined ? paint : (c: CanvasRenderingContext2D, a: number, b: number): void => paintSeries(c, chart, s, result, bounding.height, xAxis, yAxis, a, b, shade);
    drawHeld({
      slot: s, ctx, chart, count: result.length, lo, hi, xAt: (i) => xAxis.convertToPixel(i), yAxis,
      look: `${(s.lookKey ||= `${s.kind}|${JSON.stringify(look)}`)}${shade === undefined ? "" : `|${shade}`}`, dirty: s.dirty, paint: drawn,
      ...(bars ? {} : { reach: Math.max(look.width / 2, look.width + 1, 2) }),
    });
    return true;
  },
};

/** Draws bars [lo, hi) of one series. `shade`: where an area's fill starts (its highest point) when the caller draws it in parts. */
function paintSeries(
  ctx: CanvasRenderingContext2D, chart: Chart, s: State, result: readonly (Row | undefined)[], height: number,
  xAxis: { convertToPixel: (i: number) => number }, yAxis: { convertToPixel: (v: number) => number }, lo: number, hi: number,
  shade?: number,
): void {
  {
    const indicator = { result };
    const bounding = { height };
    const { look } = s;
    const xAt = (i: number) => xAxis.convertToPixel(i);
    const yAt = (v: number) => yAxis.convertToPixel(v);
    if (s.kind === "candle") {
      paintCandles(ctx, chart, indicator.result, xAxis, yAxis, look.hollow, look.up, look.down, { from: lo, to: hi });
      return;
    }
    if (s.kind === "ohlc") {
      const half = Math.max(chart.getBarSpace().gapBar / 2, 1);
      const gl = glLayer(ctx);
      if (gl) {
        // the same 1px strokes, as rectangles
        for (let i = lo; i < hi; i++) {
          const r = indicator.result[i];
          if (r?.open === undefined || r.high === undefined || r.low === undefined || r.close === undefined) continue;
          const x = Math.round(xAt(i)) + 0.5, yh = yAt(r.high), yl = yAt(r.low);
          gl.rect(x - 0.5, Math.min(yh, yl), 1, Math.abs(yl - yh), look.color);
          gl.rect(x - half, yAt(r.open) - 0.5, half, 1, look.color);
          gl.rect(x, yAt(r.close) - 0.5, half, 1, look.color);
        }
        gl.flush();
        return;
      }
      ctx.strokeStyle = look.color;
      ctx.lineWidth = 1;
      ctx.beginPath();
      for (let i = lo; i < hi; i++) {
        const r = indicator.result[i];
        if (r?.open === undefined || r.high === undefined || r.low === undefined || r.close === undefined) continue;
        const x = Math.round(xAt(i)) + 0.5;
        ctx.moveTo(x, yAt(r.high)); ctx.lineTo(x, yAt(r.low));
        ctx.moveTo(x - half, yAt(r.open)); ctx.lineTo(x, yAt(r.open));
        ctx.moveTo(x, yAt(r.close)); ctx.lineTo(x + half, yAt(r.close));
      }
      ctx.stroke();
      return;
    }
    if (s.kind === "volume") {
      const base = yAt(0);
      const w = Math.max(chart.getBarSpace().gapBar, 1);
      // Bars a pixel wide share pixel columns when zoomed far out: one bar per column, the tallest (see paintCandles).
      let col = NaN, tall = 0, colour = "";
      const gl = glLayer(ctx);
      const flush = (): void => {
        if (Number.isNaN(col)) return;
        if (gl) { gl.rect(col - w / 2, Math.min(tall, base), w, Math.max(Math.abs(base - tall), 1), colour); return; }
        ctx.fillStyle = colour;
        ctx.fillRect(col - w / 2, Math.min(tall, base), w, Math.max(Math.abs(base - tall), 1));
      };
      for (let i = lo; i < hi; i++) {
        const r = indicator.result[i];
        if (r?.value === undefined) continue;
        const x = w > 1 ? xAt(i) : Math.round(xAt(i));
        const y = yAt(r.value);
        if (x !== col || Math.abs(base - y) > Math.abs(base - tall)) { if (x !== col) flush(); col = x; tall = y; colour = r.color ?? look.color; }
      }
      flush();
      gl?.flush();
      return;
    }
    // line and area. On the graphics card (glPlot.ts): solid lines and dots, all runs in one layer, after the 2D
    // parts (an area's fill, a dashed line) so a line still lies over its own fill.
    const gl = look.dash.length === 0 || look.points ? glLayer(ctx) : null;
    const solid = gl !== null && look.dash.length === 0;
    for (const run of runs(indicator.result, lo, hi, xAt, yAt)) {
      const path = look.step ? stepped(run) : run;
      if (s.kind === "area" && path.length > 1) {
        const top = shade ?? Math.min(...path.map(([, y]) => y));
        const g = ctx.createLinearGradient(0, top, 0, bounding.height);
        g.addColorStop(0, look.fillTop);
        g.addColorStop(1, look.fillBottom);
        ctx.fillStyle = g;
        ctx.beginPath();
        path.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.lineTo(path.at(-1)![0], bounding.height);
        ctx.lineTo(path[0]![0], bounding.height);
        ctx.closePath();
        ctx.fill();
      }
      if (solid && look.line && path.length > 1) {
        for (let k = 1; k < path.length; k++) gl.seg(path[k - 1]![0], path[k - 1]![1], path[k]![0], path[k]![1], look.width, look.color);
      } else if (look.line && path.length > 1) {
        ctx.strokeStyle = look.color;
        ctx.lineWidth = look.width;
        ctx.lineJoin = "round";
        ctx.setLineDash(look.dash.map((d) => d * look.width));
        ctx.beginPath();
        path.forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.stroke();
        ctx.setLineDash([]);
      }
      if (look.points || (run.length === 1 && look.line)) {
        const r = Math.max(look.width + 1, 2);
        if (gl) { for (const [x, y] of run) gl.seg(x, y, x, y, r * 2, look.color); continue; }
        ctx.fillStyle = look.color;
        for (const [x, y] of run) { ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); }
      }
    }
    gl?.flush();
  }
}

export function registerSeries(): void {
  registerIndicator(ART_SERIES);
}

export interface SeriesHandle {
  readonly id: string;
  /**
   * Hand over the per-timestamp (ms) values. State only: the next resetData (setCandleData, refreshSeries) recomputes and repaints.
   * `since` (ms): these are the values handed over last, changed in place at that time and after -- only those bars
   * are read again. Without it, or for other values, every bar is.
   */
  set: (values: Values, since?: number) => void;
  /** Change the look. State only, like `set`. */
  setLook: (look: Partial<SeriesLook>) => void;
  /** The series' own value at a timestamp (a candle's close), or undefined. */
  valueAt: (timestamp: number) => number | undefined;
  /** Keep these values inside the axis range (RSI 30/70, MACD 0); null releases. */
  include: (lo: number | null, hi: number | null) => void;
  detach: () => void;
}

// Adds one series to the chart's arts pane on `yAxisId` (the pane's default axis when null/undefined).
export function addSeries(chart: Chart, kind: SeriesKind, look: Partial<SeriesLook> = {}, yAxisId?: string | null): SeriesHandle {
  const id = `art_series_${++nextId}`;
  const held: Row[] = [];
  const state: State = { kind, look: { ...DEFAULT_LOOK, ...look }, values: new Map(), held, calc: undefined as never, dirty: cleanDirty(), lookKey: "" };
  state.calc = heldResult<Row>((bar, _i, row) => rowOf(kind, state.values.get(bar.timestamp), row), { held });
  states.set(id, state);
  chart.createIndicator({ id, name: ART_SERIES_NAME, paneId: ART_PANE_ID, extendData: id, ...(yAxisId ? { yAxisId } : {}) }, true);
  return {
    id,
    set: (values, since) => {
      if (since !== undefined && state.values === values) { state.calc.since(since); noteDirty(state.dirty, since); }
      else { state.values = values; state.calc.reset(); noteDirty(state.dirty); }
    },
    setLook: (next) => { Object.assign(state.look, next); state.lookKey = ""; },
    valueAt: (timestamp) => {
      const p = state.values.get(timestamp);
      return p === undefined ? undefined : p.value ?? p.close;
    },
    include: (lo, hi) => { chart.overrideIndicator({ id, name: ART_SERIES_NAME, paneId: ART_PANE_ID, minValue: lo, maxValue: hi } as never); },
    detach: () => { states.delete(id); dropHeld(state); chart.removeIndicator({ id, name: ART_SERIES_NAME, paneId: ART_PANE_ID }); },
  };
}

// Recompute and repaint every indicator of the chart from the values handed over since the last refresh.
export function refreshSeries(chart: Chart): void {
  if (chart.getSymbol()) refreshData(chart);
}
