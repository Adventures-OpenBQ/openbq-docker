// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, type Chart, type IndicatorTemplate } from "klinecharts";
import { withAlpha } from "../createChartTheme";
import type { FillPattern } from "../pen";
import { paneHost } from "./paneHost";

export const ART_BAND_FILL_NAME = "ART_BAND_FILL";

/** The shade's opacity when the instance names none (spec, the Shade ruling). */
export const DEFAULT_SHADE_OPACITY = 0.15;

export interface BandItem { x: number; up: number; lo: number }
type Values = ReadonlyMap<number, number | null | undefined>;
const placed = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

// Per bar index, the pixel pair of the two outputs found BY TIMESTAMP; null where either side has no value.
export function bandPoints(
  from: number, to: number, timestampAt: (i: number) => number, upper: Values, lower: Values,
  xAt: (i: number) => number, yAt: (v: number) => number,
): (BandItem | null)[] {
  const out: (BandItem | null)[] = [];
  for (let i = from; i < to; i++) {
    const t = timestampAt(i);
    const [u, l] = [upper.get(t), lower.get(t)];
    out.push(placed(u) && placed(l) ? { x: xAt(i), up: yAt(u), lo: yAt(l) } : null);
  }
  return out;
}

// Runs of consecutive placed points; a gap ends a run, and a run of one point has no area.
export function bandRuns(items: ReadonlyArray<BandItem | null>): BandItem[][] {
  const runs: BandItem[][] = [];
  let run: BandItem[] = [];
  const flush = () => { if (run.length >= 2) runs.push(run); run = []; };
  for (const item of items) item ? run.push(item) : flush();
  flush();
  return runs;
}

// Up the upper line left to right, then back down the lower line.
export function bandPolygon(run: ReadonlyArray<BandItem>): [number, number][] {
  return [...run.map((p): [number, number] => [p.x, p.up]), ...[...run].reverse().map((p): [number, number] => [p.x, p.lo])];
}

export interface HatchSpec { size: number; ink: string; lines: [number, number, number, number][]; dot: { x: number; y: number; r: number } | null }

// One 8px tile for createPattern. Strokes carry 3x the fill's opacity (capped at 1): a hatch covers about a
// third of its tile and would otherwise read as a fainter solid.
export function hatchSpec(pattern: FillPattern, color: string, opacity: number): HatchSpec | null {
  if (pattern === "solid") return null;
  const ink = withAlpha(color, Math.min(1, opacity * 3));
  if (pattern === "dots") return { size: 8, ink, lines: [], dot: { x: 4, y: 4, r: 1.2 } };
  return { size: 8, ink, lines: pattern === "cross" ? [[0, 8, 8, 0], [0, 0, 8, 8]] : [[0, 8, 8, 0]], dot: null };
}

function tileOf(spec: HatchSpec): HTMLCanvasElement | null {
  if (typeof document === "undefined") return null;
  const tile = document.createElement("canvas");
  tile.width = tile.height = spec.size;
  const ctx = tile.getContext("2d");
  if (!ctx) return null;
  ctx.strokeStyle = ctx.fillStyle = spec.ink;
  ctx.lineWidth = 1;
  ctx.beginPath();
  for (const [x1, y1, x2, y2] of spec.lines) { ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); }
  ctx.stroke();
  if (spec.dot) { ctx.beginPath(); ctx.arc(spec.dot.x, spec.dot.y, spec.dot.r, 0, Math.PI * 2); ctx.fill(); }
  return tile;
}

interface BandState {
  upperKey: string; lowerKey: string; fill: string; tile: HTMLCanvasElement | null;
  values: Map<string, Values>;
}
const host = paneHost<BandState>(ART_BAND_FILL_NAME);

export const ART_BAND_FILL: IndicatorTemplate<unknown, unknown, string> = {
  name: ART_BAND_FILL_NAME,
  shortName: "",
  series: "normal",
  zLevel: -1, // behind the candles and the study's own lines
  figures: [],
  calc: () => [],
  draw: ({ ctx, chart, indicator, xAxis, yAxis }) => {
    const bands = host.states(indicator.extendData);
    if (!bands) return true;
    const list = chart.getDataList();
    const { from, to } = chart.getVisibleRange();
    const [lo, hi] = [Math.max(from - 1, 0), Math.min(to + 1, list.length)];
    for (const b of bands) {
      const [upper, lower] = [b.values.get(b.upperKey), b.values.get(b.lowerKey)];
      if (!upper || !lower) continue;
      const items = bandPoints(lo, hi, (i) => list[i]!.timestamp, upper, lower, (i) => xAxis.convertToPixel(i), (v) => yAxis.convertToPixel(v));
      ctx.fillStyle = (b.tile && ctx.createPattern?.(b.tile, "repeat")) || b.fill;
      for (const run of bandRuns(items)) {
        ctx.beginPath();
        bandPolygon(run).forEach(([x, y], k) => (k ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
        ctx.closePath();
        ctx.fill();
      }
    }
    return true;
  },
};

export function registerBandFill(): void {
  registerIndicator(ART_BAND_FILL);
}

// The shade between a banded study's two outputs. The renderer owns the per-timestamp value maps and hands
// them over with setValues(key, map) (held by reference, edited in place); a null on either side is a gap.
// Drawn on the given y axis of the pane (absent: the pane's default), the one the study's lines are on.
export function attachBandFill(
  chart: Chart, paneId: string, upperKey: string, lowerKey: string, color: string, opacity: number, pattern: FillPattern = "solid",
  yAxisId?: string,
): {
  setValues: (key: string, values: Values) => void;
  setColor: (color: string, opacity: number, pattern?: FillPattern) => void;
  detach: () => void;
} {
  const state: BandState = { upperKey, lowerKey, fill: "", tile: null, values: new Map() };
  let look = "";
  const style = (c: string, o: number, p: FillPattern) => {
    look = `${c}|${o}|${p}`;
    state.fill = withAlpha(c, o);
    const spec = hatchSpec(p, c, o);
    state.tile = spec && tileOf(spec);
  };
  style(color, opacity, pattern);
  const remove = host.add(chart, paneId, state, yAxisId);
  return {
    // No repaint here: the study pass, the only caller, refreshes every chart whose lines it handed over (refreshSeries).
    setValues: (key, values) => { if (key === upperKey || key === lowerKey) state.values.set(key, values); },
    setColor: (c, o, p = "solid") => { if (`${c}|${o}|${p}` === look) return; style(c, o, p); chart.resize(); },
    detach: () => { state.values.clear(); remove(); },
  };
}
