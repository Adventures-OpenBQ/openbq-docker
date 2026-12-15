// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerOverlay, utils, type Chart, type OverlayTemplate } from "klinecharts";
import { contrastInk } from "../createChartTheme";

export const ART_AXIS_LABEL_NAME = "ART_AXIS_LABEL";

type Values = ReadonlyMap<number, number | null | undefined>;
const finite = (v: number | null | undefined): v is number => typeof v === "number" && Number.isFinite(v);

// time pushed: the value AT that timestamp, null (label hidden) where the series has none -- a warm-up gap,
// not its last value. No time: the series' last non-null point, as the library's resting label showed.
export function labelValue(values: Values, time: number | null, dataList: ReadonlyArray<{ timestamp: number }>): number | null {
  if (time !== null) { const v = values.get(time); return finite(v) ? v : null; }
  for (let i = dataList.length - 1; i >= 0; i--) { const v = values.get(dataList[i]!.timestamp); if (finite(v)) return v; }
  return null;
}

export interface AxisLabelBox { x: number; y: number; w: number; h: number; text: string }

// Right-aligned box centred on the value's row, clamped into the pane; null when the value is off the pane.
export function axisLabelBox(a: { y: number; text: string; paneWidth: number; paneHeight: number; textWidth: number; fontSize: number }): AxisLabelBox | null {
  if (!Number.isFinite(a.y) || a.y < 0 || a.y > a.paneHeight) return null;
  const [w, h] = [Math.ceil(a.textWidth) + 8, a.fontSize + 6];
  return { x: a.paneWidth - w, y: Math.min(Math.max(a.y - h / 2, 0), Math.max(a.paneHeight - h, 0)), w, h, text: a.text };
}

// Centres of the visible labels pushed apart so no two boxes overlap, kept inside [h/2, paneHeight - h/2];
// results in the order given. The library places overlay figures independently, so the stack is ours.
export function stackLabels(centres: readonly number[], h: number, paneHeight: number): number[] {
  const order = centres.map((_, i) => i).sort((a, b) => centres[a]! - centres[b]!);
  const [lo, hi] = [h / 2, Math.max(paneHeight - h / 2, h / 2)];
  const placed = order.map((i) => centres[i]!);
  placed.forEach((c, k) => { placed[k] = Math.max(c, k ? placed[k - 1]! + h : lo); });
  for (let k = placed.length - 1; k >= 0; k--) placed[k] = Math.min(placed[k]!, k < placed.length - 1 ? placed[k + 1]! - h : hi);
  const out = new Array<number>(centres.length);
  order.forEach((i, k) => { out[i] = placed[k]!; });
  return out;
}

interface LabelState { id: string; group: string; values: Values; time: number | null; formatter: (value: number) => string; shown: number | null; refresh?: () => void }
const states = new Map<string, LabelState>(); // by overlay id (extendData); klinecharts deep-clones extendData
const groups = new Map<string, Set<LabelState>>(); // by chart|pane: the labels that stack together
let nextId = 0;

const colorStyles = (color: string) => ({
  rect: { style: "fill", color, borderSize: 0 },
  text: { style: "fill", color: contrastInk(color), backgroundColor: "transparent", borderSize: 0, paddingLeft: 0, paddingRight: 0, paddingTop: 0, paddingBottom: 0 },
});

// A locked overlay whose only figure is on the Y-axis strip: the value tag. The point carries the value
// (its row); the time is never used, so the label is not tied to a bar.
export const ART_AXIS_LABEL: OverlayTemplate<string> = {
  name: ART_AXIS_LABEL_NAME,
  totalStep: 1,
  lock: true,
  needDefaultPointFigure: false,
  needDefaultXAxisFigure: false,
  needDefaultYAxisFigure: false,
  createPointFigures: null,
  createXAxisFigures: null,
  createYAxisFigures: ({ chart, overlay, bounding, yAxis }) => {
    const own = states.get(overlay.extendData);
    if (!own || !yAxis || overlay.points[0]?.value === undefined) return [];
    const t = chart.getStyles().yAxis.tickText;
    const h = t.size + 6;
    const mine = overlay.points[0].value;
    // every shown label of the pane, to stack them; ys are this pane's own pixel rows
    const peers = [...(groups.get(own.group) ?? [])].filter((s) => s.shown !== null);
    const rows = peers.filter((s) => { const y = yAxis.convertToPixel(s.shown!); return y >= 0 && y <= bounding.height; });
    const stacked = stackLabels(rows.map((s) => yAxis.convertToPixel(s.shown!)), h, bounding.height);
    const at = rows.indexOf(own);
    const text = own.formatter(mine);
    const box = at >= 0 && text && axisLabelBox({
      y: stacked[at]!, text, paneWidth: bounding.width, paneHeight: bounding.height,
      textWidth: utils.calcTextWidth(text, t.size, t.weight, t.family), fontSize: t.size,
    });
    if (!box) return [];
    const x = yAxis.isFromZero() ? 0 : box.x; // the strip is on the left when the axis is "from zero"
    return [
      { type: "rect", attrs: { x, y: box.y, width: box.w, height: box.h }, ignoreEvent: true },
      { type: "text", attrs: { x: x + 4, y: box.y + box.h / 2, text: box.text, align: "left", baseline: "middle" }, styles: { size: t.size, family: t.family, weight: t.weight }, ignoreEvent: true },
    ];
  },
};

/**
 * Reads every tag of a chart again. A tag shows its series' value at the chart's newest bar, and is handed its values
 * before the chart is handed a new bar: without this the tag of a trade that opens a bar waited for the trade after.
 */
export function refreshAxisLabels(chartId: string): void {
  for (const [group, set] of groups) {
    if (!group.startsWith(`${chartId}|`)) continue;
    for (const state of set) state.refresh?.();
  }
}

export function registerAxisLabel(): void {
  registerOverlay(ART_AXIS_LABEL);
}

// One study output's value tag on the pane's Y-axis strip, in its colour. The renderer hands over the
// output's per-timestamp values (setValues, by reference) and pushes the crosshair time (setTime). Callers
// skip this entirely for a study with axisValue === false. Updates go through overrideOverlay, which
// redraws only the overlay layer (no relayout, no axis tick rebuild), and only when the shown value changes.
export function priceAxisLabel(
  chart: Chart, paneId: string, color: string, formatter: (value: number) => string,
): {
  setValues: (values: Values) => void;
  setTime: (time: number | null) => void;
  setColor: (color: string) => void;
  detach: () => void;
} {
  const id = `art_axis_label_${++nextId}`;
  const group = `${chart.id}|${paneId}`;
  const state: LabelState = { id, group, values: new Map(), time: null, formatter, shown: null };
  states.set(id, state);
  let set = groups.get(group);
  if (!set) groups.set(group, (set = new Set()));
  set.add(state);
  chart.createOverlay({ id, name: ART_AXIS_LABEL_NAME, paneId, points: [{ value: 0 }], visible: false, lock: true, extendData: id, styles: colorStyles(color) } as never);
  const refresh = () => {
    const v = labelValue(state.values, state.time, chart.getDataList());
    if (v === state.shown) return;
    state.shown = v;
    chart.overrideOverlay(v === null ? { id, visible: false } : { id, visible: true, points: [{ value: v }] });
  };
  state.refresh = refresh;
  return {
    setValues: (values) => { state.values = values; refresh(); },
    setTime: (time) => { state.time = time; refresh(); },
    setColor: (c) => { if (c === color) return; color = c; chart.overrideOverlay({ id, styles: colorStyles(c) } as never); },
    detach: () => {
      states.delete(id);
      groups.get(group)?.delete(state);
      if (!groups.get(group)?.size) groups.delete(group);
      chart.removeOverlay({ id });
    },
  };
}
