// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
/** Deterministic browser workload: real Lightweight Charts, no feed, credentials or host app. */
import { CandlestickSeries, HistogramSeries, createChart, type IChartApi, type UTCTimestamp } from "lightweight-charts";
import { createSeriesUpdater } from "../src/lib/chart/seriesUpdates";
import { configureRenderMetrics, readRenderMetrics } from "../src/lib/chart/renderMetrics";

const nextFrame = () => new Promise<number>(resolve => requestAnimationFrame(resolve));
const percentile = (values: number[], fraction: number) => [...values].sort((a, b) => a - b)[Math.ceil(values.length * fraction) - 1];
// Lightweight Charts returns fields in its own order; compare values, not insertion order.
const canonical = (value: unknown): string => JSON.stringify(value, (_key, item) =>
  item !== null && typeof item === "object" && !Array.isArray(item)
    ? Object.fromEntries(Object.keys(item).sort().map(key => [key, item[key]])) : item);
const stamp = (i: number) => (1704205800 + i * 60) as UTCTimestamp;
const candle = (i: number, chart: number, revision = 0) => {
  const open = 100 + chart * 10 + Math.sin(i / 20) * 3;
  return { time: stamp(i), open, high: open + 1 + revision / 100, low: open - 1,
    close: open + revision / 100 };
};
const volume = (i: number, revision = 0) => ({ time: stamp(i), value: 100 + i % 50 + revision, color: "#26a69a" });
let charts: IChartApi[] = [];

async function runArtsReplay(mode: "baseline" | "targeted") {
  charts.forEach(chart => chart.remove()); charts = [];
  const root = document.getElementById("charts")!; root.replaceChildren();
  const feeds = Array.from({ length: 8 }, (_, chartIndex) => {
    const element = document.createElement("div"); element.className = "chart"; root.appendChild(element);
    const chart = createChart(element, { width: 600, height: 220, layout: { attributionLogo: false },
      timeScale: { timeVisible: true, secondsVisible: false }, rightPriceScale: { minimumWidth: 65 } });
    charts.push(chart);
    const price = chart.addSeries(CandlestickSeries, { priceLineVisible: false, lastValueVisible: false });
    const vol = chart.addSeries(HistogramSeries, { priceScaleId: "volume", priceLineVisible: false, lastValueVisible: false });
    chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.85, bottom: 0 } });
    const priceRows = Array.from({ length: 2000 }, (_, i) => candle(i, chartIndex));
    const volumeRows = Array.from({ length: 2000 }, (_, i) => volume(i));
    const writePrice = createSeriesUpdater(rows => price.setData(rows as typeof priceRows), p => price.update(p as typeof priceRows[number]));
    const writeVolume = createSeriesUpdater(rows => vol.setData(rows as typeof volumeRows), p => vol.update(p as typeof volumeRows[number]));
    return { chart, chartIndex, price, vol, priceRows, volumeRows, writePrice, writeVolume };
  });
  // Exclude initial history loading from steady-state timings/counts in both modes.
  for (const feed of feeds) {
    feed.writePrice(feed.priceRows); feed.writeVolume(feed.volumeRows);
    feed.chart.timeScale().setVisibleLogicalRange({ from: 1900, to: 2020 });
  }
  await nextFrame(); await nextFrame();
  configureRenderMetrics(mode === "targeted");
  const batches: number[] = [], frameIntervals: number[] = [];
  let submitted = 0, previousFrame = await nextFrame();
  const start = performance.now();
  for (let tick = 1; tick <= 60; tick++) {
    const began = performance.now();
    for (const feed of feeds) {
      const i = feed.priceRows.length - 1;
      feed.priceRows = [...feed.priceRows.slice(0, -1), candle(i, feed.chartIndex, tick)];
      feed.volumeRows = [...feed.volumeRows.slice(0, -1), volume(i, tick)];
      if (tick % 10 === 0) {
        feed.priceRows.push(candle(i + 1, feed.chartIndex)); feed.volumeRows.push(volume(i + 1));
      }
      if (mode === "baseline") {
        feed.price.setData(feed.priceRows); feed.vol.setData(feed.volumeRows);
        submitted += feed.priceRows.length + feed.volumeRows.length;
      } else {
        feed.writePrice(feed.priceRows); feed.writeVolume(feed.volumeRows);
      }
    }
    batches.push(performance.now() - began);
    const frame = await nextFrame(); frameIntervals.push(frame - previousFrame); previousFrame = frame;
  }
  await nextFrame(); await nextFrame();
  const elapsedMs = performance.now() - start;
  // Read back the real library, not the helper's expected state.
  const actual = feeds.map(f => [f.price.data(), f.vol.data()]);
  const expected = feeds.map(f => [f.priceRows, f.volumeRows]);
  if (canonical(actual) !== canonical(expected)) throw new Error("Real chart series differ from replay input");
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(canonical(actual)));
  return { mode, charts: 8, series: 16, initialPointsPerSeries: 2000, batches: 60,
    elapsedMs, batchP50Ms: percentile(batches, 0.5), batchP95Ms: percentile(batches, 0.95),
    batchMaxMs: Math.max(...batches), frameP95Ms: percentile(frameIntervals, 0.95),
    pointsSubmitted: mode === "targeted" ? readRenderMetrics().pointsSubmitted : submitted,
    metrics: readRenderMetrics(),
    finalDigest: Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, "0")).join("") };
}

declare global { interface Window { runArtsReplay: typeof runArtsReplay } }
window.runArtsReplay = runArtsReplay;
