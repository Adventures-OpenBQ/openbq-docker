// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// A canvas that is only painted when what would be drawn on it has changed.
//
// KLineChart repaints every canvas of a chart on every data update: each pane's plot, its overlay, each axis and its
// overlay, the time axis, the separators -- about a dozen a card, of which a live tick changes two or three. Every
// repainted canvas is one the browser has to take in again, whatever was drawn on it. So a repaint is first RECORDED:
// the drawing calls are listed instead of made, and the list is compared with the one that is on the canvas. The same
// list paints nothing; a different one is then played onto the canvas.
//
// The patched library asks for this through a global (KEPT_CANVAS), once per canvas; an unpatched library never
// asks, and draws as it always did.
//
// EXPERIMENTAL, and off unless a host calls registerKeptCanvas() before it makes a chart. What it saves is the
// browser's work on a canvas nothing was drawn on, which a machine without a GPU does not show (it composites every
// canvas every frame whatever was drawn): the frame benchmark's `--kept` runs with it, for a run on real hardware.

export const KEPT_CANVAS = Symbol.for("arts-charts.keptCanvas");

// While a repaint is recorded nothing is CALLED on the canvas's own context but reads (measureText, a gradient made):
// the browser lists a save, a transform or a clip for the canvas just as it lists a fill, and a canvas with anything
// listed is taken in again. Properties (the font a text is then measured in) are set as they come, and put back when
// the recording ends, so the list is played onto the state the repaint began in. A property READ after a restore
// during a recording is therefore the value last set, not the restored one: no drawing in this package or the library
// reads one there.
/** Calls whose pixels come from somewhere else: the same arguments do not mean the same picture, so such a list is never kept. */
const FOREIGN = new Set(["drawImage", "putImageData", "createPattern"]);
/** Calls that change nothing: made, not recorded. */
const reads = (name: string): boolean => name.startsWith("get") || name.startsWith("is") || name.startsWith("create") || name === "measureText";

/** A repaint of more entries than this is a plot, which changes whenever it is drawn: recording it buys nothing. */
const HEAVY = 1200;
/** ...so it is drawn directly this many times before one repaint is recorded again. */
const DIRECT_RUN = 30;

type Real = Record<string, unknown>;
interface Recorder { $real: Real; $ops: unknown[]; $foreign: boolean; $before: Map<string, unknown> }

const protos = new WeakMap<object, object>();
const setters = new Map<string, string>();

/** An object with the context's own methods and properties, which lists the calls made on it (see the file's head). */
function recorderProto(of: object): object {
  let proto = protos.get(of);
  if (proto !== undefined) return proto;
  proto = {};
  const seen = new Set<string>();
  for (let p: object | null = of; p !== null && p !== Object.prototype; p = Object.getPrototypeOf(p) as object | null) {
    for (const name of Object.getOwnPropertyNames(p)) {
      if (name === "constructor" || seen.has(name)) continue;
      seen.add(name);
      const d = Object.getOwnPropertyDescriptor(p, name)!;
      if (typeof d.value === "function") {
        const foreign = FOREIGN.has(name), read = reads(name);
        Object.defineProperty(proto, name, {
          value(this: Recorder, ...args: unknown[]): unknown {
            if (foreign) this.$foreign = true;
            if (read) return (this.$real[name] as (...a: unknown[]) => unknown)(...args);
            this.$ops.push(name, args);
            return undefined;
          },
        });
      } else if (d.get !== undefined) {
        const key = `=${name}`;
        setters.set(key, name);
        Object.defineProperty(proto, name, {
          get(this: Recorder): unknown { return this.$real[name]; },
          set(this: Recorder, value: unknown) {
            if (!this.$before.has(name)) this.$before.set(name, this.$real[name]);
            this.$ops.push(key, value);
            this.$real[name] = value;
          },
        });
      }
    }
  }
  protos.set(of, proto);
  return proto;
}

function sameValue(a: unknown, b: unknown): boolean {
  if (Object.is(a, b)) return true;
  if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (!sameValue(a[i], b[i])) return false;
  return true;
}

function sameOps(a: unknown[], b: unknown[]): boolean {
  if (a.length !== b.length) return false;
  for (let i = 0; i < a.length; i++) if (!sameValue(a[i], b[i])) return false;
  return true;
}

function play(real: Real, ops: unknown[]): void {
  for (let i = 0; i < ops.length; i += 2) {
    const name = ops[i] as string;
    const prop = name.charCodeAt(0) === 61 /* = */ ? setters.get(name) : undefined;
    if (prop !== undefined) real[prop] = ops[i + 1];
    else (real[name] as (...a: unknown[]) => unknown)(...(ops[i + 1] as unknown[]));
  }
}

// A font that arrives after a text was drawn changes its glyphs under the same call: everything is painted again.
let epoch = 0;
let watching = false;
function watchFonts(): void {
  if (watching || typeof document === "undefined") return;
  watching = true;
  document.fonts?.addEventListener?.("loadingdone", () => { epoch += 1; });
}

export interface KeptCanvas {
  /** The context to draw one repaint on. `cleared`: the canvas lost its pixels since the last repaint (a resize). */
  begin: (cleared: boolean) => CanvasRenderingContext2D;
  /** The repaint is over. True when the canvas was painted, false when it already showed this. */
  end: () => boolean;
}

export function keptCanvas(context: CanvasRenderingContext2D): KeptCanvas {
  watchFonts();
  const real = context as unknown as Real;
  const recorder = Object.create(recorderProto(Object.getPrototypeOf(context) as object)) as Recorder;
  recorder.$real = real;
  recorder.$ops = [];
  recorder.$foreign = false;
  recorder.$before = new Map();
  /** The list the canvas shows, or null when that is not known. */
  let shown: unknown[] | null = null;
  let shownEpoch = epoch;
  let direct = 0;
  let recording = false;
  return {
    begin: (cleared) => {
      if (cleared || shownEpoch !== epoch) shown = null;
      if (direct > 0) {
        direct -= 1;
        shown = null;
        recording = false;
        return context;
      }
      recording = true;
      recorder.$ops = [];
      recorder.$foreign = false;
      return recorder as unknown as CanvasRenderingContext2D;
    },
    end: () => {
      if (!recording) return true;
      recording = false;
      const ops = recorder.$ops;
      recorder.$ops = [];
      for (const [name, value] of recorder.$before) real[name] = value;
      recorder.$before.clear();
      const same = shown !== null && sameOps(shown, ops);
      if (!same) play(real, ops);
      shown = recorder.$foreign ? null : ops;
      shownEpoch = epoch;
      if (ops.length > HEAVY) { direct = DIRECT_RUN; shown = null; }
      return !same;
    },
  };
}

/** Offer kept canvases to the (patched) library. Before any chart is made: a canvas asks once, when it is made. */
export function registerKeptCanvas(): void {
  (globalThis as unknown as Record<symbol, unknown>)[KEPT_CANVAS] = keptCanvas;
}
