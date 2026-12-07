// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

/** How long a read the card waits on (a streaming card's history, the study registry) may stay unanswered. */
export const READ_DEADLINE_MS = 30_000;

/**
 * `read(signal)`, given up after `ms` (ON-3 T3, ON-5 S1): the signal aborts -- a fetch that takes it is cancelled,
 * a host call that takes none is abandoned -- and the result rejects with `message`, so the caller's own failure
 * path runs. On a host with no call deadline a read that never settles otherwise held the card forever.
 */
export function withDeadline<T>(read: (signal: AbortSignal) => Promise<T>, message: string, ms = READ_DEADLINE_MS): Promise<T> {
  const abort = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const reading = read(abort.signal);
  return Promise.race([reading, new Promise<never>((_, reject) => {
    abort.signal.addEventListener("abort", () => reject(abort.signal.reason));
    timer = setTimeout(() => abort.abort(new Error(message)), ms);
  })]).finally(() => clearTimeout(timer));
}
