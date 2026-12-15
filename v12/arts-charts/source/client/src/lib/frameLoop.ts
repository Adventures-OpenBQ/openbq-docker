// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// One refresh of the display, in two steps: UPDATE, then DRAW.
//
// A display shows a change at its next refresh and no sooner, so everything that arrived since the last one is
// folded into ONE update, and what that update changed is drawn in the SAME refresh. Left to themselves the two
// are a frame apart or more: an update made inside a frame asks for its repaint with requestAnimationFrame, and
// a request made inside a frame is for the next one. Here both steps are asked for together, in order, before
// the frame begins; whatever the update step leaves to be drawn (the chart library computes in promises, which
// settle between the two steps) is drawn by the draw step of the same frame.
//
// The patched chart library asks for its repaints through FRAME_LOOP; an unpatched one uses
// requestAnimationFrame as it always did, and is then a frame behind the update.
//
// A frame begins on requestAnimationFrame, or sooner on hostFrame() where the host says when its display refreshed.

export const FRAME_LOOP = Symbol.for("arts-charts.frameLoop");

/** How long a page that is given no frames (a background tab) waits before the updates are run anyway. */
export const HIDDEN_FRAME_MS = 100;

let updates: (() => void)[] = [];
let draws = new Map<number, () => void>();
let nextDraw = 1;
let asked = false;
let timer: ReturnType<typeof setTimeout> | undefined;

function run(work: () => void): void {
  try {
    work();
  } catch (error) {
    // One card's failure must not take the other cards' frame with it.
    console.error(error);
  }
}

function runUpdates(): void {
  clearTimeout(timer);
  timer = undefined;
  const due = updates;
  updates = [];
  for (const work of due) run(work);
}

function runDraws(): void {
  asked = false;
  const due = draws;
  draws = new Map();
  for (const work of due.values()) run(work);
  // Work left by the draws themselves, or by promises that settled after them, is the next frame's.
  if (updates.length > 0 || draws.size > 0) ask();
}

function ask(): void {
  if (asked) return;
  asked = true;
  // Two requests, so that promises settle between the steps (a single callback would run them back to back).
  requestAnimationFrame(runUpdates);
  requestAnimationFrame(runDraws);
}

/** Run `work` in a task of its own, so that promises settle before it. */
function afterPromises(work: () => void): void {
  if (typeof MessageChannel !== "function") {
    setTimeout(work, 0);
    return;
  }
  const channel = new MessageChannel();
  channel.port1.onmessage = () => {
    channel.port1.close();
    work();
  };
  channel.port2.postMessage(0);
}

/**
 * Begin a frame now, because the page around this one says its display refreshed.
 *
 * A plugin card is a frame of another origin than its host's page, and WebKit gives such a frame fewer animation
 * frames (about a third of them on a 120 Hz display) until the user has touched it. A host that knows this sends
 * the card an event at each refresh of its own display; what is waiting is then updated and drawn on that event,
 * and reaches the screen with the host's next rendering. The frames asked of requestAnimationFrame still come,
 * later, and find nothing left to do. A host that sends no such event changes nothing here.
 */
export function hostFrame(): void {
  if (!asked && updates.length === 0) return;
  runUpdates();
  afterPromises(runDraws);
}

/** Run `work` once in the update step of the next refresh, however often it is asked for before then. The returned function calls it off. */
export function onUpdate(work: () => void): () => void {
  if (!updates.includes(work)) updates.push(work);
  if (typeof requestAnimationFrame === "function") ask();
  // A page that is not being drawn gets no frames: its updates still run, late.
  timer ??= setTimeout(runUpdates, HIDDEN_FRAME_MS);
  return () => {
    const at = updates.indexOf(work);
    if (at >= 0) updates.splice(at, 1);
  };
}

/** Run `work` in the draw step: of this refresh when asked before it, of the next otherwise. Returns an id for cancelDraw. */
export function requestDraw(work: () => void): number {
  const id = nextDraw++;
  draws.set(id, work);
  ask();
  return id;
}

export function cancelDraw(id: number): void {
  draws.delete(id);
}

/** Offer the draw step to the (patched) chart library. Before any chart is made. */
export function registerFrameLoop(): void {
  if (typeof requestAnimationFrame !== "function") return;
  (globalThis as unknown as Record<symbol, unknown>)[FRAME_LOOP] = { request: requestDraw, cancel: cancelDraw };
}

/** Forget everything asked for. For tests, whose fake clocks are taken away with work still waiting on them. */
export function resetFrameLoop(): void {
  clearTimeout(timer);
  timer = undefined;
  updates = [];
  draws = new Map();
  asked = false;
}
