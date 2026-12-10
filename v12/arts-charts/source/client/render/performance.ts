// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
/** Deterministic browser workload: the real KLineChart draw path through the kline seam, no feed, credentials or host app. */
import {
  ART_CANDLES_NAME, ART_PANE_ID, addSeries, collapseBuiltInPrice, disposeKline, initKline, registerArtsKline, releaseCandleData,
  refreshSeries, setCandleData, setDateWindow, type Chart, type Ohlc, type SeriesHandle, type SeriesPoint,
} from "../src/lib/chart/kline";

type Mode = "baseline" | "targeted" | "study" | "idle";
const nextFrame = () => new Promise<number>(resolve => requestAnimationFrame(resolve));
const percentile = (values: number[], fraction: number) => [...values].sort((a, b) => a - b)[Math.ceil(values.length * fraction) - 1] ?? 0;
const canonical = (value: unknown): string => JSON.stringify(value, (_key, item) =>
  item !== null && typeof item === "object" && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
const stamp = (i: number) => (1704205800 + i * 60) * 1000;
const candle = (i: number, chart: number, revision = 0): Ohlc => {
  const open = 100 + chart * 10 + Math.sin(i / 20) * 3;
  return { open, high: open + 1 + revision / 100, low: open - 1, close: open + revision / 100 };
};
const volume = (i: number, revision = 0): SeriesPoint => ({ value: 100 + i % 50 + revision, color: "#26a69a" });
const VOLUME_AXIS = "replay_volume";

interface Feed {
  chart: Chart; index: number; handle: SeriesHandle;
  rows: { ohlc: Ohlc; vol: SeriesPoint }[]; grid: { timestamp: number }[];
  ohlc: Map<number, Ohlc>; vol: Map<number, SeriesPoint>;
}
let feeds: Feed[] = [];

function teardown() {
  for (const f of feeds) { f.handle.detach(); releaseCandleData(f.chart); disposeKline(f.chart); }
  feeds = [];
}

/** Everything the seam hands the library for one chart, rebuilt from the rows (the baseline's full replacement). */
function replaceAll(f: Feed) {
  f.grid = f.rows.map((_r, i) => ({ timestamp: stamp(i) }));
  f.ohlc = new Map(f.rows.map((r, i) => [stamp(i), r.ohlc]));
  f.vol = new Map(f.rows.map((r, i) => [stamp(i), r.vol]));
  f.handle.set(f.vol);
  setCandleData(f.chart, f.ohlc, f.grid);
}

async function runArtsReplay(mode: Mode, bars = 2000, view: [number, number] = [bars - 100, bars + 20]) {
  teardown();
  registerArtsKline();
  const root = document.getElementById("charts")!; root.replaceChildren();
  feeds = Array.from({ length: 8 }, (_, index) => {
    const element = document.createElement("div"); element.className = "chart"; root.appendChild(element);
    const chart = initKline(element, { layout: { barSpaceLimit: { min: 0.01, max: 4096 } } });
    if (chart === null) throw new Error("klinecharts could not start");
    collapseBuiltInPrice(chart);
    const rows = Array.from({ length: bars }, (_, i) => ({ ohlc: candle(i, index), vol: volume(i) }));
    const f = { chart, index, rows, grid: [], ohlc: new Map(), vol: new Map() } as unknown as Feed;
    f.grid = rows.map((_r, i) => ({ timestamp: stamp(i) }));
    f.ohlc = new Map(rows.map((r, i) => [stamp(i), r.ohlc]));
    f.vol = new Map(rows.map((r, i) => [stamp(i), r.vol]));
    setCandleData(chart, f.ohlc, f.grid); // creates the arts pane
    chart.createYAxis({ paneId: ART_PANE_ID, id: VOLUME_AXIS, position: "left" });
    chart.overrideYAxis({ paneId: ART_PANE_ID, id: VOLUME_AXIS, gap: { top: 0.85, bottom: 0 } });
    f.handle = addSeries(chart, "volume", { color: "#26a69a" }, VOLUME_AXIS);
    f.handle.set(f.vol);
    setCandleData(chart, f.ohlc, f.grid); // one reload that recomputes every indicator
    return f;
  });
  // Initial history loading is excluded from steady-state timings; windows are set once the charts have a layout.
  await nextFrame(); await nextFrame();
  for (const f of feeds) setDateWindow(f.chart, view[0], view[1]);
  await nextFrame(); await nextFrame();
  const batches: number[] = [], frameIntervals: number[] = [];
  let submitted = 0, previousFrame = await nextFrame();
  const start = performance.now();
  for (let tick = 1; tick <= 60; tick++) {
    const began = performance.now();
    if (mode !== "idle") for (const f of feeds) {
      const i = f.rows.length - 1;
      if (mode === "study") {
        // A study frame: one series gets a new value map and the chart is refreshed; the bars do not change.
        f.rows[i] = { ohlc: f.rows[i]!.ohlc, vol: volume(i, tick) };
        f.vol = new Map(f.vol).set(stamp(i), f.rows[i]!.vol);
        f.handle.set(f.vol);
        refreshSeries(f.chart);
        submitted += f.rows.length;
        continue;
      }
      f.rows[i] = { ohlc: candle(i, f.index, tick), vol: volume(i, tick) }; // every tick is a new object
      if (tick % 10 === 0) f.rows.push({ ohlc: candle(i + 1, f.index), vol: volume(i + 1) });
      if (mode === "baseline") {
        replaceAll(f);
        submitted += f.rows.length * 2;
      } else {
        // The production targeted write: the tail bar is a new object, everything else is carried over;
        // the held results recompute the tail only.
        const n = f.rows.length, appended = n - 1 > i;
        f.grid = [...f.grid.slice(0, i), { timestamp: stamp(i) }, ...(appended ? [{ timestamp: stamp(i + 1) }] : [])];
        for (let k = i; k < n; k++) { f.ohlc.set(stamp(k), f.rows[k]!.ohlc); f.vol.set(stamp(k), f.rows[k]!.vol); }
        setCandleData(f.chart, f.ohlc, f.grid);
        submitted += (n - i) * 2;
      }
    }
    batches.push(performance.now() - began);
    const frame = await nextFrame(); frameIntervals.push(frame - previousFrame); previousFrame = frame;
  }
  await nextFrame(); await nextFrame();
  const elapsedMs = performance.now() - start;
  // Read back the real library (the indicators' held results), not the harness's own state.
  const actual = feeds.map(f => {
    const [price] = f.chart.getIndicators({ name: ART_CANDLES_NAME, paneId: ART_PANE_ID });
    const [vol] = f.chart.getIndicators({ id: f.handle.id, paneId: ART_PANE_ID });
    return { bars: f.chart.getDataList().length, price: price?.result, volume: vol?.result };
  });
  const expected = feeds.map(f => ({ bars: f.rows.length,
    price: f.rows.map(r => r.ohlc),
    volume: f.rows.map(r => ({ value: r.vol.value, high: r.vol.value, low: 0, color: r.vol.color })) }));
  if (canonical(actual) !== canonical(expected)) throw new Error("Real chart results differ from replay input");
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(canonical(actual)));
  return { mode, charts: 8, series: 16, initialPointsPerSeries: bars, batches: 60,
    elapsedMs, batchP50Ms: percentile(batches, 0.5), batchP95Ms: percentile(batches, 0.95),
    batchMaxMs: Math.max(...batches), frameP50Ms: percentile(frameIntervals, 0.5), frameP95Ms: percentile(frameIntervals, 0.95),
    frameMaxMs: Math.max(...frameIntervals), framesOver25Ms: frameIntervals.filter(v => v > 25).length,
    pointsSubmitted: submitted,
    finalDigest: Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("") };
}

declare global { interface Window { runArtsReplay: typeof runArtsReplay } }
window.runArtsReplay = runArtsReplay;
