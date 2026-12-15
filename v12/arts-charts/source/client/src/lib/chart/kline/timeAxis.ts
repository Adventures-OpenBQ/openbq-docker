// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, registerXAxis, utils, type Chart, type IndicatorTemplate, type XAxisTemplate } from "klinecharts";
import { formatClock } from "../formats";
import { computeTicks, keptResult, localPartsFn, type LocalParts, type TimeAxisResult } from "./axisTicks";

export const ART_TIME_AXIS = "art_time";
export const ART_TIME_BOUNDS = "ART_TIME_BOUNDS";

// KLineChart 10.1.1 hands createTicks no chart, so the rule is bound per chart through overrideXAxis;
// the registered template is only the named stock fallback.
export const ART_TIME_AXIS_TEMPLATE: XAxisTemplate = { name: ART_TIME_AXIS, createTicks: ({ defaultTicks }) => defaultTicks };

const intervals = new Map<string, number>();
const kept = new Map<string, ReturnType<typeof keptResult<TimeAxisResult>>>();
const partsByZone = new Map<string, (ts: number) => LocalParts>();
const partsFor = (zone: string) => {
  let f = partsByZone.get(zone);
  if (!f) partsByZone.set(zone, (f = localPartsFn(zone)));
  return f;
};

const calendars = new Map<string, { zone: string; at: number[]; parts: LocalParts[] }>();

const widthsByFont = new Map<string, Map<string, number>>();
const widthsFor = (font: string) => {
  let m = widthsByFont.get(font);
  if (!m) widthsByFont.set(font, (m = new Map()));
  return m;
};

// A bar's x straight off the chart's store where it is there: the public convertToPixel finds the pane and the axis
// and makes two objects on every call, and a pan asks for every bar in view on every chart on every frame.
function barX(chart: Chart): (i: number) => number {
  // shortcut: private field of the pinned klinecharts 10.1.1 (as viewOffset in candles.ts); the public route stands in on any other build.
  const store = (chart as unknown as { _chartStore?: { dataIndexToCoordinate?: (i: number) => number } })._chartStore;
  if (typeof store?.dataIndexToCoordinate === "function") return (i) => store.dataIndexToCoordinate!(i);
  return (i) => (chart.convertToPixel({ dataIndex: i }) as { x: number }).x;
}

// Bar interval unknown to the chart: the smallest gap between neighbouring visible bars stands in.
function intervalOf(chart: Chart, lo: number, hi: number): number {
  const known = intervals.get(chart.id);
  if (known) return known;
  const dl = chart.getDataList();
  let gap = Infinity;
  for (let i = Math.max(lo, 1); i < Math.min(hi, dl.length); i++) gap = Math.min(gap, dl[i]!.timestamp - dl[i - 1]!.timestamp);
  return Number.isFinite(gap) && gap > 0 ? gap / 1000 : 86400;
}

// The axis and each pane's boundary lines ask for the same view on one repaint, and a live tick that moves no bar
// asks again: the result is kept per chart until the bars in view, their place or the text's look change.
function compute(chart: Chart, width: number, xAt: (i: number) => number, realFrom: number, realTo: number): TimeAxisResult {
  const dl = chart.getDataList();
  const zone = chart.getTimezone();
  const t = chart.getStyles().xAxis.tickText;
  const from = Math.floor(realFrom), to = Math.ceil(realTo) + 1;
  const lo = Math.max(from, 0), hi = Math.min(to, dl.length) - 1;
  const intervalSec = intervalOf(chart, from, to);
  let keep = kept.get(chart.id);
  if (!keep) kept.set(chart.id, (keep = keptResult<TimeAxisResult>()));
  return keep(
    [dl.length, dl[0]?.timestamp, dl[lo]?.timestamp, dl[hi]?.timestamp, dl[dl.length - 1]?.timestamp, from, to, width,
      xAt(lo), xAt(hi), intervalSec, zone, t.size, t.weight, t.family],
    () => {
      const parts = partsFor(zone);
      // The rule asks for a bar's x once per label step it tries, and for the width of the same few clock texts on
      // every view a pan passes through: each x and each bar's calendar parts are read once a view, each text measured once a font.
      const xs: number[] = [];
      const base = from - 2;
      // A bar's calendar parts by its place in the list, kept across views and checked against the bar's time: the
      // shared per-zone memo is a hash lookup, and a pan asks for every bar in view on every chart on every frame.
      let cal = calendars.get(chart.id);
      if (!cal || cal.zone !== zone) calendars.set(chart.id, (cal = { zone, at: [], parts: [] }));
      const { at: calAt, parts: calParts } = cal;
      if (calAt.length > dl.length) calAt.length = calParts.length = dl.length;
      const widths = widthsFor(`${t.weight} ${t.size} ${t.family}`);
      return computeTicks({
        count: dl.length, timestampAt: (i) => dl[i]!.timestamp,
        partsAt: (i) => {
          const ts = dl[i]!.timestamp;
          if (calAt[i] === ts) return calParts[i]!;
          calAt[i] = ts;
          return (calParts[i] = parts(ts));
        },
        intervalSec, from, to, width,
        xAt: (i) => {
          const k = i - base;
          if (k < 0) return xAt(i);
          let x = xs[k];
          if (x === undefined) xs[k] = x = xAt(i);
          return x;
        },
        textWidth: (s) => {
          let w = widths.get(s);
          if (w === undefined) {
            if (widths.size > 5000) widths.clear();
            widths.set(s, (w = utils.calcTextWidth(s, t.size, t.weight, t.family)));
          }
          return w;
        },
      });
    },
  );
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
  const createTicks: NonNullable<XAxisTemplate["createTicks"]> = ({ range, bounding }) =>
    compute(chart, bounding.width, barX(chart), range.realFrom, range.realTo).ticks;
  // Read by the patched library: every tick is built here, so it does not build its own first (a calendar reading
  // for every bar on and past the screen whenever a bar is added, 2 ms a chart). An unpatched library ignores it.
  (createTicks as { ownTicks?: boolean }).ownTicks = true;
  chart.overrideXAxis({ name: ART_TIME_AXIS, createTicks });
}

// Adds the boundary-line indicator to a pane; dates = true only in the pane that carries the time axis.
export function addTimeBounds(chart: Chart, paneId: string, dates: boolean): void {
  if (chart.getIndicators({ name: ART_TIME_BOUNDS, paneId }).length) chart.overrideIndicator({ name: ART_TIME_BOUNDS, paneId, extendData: { dates } });
  else chart.createIndicator({ name: ART_TIME_BOUNDS, paneId, extendData: { dates } }, true);
}

export function releaseTimeAxis(chart: Chart): void {
  intervals.delete(chart.id);
  kept.delete(chart.id);
  calendars.delete(chart.id);
}
