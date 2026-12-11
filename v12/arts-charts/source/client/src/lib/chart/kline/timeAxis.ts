// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, registerXAxis, utils, type Chart, type IndicatorTemplate, type XAxisTemplate } from "klinecharts";
import { formatClock } from "../formats";
import { computeTicks, localPartsFn, type LocalParts, type TimeAxisResult } from "./axisTicks";

export const ART_TIME_AXIS = "art_time";
export const ART_TIME_BOUNDS = "ART_TIME_BOUNDS";

// KLineChart 10.1.1 hands createTicks no chart, so the rule is bound per chart through overrideXAxis;
// the registered template is only the named stock fallback.
export const ART_TIME_AXIS_TEMPLATE: XAxisTemplate = { name: ART_TIME_AXIS, createTicks: ({ defaultTicks }) => defaultTicks };

const intervals = new Map<string, number>();
const partsByZone = new Map<string, (ts: number) => LocalParts>();
const partsFor = (zone: string) => {
  let f = partsByZone.get(zone);
  if (!f) partsByZone.set(zone, (f = localPartsFn(zone)));
  return f;
};

// Bar interval unknown to the chart: the smallest gap between neighbouring visible bars stands in.
function intervalOf(chart: Chart, lo: number, hi: number): number {
  const known = intervals.get(chart.id);
  if (known) return known;
  const dl = chart.getDataList();
  let gap = Infinity;
  for (let i = Math.max(lo, 1); i < Math.min(hi, dl.length); i++) gap = Math.min(gap, dl[i]!.timestamp - dl[i - 1]!.timestamp);
  return Number.isFinite(gap) && gap > 0 ? gap / 1000 : 86400;
}

function compute(chart: Chart, width: number, xAt: (i: number) => number, realFrom: number, realTo: number): TimeAxisResult {
  const dl = chart.getDataList();
  const parts = partsFor(chart.getTimezone());
  const t = chart.getStyles().xAxis.tickText;
  const from = Math.floor(realFrom), to = Math.ceil(realTo) + 1;
  return computeTicks({
    count: dl.length, timestampAt: (i) => dl[i]!.timestamp, partsAt: (i) => parts(dl[i]!.timestamp),
    intervalSec: intervalOf(chart, from, to), from, to, width, xAt,
    textWidth: (s) => utils.calcTextWidth(s, t.size, t.weight, t.family),
  });
}

// Boundary lines replace the vertical gridlines, in every pane that carries this indicator; the in-plot
// date beside each day line is drawn only where extendData.dates is set (the pane with the time axis).
export const ART_TIME_BOUNDS_INDICATOR: IndicatorTemplate<unknown, unknown, { dates: boolean }> = {
  name: ART_TIME_BOUNDS,
  shortName: "",
  series: "normal",
  zLevel: -1,
  figures: [],
  calc: () => [],
  draw: ({ ctx, chart, bounding, xAxis, indicator }) => {
    const { realFrom, realTo } = chart.getVisibleRange();
    const r = compute(chart, bounding.width, (i) => xAxis.convertToPixel(i), realFrom, realTo);
    const g = chart.getStyles().grid.vertical;
    ctx.strokeStyle = g.color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (const b of r.bounds) { const x = Math.round(b) + 0.5; ctx.moveTo(x, 0); ctx.lineTo(x, bounding.height); }
    ctx.stroke();
    if (indicator.extendData?.dates && r.dates.length) {
      const t = chart.getStyles().xAxis.tickText;
      ctx.font = `${t.weight} ${t.size}px ${t.family}`;
      ctx.fillStyle = t.color;
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      r.bounds.forEach((b, k) => ctx.fillText(r.dates[k]!, Math.round(b) + 5, 3));
    }
    return true;
  },
};

export function registerTimeAxis(): void {
  registerXAxis(ART_TIME_AXIS_TEMPLATE);
  registerIndicator(ART_TIME_BOUNDS_INDICATOR);
}

// Binds the rule to one chart. intervalSec is the card's bar interval; call again when it changes.
export function attachTimeAxis(chart: Chart, intervalSec: number): void {
  intervals.set(chart.id, intervalSec);
  chart.setStyles({ grid: { vertical: { show: false } } });
  // The library picks the crosshair's time text from the period (always "day" here); the bar interval picks it instead.
  chart.setFormatter({
    formatDate: ({ dateTimeFormat, timestamp, template, type }) => type === "crosshair"
      ? formatClock(timestamp / 1000, intervalSec, dateTimeFormat.resolvedOptions().timeZone)
      : utils.formatDate(dateTimeFormat, timestamp, template),
  });
  chart.overrideXAxis({
    name: ART_TIME_AXIS,
    createTicks: ({ range, bounding }) =>
      compute(chart, bounding.width, (i) => (chart.convertToPixel({ dataIndex: i }) as { x: number }).x, range.realFrom, range.realTo).ticks,
  });
}

// Adds the boundary-line indicator to a pane; dates = true only in the pane that carries the time axis.
export function addTimeBounds(chart: Chart, paneId: string, dates: boolean): void {
  if (chart.getIndicators({ name: ART_TIME_BOUNDS, paneId }).length) chart.overrideIndicator({ name: ART_TIME_BOUNDS, paneId, extendData: { dates } });
  else chart.createIndicator({ name: ART_TIME_BOUNDS, paneId, extendData: { dates } }, true);
}

export function releaseTimeAxis(chart: Chart): void {
  intervals.delete(chart.id);
}
