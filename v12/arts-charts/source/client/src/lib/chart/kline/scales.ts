// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Chart, YAxisTemplate } from "klinecharts";

export type ScaleMode = "log" | "percent" | "linear";
// Value of the scale's first series at a data index; undefined for a gap or out of range.
export type ValueAt = (dataIndex: number) => number | undefined;

export const LOG_AXIS = "art_log";
export const PCT_AXIS = "art_pct";

// The built-in log is log10(1 + v) and the built-in percent reads the built-in price series: neither is used.
// True log: the real (pixel-linear) space is log10 of the value; display space is the price itself.
export const ART_LOG_AXIS: YAxisTemplate = {
  name: LOG_AXIS,
  minSpan: () => 0.01,
  // A value at or below zero has no place on it (NaN is not drawn): one a pan brings into view after the refusal check.
  valueToRealValue: (v) => (v > 0 ? Math.log10(v) : NaN),
  realValueToValue: (r) => 10 ** r,
  realValueToDisplayValue: (r) => 10 ** r,
  displayValueToRealValue: (d) => (d > 0 ? Math.log10(d) : NaN),
  createRange: ({ defaultRange: d }) => {
    const realTo = d.to > 0 ? Math.log10(d.to) : 1;
    // shortcut: the range carries no values, so a floor at or below zero becomes two decades under the top;
    // scan the axis's own series for its smallest positive value if that floor ever reads wrong.
    const realFrom = d.from > 0 ? Math.log10(d.from) : realTo - 2;
    return { ...d, realFrom, realTo, realRange: realTo - realFrom, displayFrom: d.from, displayTo: d.to, displayRange: d.range };
  },
};

// One registered percent template per axis of a pane (left and right): createRange is told the chart but not which
// axis is asking, so each axis takes a template of its own. Chart id -> template name -> that axis and its first
// series' values.
const PCT_NAMES = [PCT_AXIS, "art_pct_2"] as const;
const sources = new Map<string, Map<string, { id: string; valueAt: ValueAt }>>();

export function percentBaseFrom(chart: Chart, firstSeriesValueAt: ValueAt): number {
  const { from, to } = chart.getVisibleRange();
  for (let i = Math.max(from, 0); i < to; i++) {
    const v = firstSeriesValueAt(i);
    if (v !== undefined && Number.isFinite(v) && v !== 0) return v;
  }
  return NaN;
}

// Percent is affine in the value, so real space = percent and the value<->percent map is read off the
// range (as the built-in does); the base only enters through createRange.
const affine = (v: number, f0: number, fr: number, t0: number, tr: number) => (fr === 0 ? t0 : ((v - f0) / fr) * tr + t0);
const pctAxis = (name: string): YAxisTemplate => ({
  name,
  minSpan: () => 0.01,
  displayValueToText: (v) => v.toFixed(2) + "%",
  valueToRealValue: (v, { range: r }) => affine(v, r.from, r.range, r.realFrom, r.realRange),
  realValueToValue: (v, { range: r }) => affine(v, r.realFrom, r.realRange, r.from, r.range),
  realValueToDisplayValue: (v) => v,
  displayValueToRealValue: (v) => v,
  createRange: ({ chart, defaultRange: d }) => {
    const source = sources.get(chart.id)?.get(name)?.valueAt;
    const base = source ? percentBaseFrom(chart, source) : NaN;
    if (!Number.isFinite(base)) return d;
    const realFrom = (d.from / base - 1) * 100;
    const realTo = (d.to / base - 1) * 100;
    const realRange = realTo - realFrom;
    return { ...d, realFrom, realTo, realRange, displayFrom: realFrom, displayTo: realTo, displayRange: realRange };
  },
});
export const ART_PCT_AXES: YAxisTemplate[] = PCT_NAMES.map(pctAxis);
export const ART_PCT_AXIS = ART_PCT_AXES[0]!;

export function scaleAxisName(mode: ScaleMode): string {
  return mode === "log" ? LOG_AXIS : mode === "percent" ? PCT_AXIS : "normal";
}

export function releaseScaleSource(chart: Chart): void {
  sources.delete(chart.id);
}

const LOG_REFUSED = "Log scale needs every visible value above zero; this scale holds values at or below zero, so it stays linear.";
const LOG_UNCHECKED = "Log scale needs the visible values to check them; none were provided, so it stays linear.";

// valueAt (deviation from the 4-argument brief signature) supplies the scale's first-series values:
// the log check scans the visible window, percent takes its base from it.
export function applyScale(
  chart: Chart, paneId: string, id: string, mode: ScaleMode, valueAt?: ValueAt, position?: "left" | "right",
): { applied: ScaleMode; refused?: string } {
  let applied = mode;
  let refused: string | undefined;
  if (mode === "log") {
    if (!valueAt) { applied = "linear"; refused = LOG_UNCHECKED; }
    else {
      const { from, to } = chart.getVisibleRange();
      for (let i = Math.max(from, 0); i < to; i++) {
        const v = valueAt(i);
        if (v !== undefined && !(v > 0)) { applied = "linear"; refused = LOG_REFUSED; break; }
      }
    }
  }
  const held = sources.get(chart.id) ?? new Map<string, { id: string; valueAt: ValueAt }>();
  const mine = [...held].find(([, s]) => s.id === id)?.[0];
  if (mine !== undefined) held.delete(mine);
  let name = scaleAxisName(applied);
  if (applied === "percent") {
    name = mine ?? PCT_NAMES.find((n) => !held.has(n)) ?? PCT_AXIS;
    if (valueAt) held.set(name, { id, valueAt });
  }
  if (held.size > 0) sources.set(chart.id, held);
  else sources.delete(chart.id);
  // An override turns the axis's autoscale back on (undoing a drag) and relays the chart: write only a new template.
  if (chart.getYAxes({ paneId, id })[0]?.name === name) return refused ? { applied, refused } : { applied };
  // The side goes with the name: an axis given a new template is rebuilt, and without it a left axis lands on the right.
  chart.overrideYAxis({ paneId, id, name, ...(position ? { position } : {}) });
  return refused ? { applied, refused } : { applied };
}
