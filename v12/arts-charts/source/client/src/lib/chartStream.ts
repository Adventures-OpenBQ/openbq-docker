// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
// The card's core:data:stream reader: the host's two msg:custom events in, one immutable view out.
// Wire: the chart server's /arts_chart_ws (server stream.py), relayed by the host in batches.
import type { Candle } from "../hooks/useTickCache";
import { applyDelta, parsePanes, type StudyPane } from "../hooks/useStudySeries";

export type StreamState = "connecting" | "live" | "retrying" | "closed";
const STATES: readonly unknown[] = ["connecting", "live", "retrying", "closed"];

export type ChartStreamView = {
  /** The last stream-status; null before the host has said anything. */
  state: StreamState | null;
  /** This socket's live candles, ascending; null until a snapshot, and after `unavailable`. */
  candles: Candle[] | null;
  /** The server has no live candles for this card on this socket: candles poll, studies stay. */
  candlesUnavailable: boolean;
  complete: boolean;
  truncated: boolean;
  /** list:1's study panes; null until a `series`, and after one that names a bars failure (the card polls them). */
  studies: StudyPane[] | null;
};

export type ChartStream = {
  read(): ChartStreamView;
  subscribe(listener: () => void): () => void;
  /** One msg:custom content. */
  receive(content: unknown): void;
  /** The card's params changed: drop what the old socket sent; nothing is servable until the next socket's `connecting`. */
  invalidate(): void;
  /** The params came back to the ones the current socket was opened with (a refused write): its view and messages return. */
  resume(): void;
};

const EMPTY: ChartStreamView = { state: null, candles: null, candlesUnavailable: false, complete: true, truncated: false, studies: null };

type Message = Record<string, unknown>;
const isObject = (value: unknown): value is Message => typeof value === "object" && value !== null && !Array.isArray(value);
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value);

function candleRows(value: unknown): Candle[] | null {
  if (!Array.isArray(value)) return null;
  const rows: Candle[] = [];
  for (const c of value) {
    if (!isObject(c) || ![c.time, c.open, c.high, c.low, c.close].every(finite)) return null;
    rows.push({ time: c.time as number, open: c.open as number, high: c.high as number, low: c.low as number, close: c.close as number, volume: finite(c.volume) ? c.volume : 0 });
  }
  return rows;
}

function candles(view: ChartStreamView, m: Message): ChartStreamView {
  if (view.candlesUnavailable) return view; // nothing of kind candles follows it on this socket
  if (m.type === "unavailable") return { ...view, candles: null, candlesUnavailable: true };
  const rows = candleRows(m.candles);
  if (!rows) return view;
  if (m.type === "snapshot") return { ...view, candles: rows.sort((a, b) => a.time - b.time), complete: m.complete !== false, truncated: m.truncated === true };
  // A change before any snapshot has nothing to land on; an empty one draws nothing (1.2.1's quiet frame).
  if (m.type !== "change" || !view.candles || rows.length === 0) return view;
  const byTime = new Map(view.candles.map((c) => [c.time, c]));
  for (const c of rows) byTime.set(c.time, c);
  return { ...view, candles: [...byTime.values()].sort((a, b) => a.time - b.time) };
}

function studies(view: ChartStreamView, m: Message): ChartStreamView {
  // The server names a bars failure in the subtitle, as useStudySeries reads it.
  if (m.type === "series") return { ...view, studies: String(m.subtitle ?? "").includes("bars unavailable") ? null : parsePanes(m.panes) };
  if (m.type === "delta" && view.studies) return { ...view, studies: applyDelta(view.studies, parsePanes(m.panes)) };
  return view;
}

export function createChartStream(): ChartStream {
  let view = EMPTY;
  // A chunked message's run, kept across batches: a 200-message batch can split it.
  let run: { seq: unknown; parts: string[] } | null = null;
  // Since the card's params last changed: the candles in the view are the old params' (late messages included).
  let invalidated = false;
  // The view the first invalidate dropped, for `resume`.
  let dropped = EMPTY;
  // After a resume the host may still reopen for the params it was briefly handed and then for these (A -> B -> A):
  // the next two connectings may be another params' socket's, so they hold no bars (ON-5 S2).
  let unsure = 0;
  const listeners = new Set<() => void>();

  function message(current: ChartStreamView, m: unknown): ChartStreamView {
    if (!isObject(m)) return current;
    if (m.type === "chunk") {
      const { seq, index, count, text } = m;
      if (index === 0) run = { seq, parts: [] };
      if (!run || run.seq !== seq || run.parts.length !== index || typeof text !== "string" || typeof count !== "number") {
        run = null;
        return current;
      }
      run.parts.push(text);
      if (run.parts.length < count) return current;
      const joined = run.parts.join("");
      run = null;
      return message(current, JSON.parse(joined));
    }
    if (m.kind === "candles") return candles(current, m);
    if (m.kind === "studies") return studies(current, m);
    return current;
  }

  function publish(next: ChartStreamView) {
    if (next === view) return;
    view = next;
    for (const listener of listeners) listener();
  }

  return {
    read: () => view,
    invalidate() {
      run = null;
      if (!invalidated) dropped = view;
      invalidated = true;
      publish(EMPTY);
    },
    resume() {
      if (!invalidated) return;
      invalidated = false;
      unsure = 2;
      publish(dropped);
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    receive(content) {
      if (!isObject(content) || content.kind !== "workspace-event") return;
      let next = view;
      if (content.name === "stream-status" && STATES.includes(content.state) && content.state !== view.state) {
        // Each new socket starts with a whole picture of each kind -- except the candles of a reconnect for the same
        // params, which the card keeps drawing through the outage until the new socket's snapshot replaces them
        // (ON-3 T2 round 1: hosts send `connecting` on every retry, so dropping them here dropped them ~1 s in), and its
        // studies, likewise until the new socket's `series` (ON-8 D2).
        const held = invalidated || unsure > 0 ? {} : { candles: view.candles, complete: view.complete, truncated: view.truncated, studies: view.studies };
        if (content.state === "connecting") { run = null; invalidated = false; unsure = Math.max(0, unsure - 1); }
        next = content.state === "connecting" ? { ...EMPTY, state: "connecting", ...held } : { ...view, state: content.state as StreamState };
      } else if (content.name === "stream" && Array.isArray(content.messages) && !invalidated) {
        // Skipped while invalidated (ON-4 V6): until the host's next `connecting` they are the old socket's.
        // A message before any connecting since a resume is the open socket's (hosts announce a new one first): the
        // write was refused, nothing will reopen, so the resume's caution ends (ON-5 round 1).
        if (unsure === 2) unsure = 0;
        for (const m of content.messages) {
          try {
            next = message(next, m);
          } catch {
            // An unreadable message is skipped; the next snapshot or series makes the view whole again.
          }
        }
      }
      publish(next);
    },
  };
}

// What the chart server reads of a study query, with its defaults (server router.py study_feed).
const STUDY_DEFAULTS: Record<string, string> = {
  symbol: "AAPL", interval: "1d", indicators: "", macro: "none", source: "local", basis: "adjusted", session: "extended", anchor: "",
};
// The arts_chart widget's declared params the server reads: all a host puts on the stream's study query (server companions.py).
const STREAM_PARAMS = ["symbol", "interval", "indicators", "macro"];

/**
 * Whether the card's stream, which the host opens with the card's declared `params`, computes the studies `query`
 * asks for. The stream carries no window, so a card that sets its own `start` or `end` polls.
 */
export function streamServes(query: Record<string, string>, params: Record<string, string>): boolean {
  if (params.start || params.end) return false;
  if (query.bar_start === "clock") return false; // the stream's studies are open-anchored; a poll sends bar_start
  const streamed: Record<string, string> = { ...params, symbol: streamSymbol(params) };
  return Object.entries(STUDY_DEFAULTS).every(
    ([key, fallback]) => (query[key] || fallback) === ((STREAM_PARAMS.includes(key) ? streamed[key] : "") || fallback),
  );
}

/** The symbol the stream serves for the card's `symbol` param: a list's list:1 (server stream.py). */
export const streamSymbol = (params: Record<string, string>): string => (params.symbol ?? "").split(",")[0].trim();
