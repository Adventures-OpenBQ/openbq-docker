// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { DeepPartial, Styles } from "klinecharts";
import type { ChartTokens } from "../createChartTheme";

// Every colour is a token (createChartTheme.ts is the one file that names a colour; this one maps token to role).
/** KLineChart styles for the tokens. No built-in watermark (the app paints its own) and no candle.bar colours: collapseBuiltInPrice keeps the built-in bars transparent; the --up/--down tokens feed ART_CANDLES. */
export function klineStyles(tokens: ChartTokens, family?: string): DeepPartial<Styles> {
  const line = tokens["--line-soft"];
  const text = tokens["--text-muted"];
  const border = tokens["--border"];
  const gridLine = { color: line };
  // `family` (lib/chart/numFont.ts) is given only once that face can be drawn; without it the library's own stands.
  const face = family === undefined ? {} : { family };
  const crossDir = { line: { color: text }, text: { color: text, backgroundColor: border, borderColor: border, ...face } };
  const axisStyle = { axisLine: { color: border }, tickLine: { color: border }, tickText: { color: text, ...face } };
  return {
    grid: { horizontal: gridLine, vertical: gridLine },
    crosshair: { horizontal: crossDir, vertical: crossDir },
    xAxis: axisStyle,
    yAxis: axisStyle,
    // the card's own legend replaces the library's tooltips and last-price marks
    indicator: { tooltip: { showRule: "none" } },
    candle: { tooltip: { showRule: "none" }, priceMark: { show: false } },
    separator: { color: line, activeBackgroundColor: tokens["--accent-soft"] },
  };
}
