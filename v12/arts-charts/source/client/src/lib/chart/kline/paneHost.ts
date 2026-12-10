// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Chart } from "klinecharts";

let noIdSaid = false;

// One indicator per (chart, pane, y axis) carries every handle of its kind there; no axis is the pane's default one.
// klinecharts deep-clones extendData, so the indicator holds only this key and the handles' state lives here until detach.
export function paneHost<S>(name: string) {
  const states = new Map<string, Set<S>>();
  const ids = new Map<string, string>();
  const keyOf = (chart: Chart, paneId: string, yAxisId?: string) => `${chart.id}|${paneId}|${yAxisId ?? ""}`;
  return {
    states: (key: unknown): ReadonlySet<S> | undefined => states.get(key as string),
    add(chart: Chart, paneId: string, state: S, yAxisId?: string): () => void {
      const key = keyOf(chart, paneId, yAxisId);
      let set = states.get(key);
      if (!set) {
        states.set(key, (set = new Set()));
        const id = chart.createIndicator({ name, paneId, extendData: key, ...(yAxisId === undefined ? {} : { yAxisId }) }, true);
        if (id) ids.set(key, id);
        else if (import.meta.env.DEV && !noIdSaid) {
          noIdSaid = true;
          console.warn(`klinecharts createIndicator gave no id for ${name}: it is left in place on detach (by name would remove every axis's)`);
        }
      }
      set.add(state);
      return () => {
        const held = states.get(key);
        if (!held?.delete(state) || held.size) return;
        states.delete(key);
        const id = ids.get(key);
        ids.delete(key);
        // By id only: the pane can hold one of these per axis, and by name would remove them all.
        if (id !== undefined) chart.removeIndicator({ name, paneId, id });
      };
    },
  };
}
