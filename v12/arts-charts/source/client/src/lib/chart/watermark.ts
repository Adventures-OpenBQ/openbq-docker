// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import lightMark from "../../assets/arts-charts-mark.svg?raw";
import darkMark from "../../assets/arts-charts-mark-dark.svg?raw";
import type { ChartTheme } from "./createChartTheme";

/**
 * The Arts Charts bar-mark (spec §8.4, addendum §12), as the card's watermark.
 *
 * Both variants ship bundled and are never recoloured at runtime: the dark
 * one is the light one under three colour swaps, checked into src/assets
 * beside it. The SVG goes in as a data URI so there is no network fetch and
 * the PNG export stays a clean, same-origin canvas.
 */
// One per mode: the mark is encoded (several kB) by every render of every card otherwise, a live tick included.
const markUris = new Map<string, string>();
export function markDataUri(mode: "light" | "dark"): string {
  let uri = markUris.get(mode);
  if (uri === undefined) markUris.set(mode, (uri = `data:image/svg+xml;utf8,${encodeURIComponent(paddedMark(mode === "dark" ? darkMark : lightMark))}`));
  return uri;
}

/**
 * The image is fitted whole to the card (minus padding), so the only way to
 * draw the mark SMALLER than the card is to give the image transparent margins: the canonical 500x200 viewBox is widened so the mark
 * fills WATERMARK_SCALE of it, centred. The assets stay canonical (addendum
 * §12); this is a rendering choice, tuned here.
 */
const WATERMARK_SCALE = 0.6;
const CANONICAL = 'viewBox="0 0 500 200"';
export function paddedMark(svg: string): string {
  const w = 500 / WATERMARK_SCALE;
  const h = 200 / WATERMARK_SCALE;
  const box = [-(w - 500) / 2, -(h - 200) / 2, w, h].map((n) => n.toFixed(3)).join(" ");
  return svg.replace(CANONICAL, `viewBox="${box}"`);
}

/**
 * The mark as a DOM element behind ALL the panels, centred on the whole card
 * (owner, 2026-09-27: "can the watermark be centered in the overall chart
 * instead of just the first panel"). Every panel is its own chart, and the
 * card has no chart of its own to hang a mark from, so the card's own element
 * carries it.
 *
 * It shows through because the chart background is deliberately transparent:
 * the panels are painted over this, and the mark reads through every one of
 * them and through the axis gutters, which is what "centred on the overall
 * chart" means.
 *
 * The PNG export does NOT get it this way -- it captures the chart canvases
 * and knows nothing about the DOM around them -- so `composePanels` draws the
 * same mark into the composed canvas itself. Two paths, one image:
 * `markDataUri` is the single source, so they cannot drift.
 */
export function watermarkStyle(mode: "light" | "dark", theme: Pick<ChartTheme, "watermark">): {
  src: string; opacity: number; padding: number;
} {
  return { src: markDataUri(mode), opacity: theme.watermark.alpha, padding: theme.watermark.padding };
}
