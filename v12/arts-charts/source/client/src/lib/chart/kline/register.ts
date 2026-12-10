// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import { registerYAxis } from "klinecharts";
import { registerAxisLabel } from "./axisLabel";
import { registerBandFill } from "./bandFill";
import { registerCandles } from "./candles";
import { registerDrawings } from "./drawings";
import { registerGuideLines } from "./guideLines";
import { registerSeries } from "./series";
import { ART_LOG_AXIS, ART_PCT_AXES } from "./scales";
import { registerTimeAxis } from "./timeAxis";

let done = false;

// Idempotent: runs every klinecharts register* call once. Later tasks add their registrations here.
export function registerArtsKline(): void {
  if (done) return;
  done = true;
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
