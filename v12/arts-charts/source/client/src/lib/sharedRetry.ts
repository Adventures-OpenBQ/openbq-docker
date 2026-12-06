// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/**
 * Failed reads asked again: one loop per key however many cards wait on it (ON-10), and the "backend is back"
 * signal that cuts a pending wait on a backend short, once per run of answers (ON-12 O1a).
 */

const RETRY_MS = 2_000;
const MAX_RETRY_MS = 60_000;
/** Answers closer together than this are one run: a run nudges once, and a new run after a quiet spell (a recovery). */
export const QUIET_MS = 15_000;
/** A nudged wait is cut to this, plus up to as much again at random: the cards on a backend do not all ask in one tick. */
const NUDGE_MS = 1_000;

const answered = new Map<string, Set<() => void>>();

/** The wait after a nudge. */
export const nudgeDelay = (): number => NUDGE_MS + Math.random() * NUDGE_MS;

/** Be told when `backendId` answers a read or its stream goes live; the returned function stops it. */
export function onBackendAnswered(backendId: string, nudge: () => void): () => void {
  let set = answered.get(backendId);
  if (set === undefined) { set = new Set(); answered.set(backendId, set); }
  const own = set;
  own.add(nudge);
  return () => { own.delete(nudge); if (own.size === 0 && answered.get(backendId) === own) answered.delete(backendId); };
}

/** Evidence that `backendId` is serving again (a 2xx read, a stream gone live): waits on it may be cut short. */
export function backendAnswered(backendId: string): void {
  answered.get(backendId)?.forEach((nudge) => nudge());
}

type Loop = { cards: Set<(value: unknown) => void>; attempt: () => Promise<unknown>; stop: () => void };
const loops = new Map<string, Loop>();

/**
 * Wait on the one retry loop for `key`, starting it for the first card: `attempt` is tried at 2 s, doubling to a
 * minute, until it gives something other than undefined, which every waiting card is handed. The newest card's
 * `attempt` is the one tried, so a backend edited while the loop runs is asked with its new settings. The returned
 * function stops waiting; a loop nobody waits on ends at its next try.
 */
export function awaitRetry<T>(key: string, backendId: string, attempt: () => Promise<T | undefined>, landed: (value: T) => void): () => void {
  let loop = loops.get(key);
  if (loop === undefined) {
    let delay = RETRY_MS;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let busy = false;
    let heard = -Infinity;
    const schedule = (ms: number) => { clearTimeout(timer); timer = setTimeout(() => void run(), ms); };
    // One nudge per run of answers, and the backoff keeps doubling: a live card's history answers every 5 s, so a key
    // that fails for good was asked at that rate when each answer nudged it (ON-12 fix round 1, I1). A run that starts
    // after a quiet spell is new evidence -- the backend coming back -- where one route answering on is not (re-review 1).
    const unsubscribe = onBackendAnswered(backendId, () => {
      if (busy) return; // the try under way is the answer; the run's next answer may still nudge
      const fresh = Date.now() - heard >= QUIET_MS;
      heard = Date.now();
      if (fresh) schedule(nudgeDelay());
    });
    const own: Loop = {
      cards: new Set(),
      attempt,
      stop: () => { clearTimeout(timer); unsubscribe(); if (loops.get(key) === own) loops.delete(key); },
    };
    const run = async () => {
      if (own.cards.size === 0) { own.stop(); return; }
      busy = true;
      const value = await own.attempt();
      busy = false;
      if (value === undefined) { delay = Math.min(delay * 2, MAX_RETRY_MS); schedule(delay); return; }
      own.stop();
      own.cards.forEach((card) => card(value));
    };
    loops.set(key, own);
    loop = own;
    schedule(delay);
  }
  loop.attempt = attempt;
  const cards = loop.cards;
  const card = landed as (value: unknown) => void;
  cards.add(card);
  return () => void cards.delete(card);
}

export const __resetSharedRetryForTests = () => { loops.forEach((loop) => loop.stop()); loops.clear(); answered.clear(); };
