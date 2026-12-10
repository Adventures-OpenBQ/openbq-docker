// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerOverlay, type Chart, type Coordinate, type OverlayTemplate } from "klinecharts";
import { pointsOf } from "../../chartDrawings";
import type { ChartDrawing, ChartPoint } from "../../types";
import { handlesOf } from "../dragEdit";

export const ART_DRAWING_NAME = "ART_DRAWING";

// Drawing times are unix seconds; klinecharts timestamps are milliseconds.
/** `selected` colours a selected drawing (and widens it a pixel); `ink` is the text on a tag's filled label. */
export interface DrawingColors { segment: string; fib: string; gann: string; selected?: string; ink?: string }
export interface DrawOpts {
  logScale: boolean;
  /** Start time (seconds, ascending) of every bar at the chart's current interval. */
  bars: readonly number[];
  paneId?: string;
  /** The pane axis the prices are on; absent is the pane's default (right) axis. An overlay has no axis of its own in 10.1.1, so the figures convert their prices through this one. */
  yAxisId?: string;
}
export interface OverlayHandle {
  update: (drawing: ChartDrawing, edge: number, opts?: Partial<DrawOpts>) => void;
  setColors: (colors: DrawingColors) => void;
  /** A selected drawing is drawn in `colors.selected`, a pixel wider, with a dot on each handle. */
  setSelected: (on: boolean) => void;
  remove: () => void;
}

// The bar a saved time belongs to: the one with the greatest start <= time. A gap (weekend, session break) lands
// on the bar before it. Before the first bar -> the first bar; after the last bar's end -> the last bar (clamped,
// not extrapolated). Drawing times never join the chart's grid: this only picks which existing bar to draw on.
export function snapDrawingTimeToBar(time: number, bars: readonly number[]): number {
  if (!bars.length) return time;
  let lo = 0;
  let hi = bars.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (bars[mid]! <= time) lo = mid; else hi = mid - 1;
  }
  return bars[lo]!;
}

export interface Sample { time: number; value: number; x: number; y: number }

// A ray/fan line on a non-linear axis: price follows the stored linear slope over time; x runs linearly in time
// between the two end bars, y goes through the axis, so the line curves on log. Unplaceable (NaN) samples drop.
export function sampleSlope(
  a: ChartPoint, slope: number, far: number, x0: number, x1: number, yOf: (v: number) => number, n = 64,
): Sample[] {
  const out: Sample[] = [];
  for (let i = 0; i <= n; i++) {
    const f = i / n;
    const time = a.time + f * (far - a.time);
    const value = a.value + slope * (time - a.time);
    const y = yOf(value);
    if (Number.isFinite(y)) out.push({ time, value, x: x0 + f * (x1 - x0), y });
  }
  return out;
}

interface State {
  drawing: ChartDrawing; lines: ChartPoint[][]; colors: DrawingColors; logScale: boolean; selected: boolean; yAxisId?: string;
}
const states = new Map<string, State>();
let seq = 0;

const colorOf = (s: State) => s.colors[s.drawing.kind === "gann" ? "gann" : s.drawing.kind === "fib" ? "fib" : "segment"];

const HANDLE_RADIUS = 3;
const LABEL_SIZE = 12;

export const ART_DRAWING: OverlayTemplate<string> = {
  name: ART_DRAWING_NAME,
  totalStep: 2, // one point completes it: points given at create time are final
  lock: true,
  needDefaultPointFigure: false,
  needDefaultXAxisFigure: false,
  needDefaultYAxisFigure: false,
  createPointFigures: ({ chart, overlay, coordinates: given, bounding, xAxis, yAxis: own }) => {
    const s = states.get(overlay.extendData);
    if (!s) return [];
    // Prices on another axis (the left one): the library converts an overlay's points on the default axis, so each y
    // is converted again through the right one here, on every draw, which keeps it right when that scale moves.
    const toY = s.yAxisId === undefined ? null : (value: number): number =>
      (chart.convertToPixel({ value }, { paneId: overlay.paneId, yAxisId: s.yAxisId }) as { y?: number }).y ?? Number.NaN;
    const coordinates = toY === null ? given : given.map((c, i) => ({ x: c.x, y: toY(overlay.points[i]?.value ?? Number.NaN) }));
    const yAxis = toY === null ? own : ({ convertToPixel: toY } as unknown as typeof own);
    const d = s.drawing;
    const color = s.selected && s.colors.selected ? s.colors.selected : colorOf(s);
    const size = s.selected ? 2 : 1;
    const line = (path: Coordinate[]) => ({ type: "line", attrs: { coordinates: path }, styles: { color, size }, ignoreEvent: true });
    const c0 = coordinates[0] as Coordinate;
    let figures: { type: string; attrs: unknown; styles?: unknown; ignoreEvent?: boolean }[] = [];
    if (d.kind === "vline") figures = [line([{ x: c0.x, y: 0 }, { x: c0.x, y: bounding.height }])];
    else if (d.kind === "vray") figures = [line([c0, { x: c0.x, y: 0 }])];
    else if (d.kind === "text") {
      figures = [{ type: "text", attrs: { x: c0.x, y: c0.y, text: d.text, baseline: "bottom" }, styles: { color, size: LABEL_SIZE, backgroundColor: "transparent" }, ignoreEvent: true }];
    } else if (d.kind === "tag") {
      figures = [{
        type: "text", attrs: { x: c0.x, y: c0.y, text: d.text, baseline: "middle" },
        styles: { color: s.colors.ink ?? color, size: LABEL_SIZE, backgroundColor: color, borderRadius: 3, paddingLeft: 4, paddingRight: 4, paddingTop: 2, paddingBottom: 2 },
        ignoreEvent: true,
      }];
    } else {
      const curved = s.logScale && yAxis && (d.kind === "ray" || d.kind === "gann");
      figures = s.lines.map((pair, k) => {
        const p0 = coordinates[2 * k] as Coordinate;
        const p1 = coordinates[2 * k + 1] as Coordinate;
        let path: Coordinate[] = [p0, p1];
        if (curved) {
          const slope = d.kind === "ray" ? d.slope : (d as Extract<ChartDrawing, { kind: "gann" }>).slopes[k]!;
          path = sampleSlope(pair[0]!, slope, pair[1]!.time, p0.x, p1.x, (v) => yAxis.convertToPixel(v));
        }
        return line(path);
      });
    }
    if (s.selected && xAxis && yAxis) {
      for (const h of handlesOf(d)) {
        if (!Number.isFinite(h.at.value)) continue; // a vertical line has no price to put a dot on
        const x = xAxis.convertTimestampToPixel(h.at.time * 1000);
        const y = yAxis.convertToPixel(h.at.value);
        if (Number.isFinite(x) && Number.isFinite(y)) figures.push({ type: "circle", attrs: { x, y, r: HANDLE_RADIUS }, styles: { style: "fill", color }, ignoreEvent: true });
      }
    }
    return figures as never;
  },
};

export function registerDrawings(): void {
  registerOverlay(ART_DRAWING);
}

function overlayPoints(drawing: ChartDrawing, lines: ChartPoint[][], o: DrawOpts) {
  // A vertical line has no price of its own (it spans the pane); the others carry their anchor.
  const points = drawing.kind === "vline" ? [{ time: drawing.time, value: 0 }]
    : drawing.kind === "vray" || drawing.kind === "text" || drawing.kind === "tag" ? [drawing.a] : lines.flat();
  return points.map((p) => ({
    timestamp: snapDrawingTimeToBar(p.time, o.bars) * 1000, value: p.value,
  }));
}

export function drawExisting(
  chart: Chart, drawing: ChartDrawing, edge: number, colors: DrawingColors, opts: DrawOpts,
): OverlayHandle {
  const key = `${ART_DRAWING_NAME}#${++seq}`;
  let o = opts;
  const state: State = { drawing, lines: pointsOf(drawing, edge), colors, logScale: o.logScale, selected: false, yAxisId: o.yAxisId };
  states.set(key, state);
  const id = chart.createOverlay({
    id: key, name: ART_DRAWING_NAME, paneId: o.paneId ?? "arts_pane", extendData: key,
    points: overlayPoints(drawing, state.lines, o),
  }) as string | null;
  return {
    update: (next, e, patch) => {
      o = { ...o, ...patch };
      state.drawing = next;
      state.lines = pointsOf(next, e);
      state.logScale = o.logScale;
      state.yAxisId = o.yAxisId;
      chart.overrideOverlay({ id: key, points: overlayPoints(next, state.lines, o) });
      chart.resize();
    },
    setColors: (c) => { state.colors = c; chart.resize(); },
    setSelected: (on) => { if (state.selected === on) return; state.selected = on; chart.resize(); },
    remove: () => {
      states.delete(key);
      if (id) chart.removeOverlay({ id });
    },
  };
}
