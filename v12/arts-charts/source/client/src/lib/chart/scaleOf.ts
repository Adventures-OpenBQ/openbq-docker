// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { ChartCardState } from "../types";
import type { ScaleMode } from "./kline/scales";

/** One panel axis's scale: the card's `scales["<panel>:<side>"]`; absent is linear. Task 16's scale control reads and writes through this. */
export function scaleOf(card: Pick<ChartCardState, "scales">, panel: number, side: "left" | "right"): ScaleMode {
  return card.scales?.[`${panel}:${side}`] ?? "linear";
}
