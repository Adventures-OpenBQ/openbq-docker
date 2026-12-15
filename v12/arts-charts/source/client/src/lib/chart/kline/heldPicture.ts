// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// A series' bars that a tick does not touch, kept as a picture.
//
// A trade changes the newest bar. The library still clears a pane and has every series draw every bar on screen
// again: 2,000 candles or volume bars a series, a panel, a tick. Here a series' bars up to the newest two are painted
// once onto a canvas of its own and copied onto the pane after that; only the newest bars are drawn each time.
//
// The picture is good for one exact view of one exact history, named by a key (the bars on screen, the two scales,
// the size, the look) and by the series' own account of how far back its values last changed. It is made only when
// the same key comes round a second time, so a pan or a zoom -- a new key every frame -- draws directly, as before;
// or at once when a bar was added to a view that otherwise stands.
//
// Separate bars (candles, OHLC bars, volume) split cleanly between two bars. A line or an area does not: its pieces
// join, and where they overlap within a pixel the smoothing of one long stroke is not that of two. So a joined
// drawing is ALWAYS drawn in two parts when its newest bar is on screen -- everything left of one pixel column a
// little before the newest bars, and everything right of it, each clipped at that column -- with a picture or
// without. The copy is then the same drawing pixel for pixel (the benchmark's `--held-check` compares them); against
// the line drawn in one stroke it differs by the smoothing of a few pixels at that column, zoomed far out.
//
// On for every chart the plugin makes (registerArtsKline); resetHeldPicture() turns it off (the benchmark's `--no-held`).

import { viewOffset } from "./candles";
import { glPlotReady } from "./glPlot";
import { KEPT_CANVAS } from "./keptCanvas";
import type { Chart } from "klinecharts";

type Picture = HTMLCanvasElement | OffscreenCanvas;
type Ctx = CanvasRenderingContext2D;

/** How far back a series' values changed since its picture was made, kept by the series. */
export interface Dirty {
  /** The earliest bar time (ms) changed; Infinity: none; -Infinity: any. */
  from: number;
  /** Goes up when a change reached into the kept bars: part of the key. */
  epoch: number;
}
export const cleanDirty = (): Dirty => ({ from: -Infinity, epoch: 0 });
/** Note a change at `since` (ms) and after; undefined: anywhere. */
export function noteDirty(dirty: Dirty, since?: number): void {
  dirty.from = since === undefined ? -Infinity : Math.min(dirty.from, since);
}

interface Held { key: string; seen: string; picture: Picture | null; pixels: number; view: string; count: number }

/** Pictures are only kept while they add up to less than this many pixels (4 bytes each): past it a series draws directly. */
const BUDGET_PIXELS = 32e6;
/** Fewer kept bars than this are quicker drawn than copied. */
const MIN_BARS = 64;

let on = false;
let onAdd = true;
let total = 0;
const helds = new WeakMap<object, Held>();
let check: ((a: ImageData, b: ImageData, look: string) => void) | null = null;

/** Turns it on (experimental: see the file's head). */
export function registerHeldPicture(): void { on = true; }
/** Off again (tests). */
export function resetHeldPicture(): void { on = false; check = null; onAdd = true; }
/** Whether a picture is made at once when a bar is added (the benchmark's `held=twice` turns it off, to compare). */
export function setHeldOnAdd(value: boolean): void { onAdd = value; }
/** With a checker, every copy is also drawn directly and the two pictures handed over (the benchmark's `heldcheck`). */
export function setHeldCheck(fn: ((a: ImageData, b: ImageData, look: string) => void) | null): void { check = fn; }

/** Forget a series' picture (the series is gone). */
export function dropHeld(slot: object): void {
  const held = helds.get(slot);
  if (!held) return;
  total -= held.pixels;
  helds.delete(slot);
}

const canvasOf = (w: number, h: number): Picture => {
  if (typeof OffscreenCanvas !== "undefined") return new OffscreenCanvas(w, h);
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  return c;
};

function copy(ctx: Ctx, picture: Picture): void {
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.drawImage(picture, 0, 0);
  ctx.restore();
}

export interface HeldDraw {
  /** What the picture belongs to (the series' state): one picture each. */
  slot: object;
  ctx: Ctx;
  chart: Chart;
  /** Bars in the series' result. */
  count: number;
  /** The bars to draw: [lo, hi). */
  lo: number;
  hi: number;
  xAt: (i: number) => number;
  yAxis: { convertToPixel: (v: number) => number };
  /** Everything about the look that changes the drawing, as text. */
  look: string;
  dirty: Dirty;
  /**
   * For a drawing whose bars join (a line, an area): how far to either side of its x a bar's own mark reaches, in
   * the context's units -- half the line's width, a dot's radius. Such a drawing is split at one pixel column left
   * of the newest bars: the kept part and the newest part are each drawn through that column and clipped at it, so
   * nothing at the join is drawn twice. It is split the same way when it is drawn without a picture, so the two
   * are the same drawing. Undefined for separate bars, which are simply drawn on one side or the other.
   */
  reach?: number;
  /** Draws bars [lo, hi) onto `ctx`. */
  paint: (ctx: Ctx, lo: number, hi: number) => void;
}

/** Draws a series: its kept bars from their picture where there is one, the rest directly. */
export function drawHeld(d: HeldDraw): void {
  const { ctx, lo, hi, count } = d;
  const whole = (): void => d.paint(ctx, lo, hi);
  if (!on || typeof ctx.getTransform !== "function" || !ctx.canvas) return whole();
  if ((globalThis as Record<symbol, unknown>)[KEPT_CANVAS] !== undefined || glPlotReady()) return whole();
  // The newest two bars are drawn each time (a tick changes the newest; the one before closes when a bar is added).
  // The cut falls between two pixel columns: bars that share a column are drawn as one, and must stay on one side.
  let cut = hi;
  if (hi >= count) {
    cut = Math.max(count - 2, lo);
    while (cut > lo && Math.round(d.xAt(cut)) === Math.round(d.xAt(cut - 1))) cut--;
  }
  const w = ctx.canvas.width, h = ctx.canvas.height;
  if (w === 0 || h === 0) return whole();
  const t = ctx.getTransform();
  // Where a joined drawing is split: a whole pixel column left of everything bar `cut` and the bars after it mark;
  // and how far back its newest part starts, so that every piece reaching that column is in it.
  const joined = d.reach !== undefined && cut < hi && cut > lo;
  let column = 0, again = cut;
  if (joined) {
    const edge = d.xAt(cut) - d.reach! - 1;
    column = Math.floor(edge * t.a + t.e);
    if (column <= 0) return whole();
    while (again > lo && d.xAt(again) > edge - d.reach! - 2) again--;
    again = Math.max(again - 1, lo);
  }
  const clipped = (c: Ctx, from: number, to: number, draw: () => void): void => {
    c.save();
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.beginPath();
    c.rect(from, 0, to - from, h);
    c.clip();
    c.setTransform(t);
    draw();
    c.restore();
  };
  const kept = (c: Ctx): void => { if (joined) clipped(c, 0, column, () => d.paint(c, lo, cut + 1)); else d.paint(c, lo, cut); };
  const newest = (c: Ctx): void => {
    if (cut >= hi) return;
    if (joined) clipped(c, column, w, () => d.paint(c, again, hi)); else d.paint(c, cut, hi);
  };
  // Without a picture: separate bars in one go, a joined drawing in its two parts (the same pixels as with one).
  const direct = (): void => { if (joined) { kept(ctx); newest(ctx); } else whole(); };
  if (hi - lo < MIN_BARS || cut - lo < MIN_BARS) return direct();
  const range = (d.yAxis as { getRange?: () => { from: number; to: number; realFrom: number; realTo: number } }).getRange?.();
  const offset = viewOffset(d.chart);
  if (!range || offset === null) return direct(); // the two scales cannot be named: nothing to key a picture on
  // A change that reached into the kept bars: a new picture (the key moves, so it is made the time after this one).
  // A joined picture is drawn through bar `cut`, so it is good only while that bar stands too.
  const standing = d.chart.getDataList()[joined ? cut + 1 : cut]?.timestamp ?? Infinity;
  if (d.dirty.from < standing) { d.dirty.epoch++; d.dirty.from = Infinity; }
  const space = d.chart.getBarSpace();
  const view = `${d.look}|${w}|${h}|${t.a}|${t.d}|${t.e}|${t.f}|${offset}|${space.bar}|${space.gapBar}`;
  const key = `${view}|${d.dirty.epoch}|${count}|${lo}|${hi}|${cut}|`
    + `${range.from}|${range.to}|${range.realFrom}|${range.realTo}|${d.yAxis.convertToPixel(1)}|${d.yAxis.convertToPixel(1000)}`;
  let held = helds.get(d.slot);
  if (!held) helds.set(d.slot, (held = { key: "", seen: "", picture: null, pixels: 0, view: "", count: -1 }));
  if (held.key !== key) {
    // A first sight is perhaps a pan passing through: drawn directly. Not so when the view stands as the picture
    // has it and only a bar was added (every chart of a periodicity at once, as its period turns): the picture is
    // made now, and the series is drawn in full once for the new bar, not twice.
    const added = onAdd && held.picture !== null && held.view === view && count > held.count;
    if (held.seen !== key && !added) { held.seen = key; return direct(); }
    if (total - held.pixels + w * h > BUDGET_PIXELS) return direct();
    let picture = held.picture;
    if (!picture || picture.width !== w || picture.height !== h) {
      picture = held.picture = canvasOf(w, h);
      total += w * h - held.pixels;
      held.pixels = w * h;
    }
    const own = picture.getContext("2d") as Ctx | null;
    if (!own) { held.key = ""; return direct(); }
    own.setTransform(1, 0, 0, 1, 0, 0);
    own.clearRect(0, 0, w, h);
    own.setTransform(t);
    kept(own);
    held.key = key;
    held.view = view;
    held.count = count;
  }
  const compose = (c: Ctx): void => {
    copy(c, held.picture!);
    newest(c);
  };
  compose(ctx);
  if (check) {
    // the same series drawn both ways on canvases of their own, for the checker to compare
    const make = (draw: (c: Ctx) => void): ImageData => {
      const c = canvasOf(w, h).getContext("2d", { willReadFrequently: true }) as Ctx;
      c.setTransform(t);
      draw(c);
      return c.getImageData(0, 0, w, h);
    };
    const drawn = make((c) => { if (joined) { kept(c); newest(c); } else d.paint(c, lo, hi); });
    check(make(compose), drawn, d.look);
    // and how far a joined drawing in its two parts is from the same drawing in one
    if (joined) check(drawn, make((c) => d.paint(c, lo, hi)), `whole:${d.look}`);
  }
}
