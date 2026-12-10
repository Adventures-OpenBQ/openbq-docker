// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { Candle } from "../../hooks/useTickCache";
import type { ChartAddition, ChartDrawing, ChartLevel, ChartPoint } from "../types";
import { snapToBar } from "./magnet";

/**
 * Drag-edit geometry (pure). The live chart calls these on RELEASE: the drawing
 * or level is rewritten in the card, and its undo entry is remapped in the same
 * patch so undo still removes what the user sees.
 */

/** Which point of a drawing is dragged; "time" is the vline's only handle. */
export type DragHandle = { point: "a" | "b" | "c" | "time" };

/** Every point of a drawing the user can grab and where it sits (a vertical line has a time and no price: NaN). */
export function handlesOf(drawing: ChartDrawing): { point: DragHandle["point"]; at: ChartPoint }[] {
  switch (drawing.kind) {
    case "vline": return [{ point: "time", at: { time: drawing.time, value: Number.NaN } }];
    case "segment":
    case "fib": return [{ point: "a", at: drawing.a }, { point: "b", at: drawing.b }];
    case "channel":
    case "price-channel": return [{ point: "a", at: drawing.a }, { point: "b", at: drawing.b }, { point: "c", at: drawing.c }];
    case "ray":
    case "gann":
    case "hray":
    case "vray":
    case "text":
    case "tag": return [{ point: "a", at: drawing.a }];
  }
}

/** A proposed level (rita/eodhd) cannot be dragged until it is kept (origin cleared). */
export function isDraggable(item: ChartDrawing | ChartLevel): boolean {
  return !("price" in item) || item.origin === undefined;
}

const snapped = (point: ChartPoint, magnet: boolean, bars: Candle[], intervalSeconds: number): ChartPoint =>
  magnet ? snapToBar(bars, point, intervalSeconds) : point;

/** The drawing with the dragged point moved to `point` (magnet-snapped); the same object when it has no such handle. */
export function rewriteDrawingOnDrag(
  drawing: ChartDrawing, handle: DragHandle, point: ChartPoint, magnet: boolean, bars: Candle[], intervalSeconds: number,
): ChartDrawing {
  const at = snapped(point, magnet, bars, intervalSeconds);
  if (drawing.kind === "vline") return handle.point === "time" ? { ...drawing, time: at.time } : drawing;
  if (handle.point === "time" || !(handle.point in drawing)) return drawing;
  return { ...drawing, [handle.point]: at };
}

/** The level moved to the pointer's price (magnet-snapped); the same object when it is a proposal. */
export function rewriteLevelOnDrag(
  level: ChartLevel, point: ChartPoint, magnet: boolean, bars: Candle[], intervalSeconds: number,
): ChartLevel {
  if (!isDraggable(level)) return level;
  return { ...level, price: snapped(point, magnet, bars, intervalSeconds).value };
}

/** Where `item` last appears in `list`, matched by value: a patch round-trips
 * through the dashboard store, so the saved figure is an equal copy of the
 * one this session pushed, not the same object. -1 when it is gone. */
export function lastIndexOfEqual(list: readonly unknown[] | undefined, item: unknown): number {
  const key = JSON.stringify(item);
  return (list ?? []).map((x) => JSON.stringify(x)).lastIndexOf(key);
}

/**
 * `added` with the newest entry equal (by value) to `oldItem` now holding `newItem`.
 * The same array comes back when nothing matches.
 */
export function remapAddedEntry(added: ChartAddition[], oldItem: ChartAddition["item"], newItem: ChartAddition["item"]): ChartAddition[] {
  const at = lastIndexOfEqual(added.map((e) => e.item), oldItem);
  if (at === -1) return added;
  return added.map((e, i) => (i === at ? ({ ...e, item: newItem } as ChartAddition) : e));
}
