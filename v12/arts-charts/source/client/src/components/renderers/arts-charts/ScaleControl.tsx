// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import type { ScaleMode } from "../../../lib/chart/kline/scales";
const MODES: [ScaleMode, string][] = [["linear", "Linear"], ["log", "Log"], ["percent", "Percent"]];

/** One panel axis's scale choice. Standalone: the parent reads `value` through scaleOf and writes through withScale. */
export function ScaleControl({ panel, side, value, onChange }: { panel: number; side: "left" | "right"; value: ScaleMode; onChange: (mode: ScaleMode) => void }) {
  return (
    <div role="group" aria-label={`P${panel} ${side} axis scale`} className="chart-scale-control">
      {MODES.map(([mode, label]) => (
        <button key={mode} type="button" aria-pressed={value === mode} onClick={() => onChange(mode)}>{label}</button>
      ))}
    </div>
  );
}
