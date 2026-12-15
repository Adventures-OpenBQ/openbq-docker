// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import { registerYAxis } from "klinecharts";
import { registerAxisLabel } from "./axisLabel";
import { registerBandFill } from "./bandFill";
import { registerCandles } from "./candles";
import { registerDrawings } from "./drawings";
import { registerGuideLines } from "./guideLines";
import { registerCrosshairText } from "./crosshairText";
import { registerFigureSpan } from "./figureSpan";
import { registerHeldPicture } from "./heldPicture";
import { registerSeries } from "./series";
import { ART_LOG_AXIS, ART_PCT_AXES } from "./scales";
import { registerTickLayers } from "./tickLayers";
import { registerTimeAxis } from "./timeAxis";
import { registerFrameLoop } from "../../frameLoop";

let done = false;

// Idempotent: runs every klinecharts register* call once. Later tasks add their registrations here.
export function registerArtsKline(): void {
  if (done) return;
  done = true;
  registerFrameLoop(); // before any chart: the library's canvases repaint in its draw step
  // A trade draws and repaints only what it changes. Small on a desktop Chrome; on an iPad (Safari) it is the
  // difference between 12 live cards at 10 frames a second and at 66 (docs/v12/frame-benchmark.md).
  registerHeldPicture();
  registerTickLayers();
  registerFigureSpan();
  registerCrosshairText();
  registerCandles();
  registerSeries();
  registerYAxis(ART_LOG_AXIS);
  for (const axis of ART_PCT_AXES) registerYAxis(axis);
  registerTimeAxis();
  registerBandFill();
  registerAxisLabel();
  registerGuideLines();
  registerDrawings();
}
