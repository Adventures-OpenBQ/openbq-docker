// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import { useEffect, useState } from "react";
import { fetchWidgetPath } from "../lib/dataClient";
import { withDeadline } from "../lib/deadline";
import { logOnce } from "../lib/logger";
import type { CatalogEntry } from "../lib/chart/studyExpression";
import { sessionCache } from "../lib/sessionCache";
import type { BackendConfig } from "../lib/types";

/**
 * Keyed by backend id -- one `ta_registry` fetch per backend for the app's
 * lifetime (see sessionCache), the same discipline as useTradingCalendar and
 * useFiscalYearEnd. The cache's negative hit remembers a failed or unusable
 * fetch ("unavailable"); an array is a landed catalog; unasked is "loading".
 */
const cache = sessionCache<CatalogEntry[]>();

/** Backends whose answer was not a catalog: a definite "no registry", not asked again on a timer (ON-10). */
const noRegistry = new Set<string>();
/** Each backend's one retry loop: the cards waiting on it, told when it lands (ON-10). */
const retrying = new Map<string, Set<() => void>>();

export const __resetTaRegistryCacheForTests = () => { cache.reset(); noRegistry.clear(); retrying.clear(); };

export type TaRegistry = {
  catalog: CatalogEntry[];
  lookup: (name: string) => CatalogEntry | undefined;
  status: "loading" | "ready" | "unavailable";
  /**
   * Forget this backend's catalog and fetch it again (docs/custom-studies.md,
   * Refetch): the picker's "Refresh studies" control, for the operator who
   * has just uploaded a study. Every chart on the backend shares the cache,
   * so one refresh updates them all; each re-renders on its own next tick.
   */
  refresh: () => void;
};

/**
 * ponytail: trusts the shape rather than validating every field of every
 * entry -- `/ta_registry` is this app's own backend (openbb-docker's
 * live-grid), not third-party input, and a malformed entry would surface
 * downstream as a catalog lookup or a render that finds nothing useful on
 * it, not as a crash. Upgrade path: a per-field validator if a bad registry
 * response ever ships in practice.
 */
function parseCatalog(payload: unknown): CatalogEntry[] | null {
  if (!Array.isArray(payload)) return null;
  // v12.3.0 (slice 4): `windows` is the one field this app cannot do without
  // -- parseStudyExpression asks whether a param is in it for every `bd` arg
  // -- so an older backend that does not project it gets an empty list here
  // rather than an `undefined.includes` at the first typed window. The
  // per-param `window` flag is optional in the type, so absent already reads
  // as false and needs no filling in. Same for v12.3.1's presentation
  // fields (`group`, `full`/`title`, `desc`, `description`, `wiki`, and the
  // per-param `label`/`step`): absent is the whole
  // signal, and catalogGroup/catalogTitle supply the degraded reading at the
  // point of use rather than inventing one here.
  return (payload as CatalogEntry[]).map((entry) => ({ ...entry, windows: entry.windows ?? [] }));
}

/**
 * The `/ta_registry` catalog for `backend` (studies addendum §3: the
 * registry is the single source of truth for every indicator's params,
 * pane and defaults). Fetched once and cached for the session; best-effort
 * -- a network failure or an unusable body lands as "unavailable" with an
 * empty catalog, logged once, never thrown, so a card with no studies (or
 * one whose backend serves none) still renders its `indicators`/`macro`
 * params exactly as before.
 */
export function useTaRegistry(backend: BackendConfig | undefined): TaRegistry {
  const [, setTick] = useState(0);
  const key = backend?.id ?? "";

  useEffect(() => {
    if (!backend) return;
    if (cache.get(backend.id) !== undefined) return;
    let cancelled = false;
    void load(backend).then(() => {
      if (!cancelled) setTick((n) => n + 1);
    });
    return () => {
      cancelled = true;
    };
    // `backend` is read above; `key` is its dependency-safe stand-in.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const hit = backend ? cache.get(backend.id) : undefined;
  // A failed read is asked again, 2 s then doubling to a minute, while the card stays "unavailable": it was the
  // session's answer, so a card mounted in an outage placed its studies without the registry for good (ON-8 D5).
  const failed = hit === null && !noRegistry.has(key);
  useEffect(() => {
    if (!backend || !failed) return;
    return awaitRetry(backend, () => setTick((n) => n + 1));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, failed]);
  const catalog = hit ?? [];
  const status: TaRegistry["status"] = !backend ? "unavailable" : hit === undefined ? "loading" : hit === null ? "unavailable" : "ready";
  const lookup = (name: string): CatalogEntry | undefined =>
    catalog.find((entry) => entry.name.toLowerCase() === name.toLowerCase());
  // The first tick shows "loading" (the key is gone); the second lands the
  // answer. Not routed through the effect, whose dependency is the backend
  // id and so does not fire for a refetch of the same backend.
  const refresh = () => {
    if (!backend) return;
    cache.drop(backend.id);
    setTick((n) => n + 1);
    void load(backend).then(() => setTick((n) => n + 1));
  };

  return { catalog, lookup, status, refresh };
}

const RETRY_MS = 2_000;
const MAX_RETRY_MS = 60_000;

// A read that never settles is given up and lands as any failure does, "unavailable" (ON-5 S1).
const read = (backend: BackendConfig) => withDeadline(() => fetchWidgetPath(backend, "ta_registry", {}), "ta_registry timed out after 30 s");

/**
 * A failed catalog asked again, one read per backend however many cards wait on it: the negative hit stands until a
 * usable answer replaces it. True once there is one, or once the answer is a definite "no registry" (nothing to wait
 * for). shortcut: a backend without the route reads as an outage through the hosts' core:data:query (every non-2xx is
 * "unavailable"), so it is retried at the backoff's cap; distinguish it if a host ever passes the status through.
 */
async function retry(backend: BackendConfig): Promise<boolean> {
  if (cache.get(backend.id)) return true; // a Refresh landed it
  const entries = await read(backend).then(parseCatalog, () => undefined);
  if (entries === undefined) return false;
  if (entries === null) { noRegistry.add(backend.id); return true; }
  cache.drop(backend.id);
  await cache.getOrFetch(backend.id, async () => entries);
  return true;
}

/** Wait on the backend's one retry loop, starting it for the first card; the returned function stops waiting. */
function awaitRetry(backend: BackendConfig, landed: () => void): () => void {
  let waiting = retrying.get(backend.id);
  if (waiting === undefined) {
    const cards = new Set<() => void>();
    waiting = cards;
    retrying.set(backend.id, cards);
    let delay = RETRY_MS;
    const again = () => setTimeout(async () => {
      if (cards.size === 0) { retrying.delete(backend.id); return; } // every card has gone
      if (!(await retry(backend))) { delay = Math.min(delay * 2, MAX_RETRY_MS); again(); return; }
      retrying.delete(backend.id);
      cards.forEach((card) => card());
    }, delay);
    again();
  }
  const cards = waiting;
  cards.add(landed);
  return () => void cards.delete(landed);
}

/** One `ta_registry` fetch for `backend`, joined or served from the cache. */
function load(backend: BackendConfig): Promise<CatalogEntry[] | null> {
  return cache.getOrFetch(backend.id, () =>
    read(backend).then(
      (payload) => {
        const entries = parseCatalog(payload);
        if (entries === null) noRegistry.add(backend.id); else noRegistry.delete(backend.id);
        if (entries === null) {
          void logOnce(`ta-registry:${backend.id}`, `unusable ta_registry from ${backend.name}`);
        }
        return entries;
      },
      (err: unknown) => {
        void logOnce(
          `ta-registry:${backend.id}`,
          `ta_registry unavailable from ${backend.name}: ${err instanceof Error ? err.message : String(err)}`,
        );
        return null;
      },
    ),
  );
}
