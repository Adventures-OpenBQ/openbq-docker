// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// The crosshair's value label, worded as the axis tag beside it is.
//
// KLineChart words that label itself: four decimals for any indicator pane, no abbreviation ("346.1923",
// "4,151,509.3"). The patched library asks through a global (CROSSHAIR_TEXT) for the pane's own (right) axis; with
// no answer, and in an unpatched library, it words the label as before.
import { ART_PCT_AXES } from "./scales";

export const CROSSHAIR_TEXT = Symbol.for("arts-charts.crosshairText");

const formats = new Map<string, (value: number) => string>();
/** A chart's format, by chart id; null takes it away (the chart is going, or draws nothing). */
export function setCrosshairText(chartId: string, format: ((value: number) => string) | null): void {
  if (format === null) formats.delete(chartId);
  else formats.set(chartId, format);
}

// A percent axis hands over a percent, which the price's format would word as a price: its own text stands.
const answer = (chartId: string, axisName: string, value: number): string | undefined =>
  ART_PCT_AXES.some((axis) => axis.name === axisName) ? undefined : formats.get(chartId)?.(value);

/** Turns it on, for every chart on the page. */
export function registerCrosshairText(): void { (globalThis as Record<symbol, unknown>)[CROSSHAIR_TEXT] = answer; }
