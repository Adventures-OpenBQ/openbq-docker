// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Chart } from "klinecharts";
import { CANDLE_PANE_ID } from "./candles";

// Bar width (px) at which `barCount` whole bars exactly span `paneWidthPx`.
export const barSpaceFor = (paneWidthPx: number, barCount: number): number => paneWidthPx / Math.max(1, barCount);

// Fits bars firstBarIndex..lastBarIndex (inclusive) edge to edge in the plot: the first bar's left edge on the
// plot's left edge, the last bar's right edge on the plot's right edge. The plot width is the candle pane's
// "main" bounding width, the width KLineChart itself uses as the bar axis (pane width minus y-axis widths).
// Before the first layout that width is 0 (or the pane is missing): nothing is done, nothing throws; the
// renderer must call this again once the chart has been laid out (first resize/draw).
// setBarSpace ignores widths outside barSpaceLimit, so the limit is widened first to bracket the needed width
// (a permanent side effect: the chart's interactive zoom limits keep the widened range).
export function setDateWindow(chart: Chart, firstBarIndex: number, lastBarIndex: number): void {
  const width = chart.getSize(CANDLE_PANE_ID, "main")?.width ?? 0;
  if (!(width > 0)) return;
  const bs = barSpaceFor(width, lastBarIndex - firstBarIndex + 1);
  const { min, max } = chart.getLayoutOptions().barSpaceLimit;
  if (bs < min || bs > max) chart.setLayoutOptions({ barSpaceLimit: { min: Math.min(min, bs), max: Math.max(max, bs) } });
  chart.setBarSpace(bs);
  // scrollToDataIndex(i) leaves bar i's right edge on the plot's right edge, so it must follow setBarSpace.
  chart.scrollToDataIndex(lastBarIndex);
}
