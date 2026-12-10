// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { ChartCardState } from "../types";
import type { ScaleMode } from "./kline/scales";

type Scales = NonNullable<ChartCardState["scales"]>;

/** `scales` with one panel axis set to `mode`; linear removes the entry, and an empty result is undefined so the card keeps no empty `scales` key. */
export function withScale(scales: Scales | undefined, panel: number, side: "left" | "right", mode: ScaleMode): Scales | undefined {
  const { [`${panel}:${side}`]: _gone, ...rest } = scales ?? {};
  const next: Scales = mode === "linear" ? rest : { ...rest, [`${panel}:${side}`]: mode };
  return Object.keys(next).length === 0 ? undefined : next;
}
