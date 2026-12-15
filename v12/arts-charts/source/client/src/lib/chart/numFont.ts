// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// The numbers' face: Inter, declared in arts-charts.css as "Arts Inter" with digits of one width and a slashed zero.
// The legend's values name it in CSS. The chart's own labels are canvas text, which falls back silently while a face
// is still loading and keeps the widths it measured, so the chart is handed the family only once it is usable.
export const NUM_FONT = '"Arts Inter"';
export const NUM_FONT_STACK = `${NUM_FONT}, "Helvetica Neue", sans-serif`;

/** True once the face can be drawn; false where it never will be (no font loading API, a page without the stylesheet). */
export function numFontReady(): Promise<boolean> {
  const fonts = typeof document === "undefined" ? undefined : document.fonts;
  if (!fonts?.load) return Promise.resolve(false);
  return fonts.load(`12px ${NUM_FONT}`).then((faces) => faces.length > 0, () => false);
}
