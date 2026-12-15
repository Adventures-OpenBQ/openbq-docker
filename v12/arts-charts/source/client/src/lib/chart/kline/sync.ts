// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Chart, Crosshair } from "klinecharts";
import { ART_PANE_ID, CANDLE_PANE_ID } from "./candles";

const px = (c: Chart, timestamp: number) => (c.convertToPixel({ timestamp }) as { x?: number }).x;

// Signed distance (px) to scroll `follower` so one shared timestamp sits where it does on `leader`.
// scrollToDataIndex lands on a whole bar; this fraction-of-a-bar remainder is what the nudge removes.
export function followerNudgePx(leader: Chart, follower: Chart, sharedTimestamp: number): number {
  const d = (px(leader, sharedTimestamp) ?? NaN) - (px(follower, sharedTimestamp) ?? NaN);
  return Number.isFinite(d) ? d : 0;
}

const VIEW_EVENTS = ["onScroll", "onZoom", "onVisibleRangeChange"] as const;

// Puts a follower's crosshair on the hovered bar BY TIMESTAMP (panels of different widths show one bar at
// different pixels). With the panel's own value the horizontal line and price label sit on it (ART_PANE_ID);
// without one only the vertical line and date show (the built-in candle pane is collapsed). No bar: cleared.
function followCrosshair(f: Chart, timestamp: number | undefined, valueAt?: (chart: Chart, timestamp: number) => number | null) {
  const x = timestamp === undefined ? undefined : px(f, timestamp);
  if (x === undefined || !Number.isFinite(x)) return f.executeAction("onCrosshairChange", undefined as unknown as Crosshair);
  const value = valueAt?.(f, timestamp as number) ?? null;
  const y = value === null ? undefined : (f.convertToPixel({ value }, { paneId: ART_PANE_ID }) as { y?: number }).y;
  if (y === undefined || !Number.isFinite(y)) f.executeAction("onCrosshairChange", { x, paneId: CANDLE_PANE_ID });
  // `value` is not the library's: its patched label reads it instead of reading the pixel row back
  else f.executeAction("onCrosshairChange", { x, y, value, paneId: ART_PANE_ID } as Crosshair);
}

// The chart `leaderOf()` names leads; the others follow. Events from any other chart (including a follower's
// own echo while `busy`) are dropped, so there is no feedback loop. Returns an unsubscribe.
export function linkCharts(charts: Chart[], leaderOf: () => Chart | null, valueAt?: (chart: Chart, timestamp: number) => number | null): () => void {
  let busy = false;
  const guarded = (fn: () => void) => {
    busy = true;
    try { fn(); } finally { busy = false; }
  };
  const followView = (leader: Chart) => {
    const idx = leader.getVisibleRange().to - 1; // right-most visible bar
    const ts = leader.getDataList()[idx]?.timestamp;
    const bar = leader.getBarSpace().bar;
    guarded(() => {
      for (const f of charts) {
        if (f === leader) continue;
        f.setBarSpace(bar);
        f.scrollToDataIndex(idx);
        if (ts !== undefined) f.scrollByDistance(followerNudgePx(leader, f, ts));
      }
    });
  };
  const subs: Array<[Chart, (typeof VIEW_EVENTS)[number] | "onCrosshairChange", (d?: unknown) => void]> = [];
  for (const c of charts) {
    const view = () => { if (!busy && leaderOf() === c) followView(c); };
    for (const t of VIEW_EVENTS) subs.push([c, t, view]);
    subs.push([c, "onCrosshairChange", (d) => {
      if (busy || leaderOf() !== c) return;
      // the action payload carries the pointer's pixels, not the bar, so the bar is read back from x
      const { x, paneId, timestamp } = (d ?? {}) as Crosshair;
      const ts = timestamp ?? (x === undefined ? undefined : (c.convertFromPixel([{ x }], { paneId }) as { timestamp?: number }[])[0]?.timestamp);
      guarded(() => { for (const f of charts) if (f !== c) followCrosshair(f, ts, valueAt); });
    }]);
  }
  for (const [c, t, cb] of subs) c.subscribeAction(t, cb);
  return () => { for (const [c, t, cb] of subs) c.unsubscribeAction(t, cb); };
}
