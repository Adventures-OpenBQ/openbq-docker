// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/**
 * The glue between one chart per panel (v12.4.0, spec: panels and series).
 * A panel is its own KLineChart, so the shared time axis and crosshair are
 * this module's job -- scroll, zoom and crosshair are `linkCharts` (kline/sync.ts),
 * which this wires to each panel's own crosshair value -- plus the `ymin`/`ymax`
 * links, which let a panel borrow another panel's y-range.
 *
 * The parts that decide anything (the link resolution in dependency order,
 * the sub-window clamp) are plain functions over numbers, testable without
 * React or a canvas. `PanelHost` owns the lifecycle that calls them.
 */
import { linkCharts, type Chart } from "./kline";
import type { PanelDef } from "./panels";

/** Which of a panel's two price scales a series is on. */
export type Side = "left" | "right";

/**
 * A price range, in AutoscaleInfo's own field names. `PanelHost` converts
 * at the chart boundary: KLineChart reports and takes `{ from, to }`.
 */
export type Range = { minValue: number; maxValue: number };

/** A panel's own crosshair value at a bar's timestamp (null: it has none there). */
export type CrosshairValue = (timestamp: number) => number | null;

/**
 * One time axis and one crosshair across every panel: the chart under the
 * pointer (`leaderOf`) leads, the others follow. A follower's crosshair is
 * placed by the hovered bar's timestamp, and its horizontal line sits on the
 * value `valueFor(i)` gives for that bar -- the same per-panel choice the
 * old `syncCrosshair` made -- or shows the vertical line alone when a panel
 * has none. Returns the unsubscribe.
 */
export function syncPanels(
  charts: Chart[],
  leaderOf: () => Chart | null,
  valueFor: (index: number) => CrosshairValue | null,
): () => void {
  return linkCharts(charts, leaderOf, (chart, timestamp) => valueFor(charts.indexOf(chart))?.(timestamp) ?? null);
}

/**
 * What each panel's y-axis should be forced to, walked in `scaleOrder`'s
 * `order` so a panel that borrows another's range is resolved only after
 * that one is -- a chain `P3 -> P2 -> P1` then sees P2's RESOLVED range,
 * not its raw one.
 *
 * `own` is each panel's current range, which `PanelHost` reads straight off
 * the scale (`priceScale(side).getVisibleRange()`, already unioned across
 * every series on it). A panel is mapped to `null` when it should just
 * autoscale, and a panel absent from `order` (one on a reference cycle, or
 * downstream of one) is absent from the result for the same reason -- the
 * caller autoscales anything it does not find here.
 *
 * An `ymin`/`ymax` that is a plain number is a fixed bound on that side; a
 * `P<n>` borrows that edge of the referenced panel; an unset side keeps
 * the panel's own autoscaled edge. A pair that comes out inverted or
 * incomplete (a bound whose reference has no range yet) autoscales rather
 * than drawing something impossible.
 */
export function applyYLinks(
  panels: PanelDef[],
  order: number[],
  own: ReadonlyMap<number, Range | null>,
): Map<number, Range | null> {
  const resolved = new Map<number, Range | null>();
  // A referenced panel's EFFECTIVE range: what it was forced to if it was
  // forced, and otherwise its own autoscaled range (a `null` in `resolved`
  // means "this panel autoscales", not "this panel has no range").
  const effective = (n: number): Range | null => resolved.get(n) ?? own.get(n) ?? null;

  for (const n of order) {
    const panel = panels[n - 1];
    if (panel === undefined) continue;
    if (panel.ymin === undefined && panel.ymax === undefined) { resolved.set(n, null); continue; }
    const base = own.get(n) ?? null;
    const edge = (value: number | { ref: number } | undefined, which: "minValue" | "maxValue"): number | undefined => {
      if (typeof value === "number") return value;
      if (value === undefined) return base === null ? undefined : base[which];
      const source = effective(value.ref);
      return source === null ? undefined : source[which];
    };
    const min = edge(panel.ymin, "minValue");
    const max = edge(panel.ymax, "maxValue");
    resolved.set(n, min === undefined || max === undefined || min >= max ? null : { minValue: min, maxValue: max });
  }
  return resolved;
}

/**
 * A panel's visible time range pulled back inside its `xs`/`xe` bounds --
 * `null` when it is already inside, so the caller only writes when the
 * user has actually scrolled out of the subset. A clamp that would collapse
 * the range (bounds crossing, or a view entirely past one edge) is refused
 * the same way: better a range outside the subset than an empty chart.
 */
export function clampRange(
  range: { from: number; to: number },
  bounds: { from: number | null; to: number | null },
): { from: number; to: number } | null {
  const from = bounds.from === null ? range.from : Math.max(range.from, bounds.from);
  const to = bounds.to === null ? range.to : Math.min(range.to, bounds.to);
  if (from === range.from && to === range.to) return null;
  return from < to ? { from, to } : null;
}
