// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/**
 * A line's pen (docs/custom-studies.md): the five dash styles, under the
 * registry's names. These five are the whole vocabulary (penDash gives each
 * its pattern); a study declares one per output on its render dict, and a
 * series may override it in `style.pen`.
 */
export const PENS = ["solid", "dotted", "dashed", "large-dashed", "sparse-dotted"] as const;
export type Pen = (typeof PENS)[number];

/**
 * How a band's fill is painted (bandFill.ts): a solid translucent shade, or
 * a hatch tiled in the shade colour. The registry declares a default per
 * banded study; a series may override it in `style.fillPattern`.
 */
export const FILL_PATTERNS = ["solid", "diagonal", "cross", "dots"] as const;
export type FillPattern = (typeof FILL_PATTERNS)[number];

export const isPen = (value: unknown): value is Pen => (PENS as readonly unknown[]).includes(value);
export const isFillPattern = (value: unknown): value is FillPattern => (FILL_PATTERNS as readonly unknown[]).includes(value);

/**
 * Neutral dash descriptors (no charting-library import): the `style`/`dashedValue` shape of a KLineChart line.
 * The arrays are width multiples at line width 1 -- the look the app has always had: dotted [w,w], dashed [2w,2w],
 * large-dashed [6w,6w], sparse-dotted [w,4w]. The drawing code scales them by the stroke width.
 */
export type PenDash = { style: "solid" | "dashed"; dashedValue: number[] };

const PEN_DASHES: Record<Pen, PenDash> = {
  solid: { style: "solid", dashedValue: [] },
  dotted: { style: "dashed", dashedValue: [1, 1] },
  dashed: { style: "dashed", dashedValue: [2, 2] },
  "large-dashed": { style: "dashed", dashedValue: [6, 6] },
  "sparse-dotted": { style: "dashed", dashedValue: [1, 4] },
};

/** A fresh descriptor for a pen; an unknown or absent pen is solid. */
export const penDash = (pen: unknown): PenDash => {
  const { style, dashedValue } = PEN_DASHES[isPen(pen) ? pen : "solid"];
  return { style, dashedValue: [...dashedValue] };
};
