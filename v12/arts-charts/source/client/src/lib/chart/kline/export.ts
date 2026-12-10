// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Chart, PaneOptions } from "klinecharts";
import { CANDLE_PANE_ID } from "./candles";

// getConvertPictureUrl has no scale argument; it follows window.devicePixelRatio. Always restored.
export async function withExportDpr<T>(scale: number, fn: () => T | Promise<T>): Promise<T> {
  const saved = Object.getOwnPropertyDescriptor(window, "devicePixelRatio");
  Object.defineProperty(window, "devicePixelRatio", { configurable: true, get: () => scale });
  try {
    return await fn();
  } finally {
    if (saved) Object.defineProperty(window, "devicePixelRatio", saved);
    else delete (window as { devicePixelRatio?: number }).devicePixelRatio;
  }
}

// chart.resize() sets pane bounds in a microtask but resizes the widget canvases a frame later; two frames cover both
// (the timeout keeps a hidden tab, where rAF is paused, from hanging the export).
const laidOut = () => new Promise<void>((resolve) => {
  requestAnimationFrame(() => requestAnimationFrame(() => resolve()));
  setTimeout(resolve, 100);
});

// The collapsed built-in pane has height 0 and the export throws on a zero-height canvas, so it is 1 px tall meanwhile.
async function exportOne(chart: Chart, background: string, scale: number): Promise<HTMLImageElement> {
  // getPaneOptions hands back the live object, so copy the two fields before setPaneOptions mutates it.
  const pane = chart.getPaneOptions(CANDLE_PANE_ID) as PaneOptions | null;
  const prev = pane && { minHeight: pane.minHeight, state: pane.state };
  let url: string;
  try {
    url = await withExportDpr(scale, async () => {
      if (prev) chart.setPaneOptions({ id: CANDLE_PANE_ID, minHeight: 1 });
      chart.resize();
      await laidOut();
      return chart.getConvertPictureUrl(true, "png", background);
    });
  } finally {
    if (prev) chart.setPaneOptions({ id: CANDLE_PANE_ID, ...prev });
    chart.resize();
    await laidOut();
  }
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("export image failed to load"));
    img.src = url;
  });
}

// Exports share window.devicePixelRatio and the pane state, so they run strictly one at a time (a rejection does not block the next).
let queue: Promise<unknown> = Promise.resolve();
export function exportPanelImage(chart: Chart, background: string, scale: number): Promise<HTMLImageElement> {
  const run = queue.then(() => exportOne(chart, background, scale));
  queue = run.catch(() => undefined);
  return run;
}
