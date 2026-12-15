// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// A trade repaints only the canvases it changes.
//
// KLineChart repaints every canvas of a chart on every data update: the plot, the price axis, the overlay canvas over
// each (crosshair, drawn objects), the time axis and its overlay. A trade in the newest bar changes the plot and the
// price axis (and the value tag, an overlay on the price axis). With this on, the patched library
//   - repaints the plots and the price axes only after a data update that left the view exactly as it was (the same
//     bars at the same places, every price scale and every size unchanged); anything else repaints everything, as before;
//   - repaints only the price axis' overlay canvas for an overlay that draws nowhere else (the value tag).
// Every canvas it leaves alone is one the browser does not have to take in again.
//
// The patched library asks through a global (TICK_LAYERS); an unpatched library never asks, and repaints everything.
//
// On for every chart the plugin makes (registerArtsKline); resetTickLayers() turns it off (the benchmark's `--no-layers`).

export const TICK_LAYERS = Symbol.for("arts-charts.tickLayers");

/** Turns it on, for every chart on the page. */
export function registerTickLayers(): void { (globalThis as Record<symbol, unknown>)[TICK_LAYERS] = true; }
/** Off again (tests). */
export function resetTickLayers(): void { delete (globalThis as Record<symbol, unknown>)[TICK_LAYERS]; }
