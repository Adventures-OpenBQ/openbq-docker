// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// The price layers (candles, bars, lines, dots) drawn by the graphics card.
//
// A 2D canvas takes one call per rectangle or line piece, and the browser lists, sorts and rasterises each: tens of
// thousands a frame on a dozen charts. Here a layer is ONE draw: every rectangle and line piece is a row in a buffer,
// and the card draws them all as instances of one quad, with the edges smoothed in the shader as the 2D canvas
// smooths them. The picture is then copied onto the chart's own canvas, so it sits between the grid below and the
// overlays above exactly as the 2D drawing did.
//
// ONE WebGL2 context serves every chart on the page: a browser allows about sixteen, and a dozen cards of three panes
// would want thirty-six. Its canvas is never on the page; it grows to the largest plot it has been asked for.
//
// EXPERIMENTAL, and off unless a host calls registerGlPlot() before a chart draws. Without WebGL2, while the context
// is lost, or with the kept canvas on (a recorded copy would be played back after the picture had changed), glLayer()
// answers null and the caller draws in 2D as it always did.

import { KEPT_CANVAS } from "./keptCanvas";

/** One layer being put together: rectangles and line pieces in the 2D context's own units, drawn by `flush`. */
export interface GlLayer {
  /** A filled rectangle, as fillRect. */
  rect: (x: number, y: number, w: number, h: number, color: string) => void;
  /** A line piece of `width` with round ends (a run of them joins round); zero length is a dot of that diameter. */
  seg: (x0: number, y0: number, x1: number, y1: number, width: number, color: string) => void;
  /** Draws what was added and copies it onto the 2D context. */
  flush: () => void;
}

type GlCanvas = HTMLCanvasElement | OffscreenCanvas;

const VERT = `#version 300 es
layout(location=0) in vec2 aCorner;
layout(location=1) in vec4 aAB;
layout(location=2) in float aR;
layout(location=3) in vec4 aColor;
uniform vec2 uView;
uniform vec4 uXf;
out vec2 vP;
flat out vec4 vAB;
flat out float vR;
flat out vec4 vColor;
void main() {
  vec2 a = aAB.xy * uXf.xy + uXf.zw, b = aAB.zw * uXf.xy + uXf.zw;
  float r = aR < 0.0 ? -1.0 : aR * uXf.x;
  float pad = max(r, 0.0) + 1.0;
  vec2 p = mix(min(a, b) - pad, max(a, b) + pad, aCorner);
  vP = p; vAB = vec4(a, b); vR = r; vColor = aColor;
  gl_Position = vec4(p.x / uView.x * 2.0 - 1.0, 1.0 - p.y / uView.y * 2.0, 0.0, 1.0);
}`;

// Coverage, not a hard edge: a rectangle covers the part of each pixel it overlaps (what a 2D canvas does for an
// axis-aligned fill), a line piece fades over the pixel at its rim.
const FRAG = `#version 300 es
precision highp float;
in vec2 vP;
flat in vec4 vAB;
flat in float vR;
flat in vec4 vColor;
out vec4 o;
void main() {
  float c;
  if (vR < 0.0) {
    vec2 lo = min(vAB.xy, vAB.zw), hi = max(vAB.xy, vAB.zw);
    vec2 cov = clamp(min(vP + 0.5, hi) - max(vP - 0.5, lo), 0.0, 1.0);
    c = cov.x * cov.y;
  } else {
    vec2 pa = vP - vAB.xy, ba = vAB.zw - vAB.xy;
    float l = dot(ba, ba);
    float h = l > 0.0 ? clamp(dot(pa, ba) / l, 0.0, 1.0) : 0.0;
    c = clamp(vR + 0.5 - length(pa - ba * h), 0.0, 1.0);
  }
  o = vec4(vColor.rgb * vColor.a, vColor.a) * c;
}`;

/** Bytes a row: ax, ay, bx, by, r as floats (r < 0: a rectangle from a to b), then r, g, b, a as bytes. */
const ROW = 24;

// --- colours ---------------------------------------------------------------------------------------------------

const colors = new Map<string, number>();
let scratch: { fillStyle: string | CanvasGradient | CanvasPattern } | null | undefined;

const byte = (v: number): number => Math.max(0, Math.min(255, Math.round(v)));
const pack = (r: number, g: number, b: number, a: number): number => (byte(a * 255) << 24 | byte(b) << 16 | byte(g) << 8 | byte(r)) >>> 0;

function parse(color: string): number | null {
  const hex = /^#([0-9a-f]{3,8})$/i.exec(color)?.[1];
  if (hex !== undefined && hex.length !== 5 && hex.length !== 7) {
    const wide = hex.length < 6 ? [...hex].map((c) => c + c).join("") : hex;
    const n = (i: number): number => parseInt(wide.slice(i, i + 2), 16);
    return pack(n(0), n(2), n(4), wide.length === 8 ? n(6) / 255 : 1);
  }
  const m = /^rgba?\(\s*([\d.]+)\s*,\s*([\d.]+)\s*,\s*([\d.]+)\s*(?:,\s*([\d.]+)\s*)?\)$/i.exec(color);
  return m ? pack(+m[1]!, +m[2]!, +m[3]!, m[4] === undefined ? 1 : +m[4]) : null;
}

/** A CSS colour as one little-endian r, g, b, a word. Anything the two patterns do not read is asked of a 2D canvas, which answers in one of them. */
export function rgba(color: string): number {
  let v = colors.get(color);
  if (v !== undefined) return v;
  let got = parse(color);
  if (got === null) {
    if (scratch === undefined) {
      try { scratch = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d"); } catch { scratch = null; }
    }
    if (scratch) {
      scratch.fillStyle = "#000000";
      scratch.fillStyle = color;
      got = typeof scratch.fillStyle === "string" ? parse(scratch.fillStyle) : null;
    }
  }
  v = got ?? pack(136, 136, 136, 1);
  if (colors.size > 4096) colors.clear();
  colors.set(color, v);
  return v;
}

// --- the stage ---------------------------------------------------------------------------------------------------

interface Stage {
  canvas: GlCanvas;
  gl: WebGL2RenderingContext;
  lost: boolean;
  uView: WebGLUniformLocation | null;
  uXf: WebGLUniformLocation | null;
}

let make: (() => GlCanvas) | null = null;
let stage: Stage | null | undefined; // undefined: not tried yet; null: no WebGL2 here

let bytes = new ArrayBuffer(ROW * 4096);
let floats = new Float32Array(bytes);
let words = new Uint32Array(bytes);
let count = 0;
let rects = 0;
let target: CanvasRenderingContext2D | null = null;

function setUp(s: Stage): boolean {
  const { gl } = s;
  const shader = (type: number, source: string): WebGLShader | null => {
    const sh = gl.createShader(type);
    if (!sh) return null;
    gl.shaderSource(sh, source);
    gl.compileShader(sh);
    return gl.getShaderParameter(sh, gl.COMPILE_STATUS) ? sh : null;
  };
  const vs = shader(gl.VERTEX_SHADER, VERT), fs = shader(gl.FRAGMENT_SHADER, FRAG), program = gl.createProgram();
  if (!vs || !fs || !program) return false;
  gl.attachShader(program, vs);
  gl.attachShader(program, fs);
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return false;
  gl.useProgram(program);
  s.uView = gl.getUniformLocation(program, "uView");
  s.uXf = gl.getUniformLocation(program, "uXf");
  gl.bindVertexArray(gl.createVertexArray());
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer()); // the rows; stays bound
  const rowAttr = (at: number, size: number, type: number, normalized: boolean, offset: number): void => {
    gl.enableVertexAttribArray(at);
    gl.vertexAttribPointer(at, size, type, normalized, ROW, offset);
    gl.vertexAttribDivisor(at, 1);
  };
  rowAttr(1, 4, gl.FLOAT, false, 0);
  rowAttr(2, 1, gl.FLOAT, false, 16);
  rowAttr(3, 4, gl.UNSIGNED_BYTE, true, 20);
  gl.enable(gl.BLEND);
  gl.enable(gl.SCISSOR_TEST);
  gl.clearColor(0, 0, 0, 0);
  return true;
}

function open(): Stage | null {
  if (!make) return null;
  try {
    const canvas = make();
    const gl = canvas.getContext("webgl2", { alpha: true, premultipliedAlpha: true, antialias: false, depth: false, stencil: false }) as WebGL2RenderingContext | null;
    if (!gl) return null;
    const s: Stage = { canvas, gl, lost: false, uView: null, uXf: null };
    canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); s.lost = true; });
    canvas.addEventListener("webglcontextrestored", () => { s.lost = !setUp(s); });
    return setUp(s) ? s : null;
  } catch {
    return null;
  }
}

function row(): number {
  if ((count + 1) * ROW > bytes.byteLength) {
    const grown = new ArrayBuffer(bytes.byteLength * 2);
    new Uint8Array(grown).set(new Uint8Array(bytes));
    bytes = grown; floats = new Float32Array(bytes); words = new Uint32Array(bytes);
  }
  return count++ * 6;
}

const layer: GlLayer = {
  rect(x, y, w, h, color) {
    const at = row();
    rects++;
    floats[at] = x; floats[at + 1] = y; floats[at + 2] = x + w; floats[at + 3] = y + h; floats[at + 4] = -1;
    words[at + 5] = rgba(color);
  },
  seg(x0, y0, x1, y1, width, color) {
    const at = row();
    floats[at] = x0; floats[at + 1] = y0; floats[at + 2] = x1; floats[at + 3] = y1; floats[at + 4] = width / 2;
    words[at + 5] = rgba(color);
  },
  flush() {
    const ctx = target, s = stage, n = count, lines = rects === 0;
    target = null; count = 0; rects = 0;
    if (!ctx || !s || s.lost || n === 0) return;
    const { gl, canvas } = s;
    const w = ctx.canvas.width, h = ctx.canvas.height;
    if (w === 0 || h === 0) return;
    if (canvas.width < w || canvas.height < h) {
      canvas.width = Math.max(canvas.width, w);
      canvas.height = Math.max(canvas.height, h);
    }
    // the top-left w x h of the stage (GL counts rows from the bottom)
    gl.viewport(0, canvas.height - h, w, h);
    gl.scissor(0, canvas.height - h, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT);
    const t = ctx.getTransform(); // the library scales its canvases by the device pixel ratio; the rows are in its units
    gl.uniform2f(s.uView, w, h);
    gl.uniform4f(s.uXf, t.a, t.d, t.e, t.f);
    // Rectangles go one over the other in the order given, as on a 2D canvas (neighbouring candles share a pixel
    // column when zoomed far out). The pieces of a line overlap at every joint, where a see-through colour laid twice
    // would show as a darker bead: of those the most is kept, not the sum.
    gl.blendEquation(lines ? gl.MAX : gl.FUNC_ADD);
    gl.blendFunc(gl.ONE, lines ? gl.ONE : gl.ONE_MINUS_SRC_ALPHA);
    gl.bufferData(gl.ARRAY_BUFFER, new Uint8Array(bytes, 0, n * ROW), gl.STREAM_DRAW);
    gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, n);
    ctx.save();
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(canvas, 0, 0, w, h, 0, 0, w, h);
    ctx.restore();
  },
};

/**
 * A layer to draw onto `ctx` with, or null where this drawing is not to be had (not registered, no WebGL2, context
 * lost, kept canvas on): the caller then draws in 2D. One layer at a time: add, then flush, before asking again.
 */
export function glLayer(ctx: CanvasRenderingContext2D): GlLayer | null {
  if (!make) return null;
  if ((globalThis as Record<symbol, unknown>)[KEPT_CANVAS] !== undefined) return null;
  if (!glPlotReady()) return null;
  target = ctx;
  count = 0;
  rects = 0;
  return layer;
}

/** Whether a layer is to be had now: registered, WebGL2 there, the context not lost. Opens the stage if it was not. */
export function glPlotReady(): boolean {
  if (!make) return false;
  if (stage === undefined) stage = open();
  return stage !== null && !stage.lost && !stage.gl.isContextLost();
}

/** The rows added to the open layer (tests). */
export function glRows(): { floats: Float32Array; words: Uint32Array; count: number } {
  return { floats, words, count };
}

/**
 * Turns the drawing on. `canvas` makes the stage's canvas (tests); by default one that is never on the page.
 * Experimental: see the file's head.
 */
export function registerGlPlot(canvas?: () => GlCanvas): void {
  make = canvas ?? (() => (typeof OffscreenCanvas === "undefined" ? document.createElement("canvas") : new OffscreenCanvas(1, 1)));
  stage = undefined;
}

/** Off again, and the stage forgotten (tests). */
export function resetGlPlot(): void {
  make = null;
  stage = undefined;
  count = 0;
  rects = 0;
  target = null;
}
