// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ART_PANE_ID, applyScale, collapseBuiltInPrice, disposeKline, initKline, registerArtsKline, releaseCandleData,
  releaseScaleSource, releaseTimeAxis, setDateWindow,
  type Chart, type DeepPartial, type ScaleMode, type Styles, type ValueAt, type YAxis,
} from "../../../lib/chart/kline";
import type { ChartTheme } from "../../../lib/chart/createChartTheme";
import { TIME_AXIS_PX, encodePanels, fitPanels, panelRect, type PanelDef } from "../../../lib/chart/panels";
import { axisPlans, labelFormatter, newLabelSearch, stepLabelSearch, type AxisPlan, type LabelSearch } from "../../../lib/chart/axisAlign";
import { watermarkStyle } from "../../../lib/chart/watermark";
import { logOnce } from "../../../lib/logger";
import {
  applyYLinks, clampRange, syncPanels, type CrosshairValue, type Range, type Side,
} from "../../../lib/chart/panelSync";

/**
 * The panel host (v12.4.0, spec: panels and series). A card's chart is not
 * ONE KLineChart with stacked panes: it is one instance per panel, each
 * absolutely positioned by percentages of the card body, sharing a time axis
 * and a crosshair through `panelSync` (kline/sync.ts `linkCharts`). This
 * component owns exactly that -- the divs, the instances, the sync, the
 * `xs`/`xe` sub-windows and the `ymin`/`ymax` links. It draws no series of
 * its own: the renderer receives the live handles through `onReady` and
 * attaches everything a card shows to them.
 */

const SIDES: Side[] = ["left", "right"];

/** The id of the left price axis the host adds (the pane's own axis is the right one). */
export const LEFT_AXIS = "art_left";

/** A price axis as the library holds it: `position` and `id` exist at run time but not in its typings. */
type PriceAxis = YAxis & { id: string; position?: Side };

/** The panel's price axis on `side`, or null when it has none (or the pane does not exist yet). */
function axisOf(chart: Chart, side: Side): PriceAxis | null {
  const axes = chart.getYAxes({ paneId: ART_PANE_ID }) as PriceAxis[];
  return axes.find((axis) => (axis.position ?? "right") === side) ?? null;
}

let measurer: CanvasRenderingContext2D | null | undefined;
const textWidth = (text: string, font: string): number => {
  if (measurer === undefined) measurer = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d") ?? null;
  if (measurer === null) return text.length * 7; // no canvas (jsdom): a rough figure, never used in a browser
  measurer.font = font;
  return measurer.measureText(text).width;
};

/**
 * The width the labels of a price axis need, or null while the pane has no axis at all (not created
 * yet). A side with no axis needs 0. KLineChart's own width is a fixed `yAxis.size` once the host
 * sets one, so this measures the tick texts the way the library does (text + tick line + margins).
 */
export function axisWidth(chart: Chart, side: Side): number | null {
  if (chart.getYAxes({ paneId: ART_PANE_ID }).length === 0) return null;
  const axis = axisOf(chart, side);
  if (axis === null) return 0;
  const { axisLine, tickLine, tickText } = chart.getStyles().yAxis;
  const font = `${tickText.weight} ${tickText.size}px ${tickText.family}`;
  const widest = Math.max(0, ...axis.getTicks().map((tick) => textWidth(tick.text, font)));
  return Math.ceil(widest + (axisLine.show ? axisLine.size : 0) + (tickLine.show ? tickLine.length : 0) + tickText.marginStart + tickText.marginEnd);
}

/** Which of a panel's two price scales carry a series. */
export type PanelSides = { left: boolean; right: boolean };

/** What a panel gets when the caller named no sides for it: the right axis alone. */
const RIGHT_ONLY: PanelSides = { left: false, right: true };

/**
 * `usedSides` padded to the panels it describes. The two arrays come from
 * the same render and should always agree, but a caller whose series list
 * and panel text disagree for one commit must get a documented answer
 * rather than a missing axis from a `??` buried at each read: a panel
 * nobody described carries the right scale, the one every chart has.
 */
export function normaliseSides(usedSides: PanelSides[], count: number): PanelSides[] {
  return Array.from({ length: count }, (_unused, i) => usedSides[i] ?? RIGHT_ONLY);
}

/** What the renderer gets for each panel, in panel order. */
export type PanelApi = {
  /** 1-based, as `P<n>` and a series' `panel` field count. */
  index: number;
  chart: Chart;
  def: PanelDef;
  /** This panel's own value at a bar, which a follower crosshair's horizontal line sits on; `null` leaves the vertical line alone. */
  setCrosshairSeries: (valueAt: CrosshairValue | null) => void;
  /**
   * This panel's pixel rect inside the card body, read off the LIVE DOM.
   *
   * Read rather than recomputed from `PanelDef` + the measured body: the div
   * is the thing actually on screen, so a rect taken from it cannot disagree
   * with what the user is looking at, and it needs neither the body size nor
   * the current defs plumbed through a closure that would go stale.
   *
   * Null before layout, and null in jsdom -- `getBoundingClientRect` is all
   * zeroes there, which `composeLayout` discards anyway.
   */
  rect: () => { x: number; y: number; w: number; h: number } | null;
  /** Re-apply this panel's `xs`/`xe` sub-window -- call it once the bars are in. */
  applyWindow: () => void;
  /**
   * Re-impose EVERY panel's `ymin`/`ymax` link, reading each referenced
   * panel's price scale as it stands. The host runs this itself after every
   * shared range change; the renderer calls it after a pass that changed
   * what a scale would autoscale to (a data change, a series added or
   * removed). Idempotent and host-wide: calling it on one handle is calling
   * it for the card.
   */
  applyLinks: () => void;
  /**
   * Re-apply every panel's scale (log / percent / linear, from `scaleFor`) -- call it once the bars
   * are in and whenever they change (a value at or below zero arriving after log was applied would
   * otherwise give NaN). Host-wide, like `applyLinks`. Returns what each applied, with the library's
   * reason when a log scale was refused.
   */
  applyScales: () => { panel: number; side: Side; applied: ScaleMode; refused?: string }[];
  /** The id of this panel's price axis on a side (for the renderer's `applyScale`/indicator calls), or null while it has none. */
  axisId: (side: Side) => string | null;
  /**
   * How a side's tick labels are written when its series have a unit of their own (a percent for performance, K/M for
   * volume); null leaves the host's own label fit. A log or percent SCALE writes its own text and ignores this.
   */
  tickFormat: (side: Side, format: ((value: number) => string) | null) => void;
};

export type PanelHostProps = {
  panels: PanelDef[];
  /** Per panel, in panel order: which price scales any series actually uses. */
  usedSides: PanelSides[];
  theme: ChartTheme;
  /** `klineStyles(tokens)`: the library's own colours and fonts; a change is carried onto the live charts. */
  styles?: DeepPartial<Styles>;
  /** The theme's mode, which is what a flip changes: every chart is rebuilt on it. */
  mode: "light" | "dark";
  /** `scaleOrder(panels).order`: a panel absent from it autoscales (it is on a cycle, or downstream of one). */
  order: number[];
  /** The loaded window, the fallback for an `xs`/`xe` that resolves to nothing. */
  window: { start: number | null; end: number | null };
  /** An `xs`/`xe` date expression to unix seconds, or null when it names nothing. */
  resolve: (expr: string) => number | null;
  /** A panel's scale on a side (`scaleOf`) and the value of its first series at a bar (log needs it to check, percent for its base); absent: linear. */
  scaleFor?: (panel: number, side: Side) => { mode: ScaleMode; valueAt?: ValueAt };
  onReady: (apis: PanelApi[]) => void;
  onDispose: () => void;
  /** A short card: one time axis under the stack, and a study pane too thin to read is hidden (fitPanels). */
  short?: boolean;
  /** The price drawing's panel index (0-based, pricePanel), the pane fitPanels never hides; undefined: the top pane. */
  mainPanel?: number;
  /** Per panel, whether fitPanels hid it and its plot height in px (axis excluded); called whenever either changes. */
  onFit?: (hidden: boolean[], plots: number[]) => void;
  children?: never;
};

/** The card-wide mark; see `watermarkStyle`. */
function ChartWatermark({ mode, theme }: { mode: "light" | "dark"; theme: ChartTheme }) {
  const { src, opacity, padding } = watermarkStyle(mode, theme);
  return <img className="chart-watermark" src={src} alt="" aria-hidden="true" style={{ opacity, padding }} />;
}

/** First bar at or after `ms`, `data.length` when none. */
function firstAtOrAfter(data: { timestamp: number }[], ms: number): number {
  const at = data.findIndex((bar) => bar.timestamp >= ms);
  return at === -1 ? data.length : at;
}

/** Last bar at or before `ms`, -1 when none. */
function lastAtOrBefore(data: { timestamp: number }[], ms: number): number {
  for (let i = data.length - 1; i >= 0; i -= 1) if (data[i].timestamp <= ms) return i;
  return -1;
}

const VIEW_EVENTS = ["onScroll", "onZoom", "onVisibleRangeChange"] as const;

/** A range forced onto a linear axis. */
const forced = (from: number, to: number) => ({ defaultRange: d }: { defaultRange: object }) =>
  ({ ...d, from, to, range: to - from, realFrom: from, realTo: to, realRange: to - from, displayFrom: from, displayTo: to, displayRange: to - from });

export function PanelHost(props: PanelHostProps) {
  const { panels, usedSides, theme, mode } = props;
  // Every prop the effects below read at CALL time rather than at effect
  // time -- the window, the resolver, the theme, the callbacks. Charts are
  // expensive to rebuild, so only the panel text and the theme mode may
  // trigger one; a new `resolve` identity must not. Written during render,
  // as NoteRenderer's does.
  const latest = useRef(props);
  latest.current = props;

  const root = useRef<HTMLDivElement | null>(null);
  const elements = useRef<(HTMLDivElement | null)[]>([]);
  const charts = useRef<Chart[]>([]);
  /** Index of the panel under the pointer: the chart that leads the sync. */
  const hovered = useRef<number | null>(null);
  /** The view each chart had when the card body last changed WIDTH, to put back after the resize. */
  const carry = useRef<{ from: number; to: number }[] | null>(null);
  const measuredWidth = useRef(0);
  const [body, setBody] = useState<{ w: number; h: number }>({ w: 0, h: 0 });
  // React attaches a ref before it runs the effects of the same commit, so
  // the creation effect below normally finds every panel div waiting for
  // it. `awaiting` is the case where it does not: the effect gives up, and
  // must be brought BACK when the divs arrive -- it has already fired
  // `onDispose`, and a renderer left with no charts and no `onReady` would
  // never draw again. `mounted` is what brings it back.
  const awaiting = useRef(false);
  const [mounted, setMounted] = useState(0);
  const count = panels.length;
  // One stable callback per panel, remade only when the panel COUNT changes:
  // an inline arrow is a new ref on every render, and React would detach and
  // re-attach (and so re-arm this) each time.
  const attach = useMemo(
    () => Array.from({ length: count }, (_unused, i) => (node: HTMLDivElement | null) => {
      elements.current[i] = node;
      if (node !== null && awaiting.current) { awaiting.current = false; setMounted((n) => n + 1); }
    }),
    [count],
  );

  // The panels' canonical text: the charts are rebuilt when the GEOMETRY
  // changes, not when the renderer happens to hand over a new array.
  /** `queueAlign`, reachable from the build closure below (declared after it). */
  const queueAlignRef = useRef<() => void>(() => {});
  /** The `applyWindow`/`applyScales` of the charts as built, for the resize effect. */
  const windowsRef = useRef<() => void>(() => {});
  const key = useMemo(() => encodePanels(panels), [panels]);
  const sides = useMemo(() => normaliseSides(usedSides, count), [usedSides, count]);
  // Where each panel is DRAWN. Only positions and axis visibility follow it; the
  // charts are still one per panel (keyed on `key`), so a hidden pane keeps its
  // series and its place in panelSync, and comes back when the card grows.
  const fit = useMemo(() => fitPanels(panels, body.h, props.short === true, props.mainPanel), [panels, body.h, props.short, props.mainPanel]);
  const fitRef = useRef(fit);
  fitRef.current = fit;
  const fitKey = useMemo(() => `${encodePanels(fit.defs)}#${fit.hidden.join(",")}`, [fit]);
  const plots = fit.defs.map((def) => Math.round((def.height / 100) * body.h - (def.xmargin > 0 ? TIME_AXIS_PX : 0)));
  const fitReport = `${fit.hidden.join(",")}|${plots.join(",")}`;
  useEffect(() => { latest.current.onFit?.(fitRef.current.hidden, plots); }, [fitReport]);
  const sidesKey = useMemo(
    () => sides.map((s) => `${s.left ? "L" : ""}${s.right ? "R" : ""}`).join("|"),
    [sides],
  );

  // One chart per panel, plus everything whose lifetime is exactly this set
  // of charts: the sides a y-link currently holds, the crosshair values and
  // the sub-window bounds. All locals, so nothing can outlive the instances
  // it describes.
  useEffect(() => {
    const { panels: defs, styles: born, onReady } = latest.current;
    const nodes = defs.map((_def, i) => elements.current[i]);
    if (nodes.some((node) => node === null || node === undefined)) { awaiting.current = true; return; }
    registerArtsKline();
    // minBarSpace 0.01 / max 4096 (v12.4.11, ON-16): the default 1-50 px cannot show a month of 1m bars
    // (~20,000) in a 1,200 px card, nor let one bar fill a plot. There is no third-party attribution logo;
    // the `chart-watermark` mark below is the card's own.
    const created = nodes.map((node) => {
      const chart = initKline(node as HTMLDivElement, { styles: born, layout: { barSpaceLimit: { min: 0.01, max: 4096 } } });
      if (chart === null) throw new Error("klinecharts could not start on a panel");
      // klineStyles are in (init) BEFORE the built-in price pane is collapsed.
      collapseBuiltInPrice(chart);
      return chart;
    });
    charts.current = created;
    hovered.current = null;

    const crosshairValues: (CrosshairValue | null)[] = defs.map(() => null);
    // `${panel}:${side}` for every scale a link currently holds. A held
    // scale has a forced range, so this is also the list of scales to hand
    // back when a link goes away.
    const held = new Set<string>();

    /** The sides this panel actually carries a series on, in `SIDES` order. */
    const sidesOf = (i: number): Side[] => {
      const used = normaliseSides(latest.current.usedSides, latest.current.panels.length)[i] ?? RIGHT_ONLY;
      return SIDES.filter((side) => used[side]);
    };

    /**
     * The ONE scale a link reads and writes: a `P<n>` names no side, so it
     * is the panel's right scale -- and a panel that only carries series on
     * the left, its left. The other side is left autoscaling (T5 fix round 1
     * re-review): writing the resolved range to both sides of a panel
     * carrying price right and volume left squashed the volume onto the
     * price's numbers.
     */
    const linkSide = (i: number): Side | null => [...sidesOf(i)].reverse()[0] ?? null;

    /**
     * A panel's y-range as its chart reports it: the library unions every
     * indicator on the axis for us, which is what a `P<n>` reference means by
     * "panel n's min and max". A scale with nothing on it reports nothing.
     */
    const rangeOf = (i: number): Range | null => {
      const chart = created[i];
      const side = linkSide(i);
      const axis = chart === undefined || side === null ? null : axisOf(chart, side);
      if (axis === null) return null;
      const { from, to } = axis.getRange();
      return Number.isFinite(from) && Number.isFinite(to) ? { minValue: from, maxValue: to } : null;
    };

    const linked = (): boolean => latest.current.panels.some((def) => def.ymin !== undefined || def.ymax !== undefined);
    let linking = false;
    const applyLinks = (): void => {
      // Whatever brought us here (new bars, a zoom, a pan) can have changed a label's width.
      queueAlignRef.current();
      if (linking || (held.size === 0 && !linked())) return;
      linking = true;
      try {
        const { panels: current, order } = latest.current;
        // Every held scale goes back to autoscale FIRST, before anything is
        // read: a held scale reports the range it was forced to, so a panel
        // that borrows one edge and keeps its own on the other would freeze
        // at the first value it ever took. Releasing also IS the answer for a
        // link that has gone away (an edited `panels`, or a reference whose
        // panel has no range yet). The library re-lays the axis at once, so
        // the read below is current.
        for (const slot of held) {
          const [n, side] = slot.split(":");
          const chart = created[Number(n) - 1];
          const axis = chart === undefined ? null : axisOf(chart, side as Side);
          if (chart !== undefined && axis !== null) chart.overrideYAxis({ paneId: ART_PANE_ID, id: axis.id, createRange: ({ defaultRange }) => defaultRange });
        }
        held.clear();
        const own = new Map<number, Range | null>(current.map((_def, i) => [i + 1, rangeOf(i)]));
        const next = applyYLinks(current, order, own);
        current.forEach((_def, i) => {
          // A panel missing from `applyYLinks` is one `order` left out -- on a
          // reference cycle or downstream of one -- and autoscales, which the
          // release above already left it doing.
          const range = next.get(i + 1) ?? null;
          const chart = created[i];
          const side = linkSide(i);
          const axis = chart === undefined || side === null ? null : axisOf(chart, side);
          // ponytail: only a linear axis is forced; a log or percent one keeps autoscaling (its
          // real-space range is not the value range). Map the range through the scale when that is wanted.
          if (range === null || chart === undefined || side === null || axis === null || axis.name !== "normal") return;
          chart.overrideYAxis({ paneId: ART_PANE_ID, id: axis.id, createRange: forced(range.minValue, range.maxValue) });
          held.add(`${i + 1}:${side}`);
        });
      } finally {
        linking = false;
      }
    };

    const applyScales = () => {
      const out: { panel: number; side: Side; applied: ScaleMode; refused?: string }[] = [];
      created.forEach((chart, i) => {
        for (const side of SIDES) {
          const axis = axisOf(chart, side);
          if (axis === null) continue;
          const { mode: wanted, valueAt } = latest.current.scaleFor?.(i + 1, side) ?? { mode: "linear" as const };
          out.push({ panel: i + 1, side, ...applyScale(chart, ART_PANE_ID, axis.id, wanted, valueAt, side) });
        }
      });
      return out;
    };

    // An `xs`/`xe` that resolves to nothing falls back to the loaded
    // window's edge, and a side left unset stays unbounded. `P<n>` (user
    // ruling 2026-09-24) takes panel n's own expression, followed through a
    // chain; a panel on the chain with none of its own contributes the edge
    // it is actually showing, which is the loaded window's. A loop yields
    // nothing, so the panel stays unbounded rather than pinned to a guess.
    const edgeOf = (key: "xs" | "xe", value: PanelDef[typeof key], seen: Set<number>): number | null => {
      const { resolve, window, panels } = latest.current;
      const fallback = key === "xs" ? window.start : window.end;
      if (value === undefined) return fallback;
      if (typeof value === "string") return resolve(value) ?? fallback;
      if (seen.has(value.ref)) return null;
      seen.add(value.ref);
      const target = panels[value.ref - 1];
      return target === undefined ? null : edgeOf(key, target[key], seen);
    };
    const boundsOf = (def: PanelDef): { from: number | null; to: number | null } => ({
      from: def.xs === undefined ? null : edgeOf("xs", def.xs, new Set()),
      to: def.xe === undefined ? null : edgeOf("xe", def.xe, new Set()),
    });

    // Bounds are unix seconds, bars are milliseconds. setDateWindow does nothing before the first
    // layout (no plot width yet), so this is run again after layout, on every resize and with new bars.
    const applyWindow = (i: number): void => {
      const def = latest.current.panels[i];
      const chart = created[i];
      if (def === undefined || chart === undefined) return;
      const { from, to } = boundsOf(def);
      if (from === null && to === null) return;
      const data = chart.getDataList();
      if (data.length === 0) return;
      const visible = chart.getVisibleRange();
      const first = from === null ? visible.from : firstAtOrAfter(data, from * 1000);
      const last = to === null ? visible.to - 1 : lastAtOrBefore(data, to * 1000);
      if (first <= last) setDateWindow(chart, first, last);
    };

    // Run after the leader's view moved and the others followed: a sub-windowed panel pulls itself back
    // into its subset (clampRange), and the correction is its own, not the pointer's.
    const clampAll = (): void => {
      created.forEach((chart, i) => {
        const def = latest.current.panels[i];
        if (def === undefined) return;
        const { from, to } = boundsOf(def);
        if (from === null && to === null) return;
        const data = chart.getDataList();
        const visible = chart.getVisibleRange();
        const [head, tail] = [data[Math.max(visible.from, 0)], data[Math.min(visible.to, data.length) - 1]];
        if (head === undefined || tail === undefined) return;
        const next = clampRange({ from: head.timestamp / 1000, to: tail.timestamp / 1000 }, { from, to });
        if (next === null) return;
        const [first, last] = [firstAtOrAfter(data, next.from * 1000), lastAtOrBefore(data, next.to * 1000)];
        if (first <= last) setDateWindow(chart, first, last);
      });
    };

    // The clamp, then the links, after the LEADER's own view event (linkCharts, subscribed first, has
    // already moved every follower by then): a scroll or a zoom is exactly what changes what a scale
    // autoscales to. A follower's events are the echo of that and are skipped; so is any event raised
    // by this pass itself.
    let settling = false;
    const subs: [Chart, (typeof VIEW_EVENTS)[number], () => void][] = [];
    const leaderOf = (): Chart | null => (hovered.current === null ? null : created[hovered.current] ?? null);
    const unlink = syncPanels(created, leaderOf, (i) => crosshairValues[i] ?? null);
    created.forEach((chart) => {
      const afterView = () => {
        if (settling || leaderOf() !== chart) return;
        settling = true;
        // The library calls this from inside the call that moved the view: a throw here -- a panel mid-swap
        // or already removed -- would surface there and unmount the card (ON-19). Each step is tried alone.
        for (const step of [clampAll, applyLinks]) {
          try { step(); } catch (err) { void logOnce("chart-callback:panel sync", `panel sync failed: ${err instanceof Error ? err.message : String(err)}`); }
        }
        settling = false;
      };
      for (const type of VIEW_EVENTS) { chart.subscribeAction(type, afterView); subs.push([chart, type, afterView]); }
    });

    windowsRef.current = () => { created.forEach((_chart, i) => { applyWindow(i); }); };

    onReady(created.map((chart, i) => ({
      index: i + 1,
      chart,
      def: defs[i],
      setCrosshairSeries: (valueAt: CrosshairValue | null) => { crosshairValues[i] = valueAt; },
      rect: () => {
        const panel = elements.current[i];
        const host = root.current;
        if (panel === null || panel === undefined || host === null) return null;
        const mine = panel.getBoundingClientRect();
        const body = host.getBoundingClientRect();
        return { x: mine.left - body.left, y: mine.top - body.top, w: mine.width, h: mine.height };
      },
      applyWindow: () => { applyWindow(i); },
      applyLinks,
      applyScales,
      axisId: (side: Side) => axisOf(chart, side)?.id ?? null,
      tickFormat: (side: Side, format) => {
        const held = (tickFormats.current[i] ??= { left: null, right: null });
        if (held[side] === format) return;
        held[side] = format;
        // forget the level shown, so the next fit pass writes the new text
        labelApplied.current[i] = undefined;
        queueAlignRef.current();
      },
    })));
    // Once for the charts as built: a card whose panels are already linked
    // must not wait for the first scroll.
    applyLinks();

    return () => {
      // BEFORE the charts go: the renderer detaches its handles (the
      // band fills, axis labels, guide lines, drawings) in here, and
      // detaching against a disposed chart throws. Read through the
      // ref like every other prop, so a renderer that hands over a fresh
      // closure each render still gets the current one.
      latest.current.onDispose();
      unlink();
      for (const [chart, type, cb] of subs) chart.unsubscribeAction(type, cb);
      windowsRef.current = () => {};
      for (const chart of created) {
        // the module stores that outlive a chart otherwise
        releaseCandleData(chart);
        releaseScaleSource(chart);
        releaseTimeAxis(chart);
        disposeKline(chart);
      }
      charts.current = [];
      hovered.current = null;
    };
  }, [key, mode, mounted]);

  // A theme edit that is NOT a mode flip -- an accent, the grid, a font --
  // rebuilds nothing, so this is what carries it onto the live charts.
  useEffect(() => {
    if (props.styles === undefined) return;
    for (const chart of charts.current) chart.setStyles(props.styles);
  }, [props.styles]);

  // The card body's pixel size, which is all `panelRect` needs. jsdom (and
  // any browser predating it) defines no ResizeObserver, so the first
  // measure stands alone.
  useEffect(() => {
    const element = root.current;
    if (element === null) return;
    // A size that is not a finite number is no measurement at all: it made
    // `panelRect` return NaN and React refuse the panel's `top` (the
    // branch-end round, finding 11). Skipping the frame keeps the last good
    // layout until a real one arrives.
    const measure = (w: number, h: number): void => {
      if (!Number.isFinite(w) || !Number.isFinite(h)) return;
      // The SAME BARS stay on screen across a resize (user, 2026-09-27: "bringing back the toolbar
      // obscured part of the chart and did not redraw"). The library keeps its bar SPACING when the plot
      // narrows, so a narrower plot holds fewer bars and the leftmost fall out of view. The view is read
      // HERE, before the panels' divs change size (they follow `body`), and put back after the resize.
      // Only on a WIDTH change from a width the chart actually had: the first measure is 0 -> W, where
      // there were no bars on screen to preserve. Height is not carried: a shorter plot holds the same bars.
      // An empty chart has no view to carry.
      if (measuredWidth.current > 0 && measuredWidth.current !== w) {
        carry.current = charts.current.map((chart) => {
          const { from, to } = chart.getVisibleRange();
          return chart.getDataList().length === 0 ? { from: 0, to: 0 } : { from, to };
        });
      }
      measuredWidth.current = w;
      setBody((prev) => (prev.w === w && prev.h === h ? prev : { w, h }));
    };
    const rect = element.getBoundingClientRect();
    measure(rect.width, rect.height);
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver((entries) => {
      const box = entries[0]?.contentRect;
      if (box !== undefined) measure(box.width, box.height);
    });
    observer.observe(element);
    return () => { observer.disconnect(); };
  }, []);

  // Each chart fills its own div, which the render below has already
  // positioned; a re-measure moves the divs, and `resize()` makes the
  // library lay out to them in the same commit. The layout is what
  // `setDateWindow` needs, so the windows and the scales are re-applied after it.
  useEffect(() => {
    const before = carry.current;
    carry.current = null;
    charts.current.forEach((chart, i) => {
      // A hidden pane keeps the size it had: resized to nothing, its bars would be lost.
      if (fitRef.current.defs[i] === undefined || fitRef.current.hidden[i]) return;
      chart.resize();
      const view = before?.[i];
      if (view !== undefined && view.to > view.from) setDateWindow(chart, view.from, view.to - 1);
    });
    windowsRef.current();
    // A resize re-lays the price scale's ticks, which can change a label's width.
    queueAlignRef.current();
  }, [body, key, mode, fitKey]);

  // The axes. Which sides a panel shows, and how wide, is decided for the STACK it is in,
  // not for the panel alone (axisPlans): panels on one x axis must take the same pixels
  // off each side, or their time ticks cannot line up -- the owner's requirement.
  // `xmargin` says whether this panel carries the time axis at all.
  // ponytail: `xmargin` is read as visible/not, not as a height -- the library sizes the time
  // axis itself (`TIME_AXIS_PX` is the figure the layout budgets for it).
  //
  // KLineChart has one `yAxis.size` and one `show` per chart, not per side: a panel's axes are
  // sized to the wider side of its plan, and hidden only when neither side is shown. A side a
  // stack uses but this panel does not gets an empty left axis (LEFT_AXIS) so the plots start at
  // the same x; the right gutter is the pane's own axis.
  //
  // `alignAxes` is the same plan with the widths the labels ACTUALLY need fed back in (axisWidth).
  // Those exist only once the library has laid out, so the pass is queued two frames out, and
  // re-queued by everything that can change a label's width: this effect, a resize, and every
  // `applyLinks` (new bars, a zoom, a pan).
  /** Per chart, the search for the finest price labels that fit its margin (axisAlign stepLabelSearch). */
  const labelSearches = useRef<LabelSearch[]>([]);
  /** Per chart, the label level the chart is actually SHOWING (undefined: unknown, so it is set before measuring). */
  const labelApplied = useRef<(number | undefined)[]>([]);
  /** Per chart and side, the renderer's tick text for a unit of its own (PanelApi.tickFormat). */
  const tickFormats = useRef<Record<Side, ((value: number) => string) | null>[]>([]);
  /** Per chart, the order of magnitude its labels were fitted at: a new one re-opens the search. */
  const labelScale = useRef<number[]>([]);
  /** Per chart, the `show/size` last given to the library, so only a change is written. */
  const axisApplied = useRef<string[]>([]);
  const alignAxes = useCallback((measure: boolean): void => {
    const { panels: current, usedSides: used } = latest.current;
    // Fresh charts, or a new margin: every panel starts again from the exact labels.
    if (!measure) { labelSearches.current = current.map(() => newLabelSearch()); labelScale.current = []; labelApplied.current = []; axisApplied.current = []; }
    let refit = false;
    const measured = charts.current.map((chart, i) => {
      const def = current[i];
      if (!measure || def === undefined || def.ymargin <= 0) return { left: 0, right: 0 };
      // FIT THE LABELS TO THE MARGIN (the owner's choice, 2026-09-21): the axis is the
      // pixels it was given and the text adapts. A level is applied, laid out, and the width its
      // labels need read back here two frames later -- and the search keeps the finest level that fits (axisAlign).
      const left = axisWidth(chart, "left"), right = axisWidth(chart, "right");
      // A pane with no axis yet is measured on a later pass (the renderer's `applyLinks` queues one).
      if (left === null || right === null) return { left: 0, right: 0 };
      const widths = { left, right };
      const axes = SIDES.flatMap((side) => { const axis = axisOf(chart, side); return axis === null ? [] : [{ side, axis }]; });
      const own = (axisOf(chart, "right") ?? axisOf(chart, "left"))?.getRange();
      const range = own === undefined || !Number.isFinite(own.from) || !Number.isFinite(own.to) ? null : { from: own.from, to: own.to };
      // Prices an order of magnitude away need different labels: fit again from the top.
      const scale = range === null ? 0 : Math.floor(Math.log10(Math.max(Math.abs(range.from), Math.abs(range.to), 1)));
      let search = labelSearches.current[i] ?? newLabelSearch();
      if (labelScale.current[i] !== scale) { search = newLabelSearch(); labelScale.current[i] = scale; }
      const apply = (level: number): void => {
        const format = labelFormatter(level, range);
        for (const { side, axis } of axes) {
          // a log or percent axis writes its own text
          if (axis.name !== "normal") continue;
          // a unit of its own (percent, K/M) is written whole and is not fitted to the margin
          const unit = tickFormats.current[i]?.[side] ?? format;
          chart.overrideYAxis({
            paneId: ART_PANE_ID, id: axis.id,
            createTicks: ({ defaultTicks }) => (unit === undefined || unit === null ? defaultTicks : defaultTicks.map((tick) => ({ ...tick, text: unit(Number(tick.value)) }))),
          });
        }
        labelApplied.current[i] = level;
        refit = true; // what it takes is only known once it has been laid out
      };
      // The chart is not showing the level under test yet: show it, measure next pass.
      if (labelApplied.current[i] !== search.level) {
        labelSearches.current[i] = search;
        apply(search.level);
        return { left: 0, right: 0 };
      }
      // `range` too: a level whose labels would read the same at every tick on THIS
      // range is skipped, so a symbol quoted near 1 keeps its decimals.
      const after = stepLabelSearch(search, Math.max(widths.left, widths.right), def.ymargin, range);
      labelSearches.current[i] = after;
      if (after.level !== search.level) apply(after.level);
      // Only an axis no labels could bring within its margin is reported: the library has
      // no maximum width, so the rest of its stack is widened to it and the ticks line up.
      return after.settled && after.overflow > 0
        ? { left: widths.left > def.ymargin ? widths.left : 0, right: widths.right > def.ymargin ? widths.right : 0 }
        : { left: 0, right: 0 };
    });
    const plans = axisPlans(current, normaliseSides(used, current.length), measured);
    charts.current.forEach((chart, i) => {
      const plan = plans[i];
      if (plan === undefined) return;
      ensureLeftAxis(chart, plan, normaliseSides(used, current.length)[i] ?? RIGHT_ONLY);
      const shown = SIDES.filter((side) => plan[side].visible).map((side) => plan[side].minimumWidth);
      const wanted = shown.length === 0 ? "hide" : `show:${Math.max(...shown)}`;
      // Only a change is applied: setStyles re-lays the chart, and this runs often.
      if (axisApplied.current[i] === wanted) return;
      axisApplied.current[i] = wanted;
      chart.setStyles({ yAxis: shown.length === 0 ? { show: false } : { show: true, size: Math.max(...shown) } });
    });
    if (refit) queueAlignRef.current();
  }, []);
  const alignQueued = useRef(false);
  const queueAlign = useCallback((): void => {
    if (alignQueued.current) return;
    alignQueued.current = true;
    requestAnimationFrame(() => requestAnimationFrame(() => { alignQueued.current = false; alignAxes(true); }));
  }, [alignAxes]);
  queueAlignRef.current = queueAlign;
  useEffect(() => {
    alignAxes(false);
    charts.current.forEach((chart, i) => {
      const def = fitRef.current.defs[i];
      if (def !== undefined) chart.setStyles({ xAxis: { show: def.xmargin > 0 } });
    });
    queueAlign();
  }, [key, mode, sidesKey, alignAxes, queueAlign, fitKey]);

  /** The pointer left the card: no panel leads, and every follower crosshair goes. */
  const leave = (): void => {
    hovered.current = null;
    for (const chart of charts.current) chart.executeAction("onCrosshairChange", undefined as never);
  };

  return (
    <div className="chart-panels" ref={root} onPointerLeave={leave} style={{ position: "relative", width: "100%", height: "100%" }}>
      {/* The mark, centred on the WHOLE card (owner, 2026-09-27), behind every
          panel. It reads through because the chart background is transparent
          by design. aria-hidden and pointer-events: none -- it is decoration,
          and the charts above it own every gesture. */}
      <ChartWatermark mode={mode} theme={theme} />
      {fit.defs.map((def, i) => {
        const rect = panelRect(def, body.w, body.h);
        return (
          <div
            // Panels have no identity beyond their position, and any change
            // to the text rebuilds every chart anyway.
            key={i}
            role="presentation"
            data-panel={i + 1}
            ref={attach[i]}
            onPointerEnter={() => { hovered.current = i; }}
            style={{ position: "absolute", left: rect.x, top: rect.y, width: rect.w, height: rect.h, display: fit.hidden[i] ? "none" : undefined }}
          />
        );
      })}
    </div>
  );
}

/**
 * The empty left axis that reserves a left gutter for a panel that plots nothing on that side (see
 * `alignAxes`), and the removal of it when nothing needs it. A pane that does not exist yet has no axes: nothing to do.
 */
function ensureLeftAxis(chart: Chart, plan: Record<Side, AxisPlan>, used: PanelSides): void {
  if (chart.getYAxes({ paneId: ART_PANE_ID }).length === 0) return;
  const left = axisOf(chart, "left");
  if (plan.left.visible || used.left) {
    if (left === null) chart.createYAxis({ paneId: ART_PANE_ID, id: LEFT_AXIS, position: "left" });
  } else if (left?.id === LEFT_AXIS) {
    chart.removeYAxis({ paneId: ART_PANE_ID, id: LEFT_AXIS });
  }
}
