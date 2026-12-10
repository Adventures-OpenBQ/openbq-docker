// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import { useEffect, useRef, useState } from "react";
import type { ChartsFetch } from "../host";
import { getSeries } from "../lib/chartServer";
import { fetchWidgetPath } from "../lib/dataClient";
import { READ_DEADLINE_MS, withDeadline } from "../lib/deadline";
import { isRecord } from "../lib/isRecord";
import { QUIET_MS, backendAnswered, nudgeDelay, onBackendAnswered } from "../lib/sharedRetry";
import type { BackendConfig } from "../lib/types";
import type { Candle, TickStatus } from "./useTickCache";

const POLL_MS = 60_000;
/** pollMs 0 (a streaming card's one history read): how soon a failed read is asked again, doubling per failure. */
const RETRY_MS = 2_000;
/** The longest wait between polls while they keep failing. */
export const MAX_ERROR_POLL_MS = 15 * 60_000;

/** The wait before the next poll after `failures` failures in a row: `base`, doubling per failure, capped. */
export function pollDelay(base: number, failures: number): number {
  return Math.min(base * 2 ** failures, Math.max(base, MAX_ERROR_POLL_MS));
}

/**
 * One bar's `date` as unix seconds. `/series` sends `2026-09-14T08:00:00Z`
 * for an intraday bar and `2026-09-14` for a daily one; a naked datetime
 * (no `Z`, no offset) is read as UTC -- the same rule useTickCache applies
 * to kdb's stamps, and the only reading that keeps two providers' intraday
 * bars on one axis.
 */
function seconds(date: string): number {
  const naked = date.includes("T") && !/([Zz]|[+-]\d\d:?\d\d)$/.test(date);
  return Math.floor(Date.parse(naked ? `${date}Z` : date) / 1000);
}

/**
 * The `/series` envelope's `bars` as candles: ascending, one per bar time.
 * A row whose date will not parse, or whose open/high/low/close is not a
 * finite number, is dropped rather than drawn at NaN or blanking the chart
 * (volume stays lenient); a duplicate time keeps the LAST row --
 * the chart needs the times unique and ascending, the same
 * discipline the tick cache follows.
 */
export function parseBars(payload: unknown): Candle[] {
  const bars = isRecord(payload) ? payload.bars : null;
  if (!Array.isArray(bars)) return [];
  const byTime = new Map<number, Candle>();
  for (const bar of bars) {
    if (!isRecord(bar)) continue;
    const time = seconds(String(bar.date));
    if (!Number.isFinite(time)) continue;
    const open = Number(bar.open), high = Number(bar.high), low = Number(bar.low), close = Number(bar.close);
    if (![open, high, low, close].every(Number.isFinite)) continue;
    byTime.set(time, { time, open, high, low, close, volume: Number(bar.volume) });
  }
  return [...byTime.values()].sort((a, b) => a.time - b.time);
}

/**
 * The `/series` envelope's `cache` object (v12.4.2): how much of the answer
 * the tick vault served versus EODHD's own history, for the status bar's
 * `barsSource`. `rows_from_vault` and `vault_days` are read loosely --
 * `Number(... ?? 0)` and an array check -- because a backend a version
 * behind this client simply omits `cache` altogether, and an absent field
 * must read as "the vault served nothing" rather than throw.
 */
export type SeriesMeta = {
  rowsFromVault: number; vaultRefused: boolean; vaultDays: string[];
  /**
   * The chart server's composition (live composed bars §1): `live` whether
   * live-grid served the current session (`"partial"`: from after the open,
   * a gap before it), null when the answer does not say -- a backend's own
   * `/series`; `forming` the forming bar's time (unix seconds), else null.
   */
  live: true | "partial" | false | null;
  /** Why `live` is false (user ruling 2026-10-26), null when it is not or the answer does not say. */
  liveReason: "not_covered" | "unavailable" | "no_session" | null;
  /** `"venue"`: today's bars are live and their volume is one venue's trades only (user ruling 2026-10-26). */
  liveVolume: "venue" | null;
  forming: number | null;
  /** A folded answer's source width, and the date of its first bar when it starts later than asked. Present only on a folded answer. */
  sourceWidth?: string | null;
  reachFrom?: string | null;
};

function parseMeta(payload: unknown): SeriesMeta {
  const cache = isRecord(payload) ? payload.cache : null;
  const c = isRecord(cache) ? cache : {};
  // Naive UTC with a space ("2026-10-14 15:05:00"), as the server spells a candle time.
  const forming = typeof c.forming === "string" ? seconds(c.forming.replace(" ", "T")) : NaN;
  return {
    rowsFromVault: Number(c.rows_from_vault ?? 0),
    vaultRefused: c.vault_refused === true,
    vaultDays: Array.isArray(c.vault_days) ? c.vault_days : [],
    live: c.live === true || c.live === false || c.live === "partial" ? c.live : null,
    liveReason: c.live_reason === "not_covered" || c.live_reason === "unavailable" || c.live_reason === "no_session" ? c.live_reason : null,
    liveVolume: c.live_volume === "venue" ? "venue" : null,
    forming: Number.isFinite(forming) ? forming : null,
    // Only a folded answer carries these; leaving them off otherwise keeps every other card's meta as it was.
    ...(typeof c.source_width === "string" ? { sourceWidth: c.source_width } : {}),
    ...(typeof c.reach_from === "string" ? { reachFrom: c.reach_from } : {}),
  };
}

/**
 * The chart's bars over the live-grid's `/series`, which proxies
 * openbb-api's history for the named provider (v12.3.1 ruling: a chart has
 * ONE source, and EODHD means the bars as well as the indicators).
 *
 * REST, not a socket: `/series` is a plain GET and EODHD's history is not a
 * live feed, so the plane is polled rather than subscribed. `enabled` is
 * false in local mode and nothing is fetched at all -- the kdb tick socket
 * is the chart's plane there, and this hook stays idle beside it.
 *
 * A failed poll KEEPS the last candles: a chart that empties itself on one
 * bad minute is worse than a chart carrying a stale last bar and saying so
 * through `error` and the status dot.
 *
 * `meta` mirrors `error`: null on error, and before the first response
 * lands -- there is no vault coverage to report yet either way.
 *
 * ponytail: a fixed 60s poll, not a conditional one that stops outside the
 * session. Upgrade path: gate it on the exchange calendar once someone
 * counts the requests and minds.
 */
export function useSeriesBars({
  backend, symbol, interval, provider, start, end, enabled, pollMs = POLL_MS, chartsFetch, session, barStart,
}: {
  backend: BackendConfig;
  symbol: string;
  interval: string;
  provider: string;
  start: string;
  end: string;
  enabled: boolean;
  /** 0: ask until one answer lands, then stop (a streaming card's history). */
  pollMs?: number;
  /** Ask the chart server's composed `/series` through the host's `chartsFetch` instead of the backend's (a live card, §5). */
  chartsFetch?: ChartsFetch;
  /** The card's session, sent when given: the chart server's seam depends on it (step 1 ruling 2). */
  session?: string;
  /** The bar start; sent as `bar_start` only when "clock" (absent and "open" ask as before). */
  barStart?: string;
}): { candles: Candle[]; status: TickStatus; error: string | null; meta: SeriesMeta | null } {
  const [candles, setCandles] = useState<Candle[]>([]);
  const [status, setStatus] = useState<TickStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  // The vault/history split off the last successful response's `cache`;
  // null on error or before the first response, same as `error` reads null
  // on a plane that has never spoken -- there is no coverage to report yet.
  const [meta, setMeta] = useState<SeriesMeta | null>(null);
  // The symbol and interval the current candles were fetched for, so a
  // switch clears them instead of leaving AAPL's bars under MSFT's header
  // for as long as the new request takes (useTickCache's own rule).
  const stream = useRef<string | null>(null);
  // The latest `backend`, read by `load` without being an effect dep (see
  // below). Assigning a ref on every render is safe outside an effect: it
  // never schedules work, so it cannot race the read.
  const backendRef = useRef(backend);
  backendRef.current = backend;
  // Bumped once per `load` call; a response is applied only if it is still
  // the newest one in flight. Without this, poll N+1 landing before poll N
  // (a slow request overtaken by a faster later one) would let N overwrite
  // it with older bars.
  const seq = useRef(0);
  // ON-4 V4: `pollMs` is read through a ref, so a change of it (the stream going live switches a live card to 0)
  // re-times the loop below instead of restarting it -- the restart dropped the read in flight, or forgot the
  // answer, and every load read `series` twice with the same arguments.
  const pollRef = useRef(pollMs);
  pollRef.current = pollMs;
  const retime = useRef<() => void>(() => {});
  const seenPoll = useRef(pollMs);

  useEffect(() => {
    const key = `${symbol} ${interval}`;
    if (stream.current !== null && stream.current !== key) setCandles([]);
    stream.current = key;

    if (!enabled || symbol === "") {
      setStatus("idle");
      // An idle plane reports nothing: a card that errored under EODHD and
      // then switched back to local must not carry that message into the
      // status dot's tooltip for the rest of its life.
      setError(null);
      // Nor does it keep bars: a poll paused for a stream comes back for another
      // view, and its old answer (frozen at the handover) is not that view's.
      setCandles((c) => (c.length === 0 ? c : []));
      setMeta(null);
      return;
    }
    let cancelled = false;
    setStatus("connecting");

    // "used" when its answer was applied, "failed" on failure; a superseded or
    // cancelled response is "dropped": no failure, so it never stretches the next
    // wait, and no answer, so a one-shot read still asks again.
    const load = async (): Promise<"used" | "failed" | "dropped"> => {
      const id = ++seq.current;
      // A one-shot read that never settled held `busy`, so the card never asked again: it has a deadline, after
      // which it counts as a failure and is asked again under the backoff (ON-3 T3).
      try {
        const query = { symbol, interval, provider, start, end, ...(session === undefined ? {} : { session }), ...(barStart === "clock" ? { bar_start: "clock" } : {}) };
        const read = (signal?: AbortSignal) => chartsFetch ? getSeries(chartsFetch, query, signal) : fetchWidgetPath(backendRef.current, "series", query);
        const payload = pollRef.current === 0
          ? await withDeadline(read, `history read timed out after ${READ_DEADLINE_MS / 1000} s`)
          : await read();
        if (cancelled || id !== seq.current) return "dropped";
        setCandles(parseBars(payload));
        setMeta(parseMeta(payload));
        setError(null);
        setStatus("live");
        // The chart server's answer too: it composes from this backend (ON-12 O1a).
        backendAnswered(backendRef.current.id);
        return "used";
      } catch (err) {
        if (cancelled || id !== seq.current) return "dropped";
        setError(err instanceof Error ? err.message : String(err));
        setMeta(null);
        setStatus("error");
        return "failed";
      }
    };

    // Backoff on failure (2026-09-30): the interval still ticks every pollMs,
    // but after a failed poll the next ones are skipped until pollDelay has
    // passed -- doubling per failure up to MAX_ERROR_POLL_MS -- and a success
    // returns to every pollMs. A fixed poll meant a board whose backend was
    // failing (an EODHD key over quota) asked again every minute per card for
    // as long as it stayed open. The interval, not a chain of timeouts, so a
    // request that never answers cannot stop the polling.
    let failures = 0;
    let nextAt = 0;
    let answered = false;
    // A one-shot read's 2 s tick skips while its read is in flight, so a slow history is asked once, not once per
    // tick. Timed polls keep overlapping as before; a host call that never answers is ended by the host's own timeout.
    let busy = false;
    const poll = async () => {
      const startedAt = Date.now();
      const every = pollRef.current || RETRY_MS;
      if (startedAt < nextAt || (pollRef.current === 0 && (answered || busy))) return;
      busy = true;
      const result = await load();
      busy = false;
      if (cancelled) return;
      // A failed read (an outage's, after an earlier answer) makes the history unanswered again, so the stream going
      // live after it reads at once (ON-8 D3).
      answered = result === "used" || (answered && result === "dropped");
      const ok = result !== "failed";
      failures = ok ? 0 : failures + 1;
      // From when this poll STARTED, which is on the interval's own grid, so
      // the next allowed poll lands on a tick rather than one tick late.
      nextAt = failures === 0 ? 0 : startedAt + pollDelay(every, failures);
    };
    let timer: ReturnType<typeof setInterval> | undefined;
    const tick = () => { clearInterval(timer); timer = setInterval(() => void poll(), pollRef.current || RETRY_MS); };
    // A new base reads at once, unless a read is out (or, one-shot, already answered: poll checks): the old base's
    // backoff is dropped, or a failed timed read then the stream live waited out 60 s (ON-4 round 1, defect C's gap).
    retime.current = () => { nextAt = 0; tick(); if (!busy) void poll(); };
    // The backend answering another read (or its stream going live) ends a backoff: asked again in a second or two,
    // not after up to MAX_ERROR_POLL_MS (ON-12 O1a).
    // Once per run of answers while failing, and not while a read is out: a read that fails for good beside answering
    // ones was otherwise read at their rate (ON-12 fix round 1, I1). A run after a quiet spell -- the backend coming
    // back -- nudges again (re-review 1), as sharedRetry's loops do.
    let nudged: ReturnType<typeof setTimeout> | undefined;
    let heard = -Infinity;
    const stopNudge = onBackendAnswered(backend.id, () => {
      if (failures === 0 || busy) return;
      const fresh = Date.now() - heard >= QUIET_MS;
      heard = Date.now();
      if (fresh) nudged = setTimeout(() => { nextAt = 0; void poll(); }, nudgeDelay());
    });
    void poll();
    tick();
    return () => {
      cancelled = true;
      clearInterval(timer);
      clearTimeout(nudged);
      stopNudge();
      retime.current = () => {};
    };
    // `backend` itself is deliberately NOT a dep: Connections can hand this
    // hook a freshly-allocated but equal `BackendConfig` on every render,
    // and keying on its identity would refetch and restart the poll timer
    // on every such render instead of once a minute. The primitives below
    // are what fetchWidgetPath actually reads off it -- baseUrl for the
    // request, the rest for auth -- so those are what should restart the
    // request; `backendRef` carries the current object into `load` without
    // being in the dep array.
  }, [
    backend.id, backend.baseUrl, backend.headerName, backend.headerValue, backend.authLocation,
    symbol, interval, provider, start, end, enabled, chartsFetch, session, barStart,
  ]);
  useEffect(() => {
    if (seenPoll.current === pollMs) return;
    seenPoll.current = pollMs;
    retime.current();
  }, [pollMs]);

  return { candles, status, error, meta };
}
