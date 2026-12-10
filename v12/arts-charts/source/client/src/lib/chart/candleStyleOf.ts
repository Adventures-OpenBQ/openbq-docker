// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Series } from "../types";

/** A candlestick series' body style: `style.candle === "hollow"`, else filled (absent). */
export const candleStyleOf = (s: Pick<Series, "style">): "filled" | "hollow" =>
  s.style?.candle === "hollow" ? "hollow" : "filled";
