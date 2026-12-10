// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { registerIndicator, type Chart, type IndicatorTemplate } from "klinecharts";
import { paneHost } from "./paneHost";

export const ART_GUIDE_LINES_NAME = "ART_GUIDE_LINES";

// A value outside the pane's current scale is dropped (not clamped): the renderer must make the pane's range
// include its guides (RSI 30/70, MACD 0), e.g. by feeding them to the pane's scale, or they will not show.
// Pixel rows (on a half pixel, for a crisp 1px line) of the values that fall inside the pane.
export function guideYs(values: readonly number[], yOf: (v: number) => number, height: number): number[] {
  const out: number[] = [];
  for (const v of values) {
    const y = yOf(v);
    if (Number.isFinite(y) && y >= 0 && y <= height) out.push(Math.round(y) + 0.5);
  }
  return out;
}

interface GuideState { values: readonly number[]; color: string }
const host = paneHost<GuideState>(ART_GUIDE_LINES_NAME);

export const ART_GUIDE_LINES: IndicatorTemplate<unknown, unknown, string> = {
  name: ART_GUIDE_LINES_NAME,
  shortName: "",
  series: "normal",
  zLevel: -1,
  figures: [],
  calc: () => [],
  draw: ({ ctx, indicator, bounding, yAxis }) => {
    const guides = host.states(indicator.extendData);
    if (!guides) return true;
    for (const g of guides) {
      const ys = guideYs(g.values, (v) => yAxis.convertToPixel(v), bounding.height);
      if (!ys.length) continue;
      ctx.strokeStyle = g.color;
      ctx.lineWidth = 1;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      for (const y of ys) { ctx.moveTo(0, y); ctx.lineTo(bounding.width, y); }
      ctx.stroke();
      ctx.setLineDash([]);
    }
    return true;
  },
};

export function registerGuideLines(): void {
  registerIndicator(ART_GUIDE_LINES);
}

// Horizontal reference lines (RSI 30/70, MACD 0) on a y axis of a pane (absent: the pane's default). set() replaces them.
export function guideLines(chart: Chart, paneId: string, values: readonly number[], color: string, yAxisId?: string): {
  set: (values: readonly number[]) => void;
  setColor: (color: string) => void;
  detach: () => void;
} {
  const state: GuideState = { values: [...values], color };
  const remove = host.add(chart, paneId, state, yAxisId);
  return {
    // Only a change repaints: the study pass re-applies both on every frame, and a resize relays the chart.
    set: (next) => {
      if (next.length === state.values.length && next.every((v, i) => v === state.values[i])) return;
      state.values = [...next];
      chart.resize();
    },
    setColor: (c) => { if (c === state.color) return; state.color = c; chart.resize(); },
    detach: () => { state.values = []; remove(); },
  };
}
