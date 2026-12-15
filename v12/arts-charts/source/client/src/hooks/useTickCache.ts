// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

import { useEffect, useRef, useState, type RefObject } from "react";
import { logError } from "../lib/logger";
import { flushSync } from "react-dom";
import { onUpdate } from "../lib/frameLoop";
import { useReconnectingSocket, type SocketStatus } from "./useReconnectingSocket";

export type Candle = {
  time: number; open: number; high: number; low: number; close: number; volume: number;
};
export type AvwapSeries = { anchor: string; points: { time: number; value: number }[] };
export type TickStatus = SocketStatus;

const LATENCY_WINDOW_MS = 5000;

/**
 * A host that sets this global to true asks the tick cache for CANDLES instead of trades: the newest bar as the
 * server holds it (built there from every trade), sent whenever it has changed. The card then draws the server's
 * bar at each refresh and folds nothing itself. Read when a socket opens.
 */
export const CANDLE_FEED = Symbol.for("arts-charts.candleFeed");

type Trade = Record<string, number | string>;
/** One trades message, waiting for its frame: the trades, and each seeded anchor's new points worked out on arrival. */
type Waiting = { trades: Trade[]; deltas: Map<string, { time: number; value: number }[]> };

// Every card with trades waiting is updated in ONE synchronous render, in the update step of the next refresh
// (lib/frameLoop.ts): the charts are handed their bars inside that step, and their repaint is this frame's too.
// A render React schedules for itself lands after the frame instead, and the picture is a refresh late.
const due = new Set<() => void>();
/**
 * How long a card whose chart was handed a trade directly (see `onTick`) may wait before React is told of it: the
 * text around the chart is read by a person, and is brought up to date this often rather than once a trade.
 */
export const CATCH_UP_MS = 50;
let catchUpMs = CATCH_UP_MS;
/** Another catch-up time, to measure against (the frame benchmark's `catchup=`). */
export function setCatchUpMs(ms: number): void { catchUpMs = ms; }
// Cards whose chart is ahead of their React state, with the time each is owed its render by. ONE of them is
// rendered in a refresh, the longest owed first, so the renders of many cards do not land in the same frame.
const owed = new Map<() => void, number>();
let owedTimer: ReturnType<typeof setTimeout> | undefined;
function wakeForOwed(): void {
  if (owed.size === 0 || owedTimer !== undefined) return;
  const soonest = Math.min(...owed.values());
  owedTimer = setTimeout(() => { owedTimer = undefined; onUpdate(foldDue); }, Math.max(0, soonest - Date.now()));
}
/**
 * A card whose chart was drawn ahead of its React state by something other than this hook (the plugin's stream,
 * lib/chartStream.ts) is owed its render the same way: within CATCH_UP_MS, one card a refresh. `render` runs inside
 * flushSync. Asking again while owed changes nothing.
 */
export function oweRender(render: () => void): void {
  if (!owed.has(render)) owed.set(render, Date.now() + catchUpMs);
  wakeForOwed();
}
/** The render is no longer owed (it was made some other way). */
export function renderMade(render: () => void): void {
  owed.delete(render);
}
function foldDue(): void {
  const all = [...due];
  due.clear();
  let late: (() => void) | undefined;
  const now = Date.now();
  for (const [each, at] of owed) {
    if (at <= now && (late === undefined || at < owed.get(late)!)) late = each;
  }
  if (late !== undefined) owed.delete(late);
  if (all.length > 0 || late !== undefined) flushSync(() => { for (const each of all) each(); late?.(); });
  // Another card already owed its render takes the next refresh; one not yet owed, a timer.
  if ([...owed.values()].some((at) => at <= now)) onUpdate(foldDue);
  else wakeForOwed();
}
function foldOnFrame(flush: () => void): () => void {
  due.add(flush);
  onUpdate(foldDue);
  return () => { due.delete(flush); };
}

/** kdb serialises timestamps as nanosecond ISO; the chart wants unix seconds. */
function seconds(stamp: string): number {
  return Math.floor(Date.parse(stamp.slice(0, 23) + "Z") / 1000);
}

function bucket(time: number, size: number): number {
  return Math.floor(time / size) * size;
}

/**
 * The kdb+ tick cache, over its own websocket (useReconnectingSocket owns the
 * connect/retry cycle and the status).
 *
 * An anchored VWAP is NOT recomputed here. kdb holds the trades and answers
 * with the running totals pv and vol, so the client extends the line per tick
 * as avwap = (pv += p*s)/(vol += s). Recomputing client-side would mean
 * shipping every tick since the anchor on every refresh.
 */
export function useTickCache({
  url, symbol, intervalSeconds, anchors, relay = false, onTick,
}: {
  url: string | null;
  symbol: string;
  intervalSeconds: number;
  anchors: string[];
  relay?: boolean;
  /**
   * Trades that only moved the newest bar are offered here first, with the bars as they now stand. A card that
   * answers true has drawn them itself: its React state is brought up to date within CATCH_UP_MS instead of at once.
   */
  onTick?: RefObject<((candles: Candle[]) => boolean) | null>;
}): { status: TickStatus; candles: Candle[]; last: Candle | null; avwaps: AvwapSeries[]; latencyMs: number | null } {
  const [candles, setCandles] = useState<Candle[]>([]);
  // The bars as they stand: the state's, or ahead of it while a render is owed (see `onTick`).
  const latest = useRef<Candle[]>([]);
  const put = useRef((next: Candle[]) => { latest.current = next; owed.delete(catchUp); setCandles(next); }).current;
  const tickRef = useRef(onTick);
  tickRef.current = onTick;
  const catchUp = useRef(() => {
    setCandles(latest.current);
    const sorted = samples.current.map((sample) => sample.ms).sort((a, b) => a - b);
    setLatencyMs(sorted.length === 0 ? null : sorted[Math.floor(sorted.length / 2)]);
  }).current;
  const [avwaps, setAvwaps] = useState<AvwapSeries[]>([]);
  // Tick latency (spec §10.1): how far behind the wire each trade arrives,
  // as receipt time minus the trade's own stamp, kept for five seconds and
  // reported as the median so one late batch does not swing the number.
  // A ref for the samples (they are not rendered) and state for the median
  // (it is), set once per message rather than once per trade.
  const samples = useRef<{ at: number; ms: number }[]>([]);
  const [latencyMs, setLatencyMs] = useState<number | null>(null);
  // Running totals per anchor, and whether the reply has landed. A tick that
  // beats the reply must be DROPPED: the server's sums already include it.
  const totals = useRef(new Map<string, { pv: number; vol: number }>());
  const seeded = useRef(false);
  const anchorStarts = useRef(new Map<string, string | null>());
  const anchorsKey = JSON.stringify(anchors);
  // The symbol and interval the current candles and avwaps were built for.
  const stream = useRef<string | null>(null);
  // Trades are folded into the card ONCE A REFRESH, not once a message: a display shows a change at its next
  // refresh and no sooner, so a render and a repaint per message is work nobody sees. The messages wait here, in
  // order, and `flush` applies them all in one update -- in the next refresh, or at once before anything else
  // that writes the candles or the lines (a bars or avwap reply, a seed, a reconnect), so the order of writes
  // is the order of arrival, as it was.
  const waiting = useRef<Waiting[]>([]);
  // Candle feed: the bars the server sent since the last refresh, the latest word on each, by bar time.
  const sentBars = useRef(new Map<number, Candle>());
  // ...and the anchored lines' values it sent with them, the latest for each bar time, by anchor: on a candle feed
  // no trade reaches the card, so the server extends each line itself.
  const sentPoints = useRef(new Map<string, Map<number, number>>());
  const callOff = useRef<(() => void) | null>(null);
  const drop = useRef(() => {
    owed.delete(catchUp);
    callOff.current?.();
    callOff.current = null;
    waiting.current = [];
    sentBars.current = new Map();
    sentPoints.current = new Map();
  }).current;
  const flush = useRef(() => {
    const batch = waiting.current;
    callOff.current?.();
    callOff.current = null;
    const sent = sentBars.current;
    const sentLines = sentPoints.current;
    if (batch.length === 0 && sent.size === 0 && sentLines.size === 0) return;
    waiting.current = [];
    sentBars.current = new Map();
    sentPoints.current = new Map();
    const { intervalSeconds: size, relay: relayed } = now.current;
    const current = latest.current;
    const next = [...current];
    {
      for (const { trades } of batch) {
        for (const trade of trades) {
          const at = bucket(seconds(String(trade.time)), size);
          const price = Number(trade.price);
          const volume = Number(trade.size);
          const open = next.at(-1);
          if (open !== undefined && open.time === at) {
            next[next.length - 1] = {
              ...open,
              high: Math.max(open.high, price),
              low: Math.min(open.low, price),
              close: price,
              volume: open.volume + volume,
            };
          } else if (open === undefined || at > open.time) {
            next.push({ time: at, open: price, high: price, low: price, close: price, volume });
          }
        }
      }
    }
    // The server's own bars, oldest first: each replaces the bar of its time or opens the next one.
    for (const bar of [...sent.values()].sort((a, b) => a.time - b.time)) {
      const open = next.at(-1);
      if (open === undefined || bar.time > open.time) next.push(bar);
      else if (bar.time === open.time) next[next.length - 1] = bar;
      else if (next.length > 1 && next[next.length - 2]!.time === bar.time) next[next.length - 2] = bar;
    }
    const folded = relayed ? next.slice(-10000) : next;
    // Only the newest bar moved, and no anchored line with it: the card may draw that itself, ahead of its render.
    const newestOnly = current.length > 0 && folded.length === current.length
      && folded[folded.length - 1]!.time === current[current.length - 1]!.time
      && (folded.length < 2 || folded[folded.length - 2] === current[current.length - 2])
      && sentLines.size === 0
      && batch.every(({ deltas }) => [...deltas.values()].every((points) => points.length === 0));
    if (newestOnly && tickRef.current?.current?.(folded) === true) {
      latest.current = folded;
      if (!owed.has(catchUp)) owed.set(catchUp, Date.now() + catchUpMs);
      wakeForOwed();
      return;
    }
    const sorted = samples.current.map((sample) => sample.ms).sort((a, b) => a - b);
    setLatencyMs(sorted.length === 0 ? null : sorted[Math.floor(sorted.length / 2)]);
    put(folded);
    setAvwaps((current) => current.map((series) => {
      let points: { time: number; value: number }[] | null = null;
      for (const { deltas } of batch) {
        // No reply yet when that message came: the server's sums will already include its ticks.
        const newPoints = deltas.get(series.anchor);
        if (newPoints === undefined) continue;
        points ??= [...series.points];
        for (const point of newPoints) {
          // `points` is a TIME SERIES: the chart needs it
          // ascending and unique, so an out-of-order tick's point is
          // dropped here -- same discipline as the candle loop above --
          // even though it already counted toward pv/vol on arrival.
          const last = points.at(-1);
          if (last !== undefined && last.time === point.time) points[points.length - 1] = point;
          else if (last === undefined || point.time > last.time) points.push(point);
        }
      }
      // The server's own values, oldest first: each replaces the point of its bar or opens the next one.
      const own = sentLines.get(series.anchor);
      if (own !== undefined) {
        points ??= [...series.points];
        for (const [time, value] of [...own].sort((a, b) => a[0] - b[0])) {
          const last = points.at(-1);
          if (last === undefined || time > last.time) points.push({ time, value });
          else if (last.time === time) points[points.length - 1] = { time, value };
          else if (points.length > 1 && points[points.length - 2]!.time === time) points[points.length - 2] = { time, value };
        }
      }
      if (points === null) return series;
      return { ...series, points: relayed ? points.slice(-10000) : points };
    }));
  }).current;
  // What `flush` reads of this render: the batch it holds was taken on this stream (a change of either drops it).
  const now = useRef({ intervalSeconds, relay });
  now.current = { intervalSeconds, relay };

  useEffect(() => {
    // Candles and avwaps belong to ONE symbol at ONE interval. On a change
    // of either they are cleared here, not left for the new bars reply to
    // replace: until it lands, new trades would fold into the previous
    // symbol's candles -- and stay there if that connection errored. An
    // anchor edit or a url change keeps them; the fresh replies overwrite
    // them in place, with no empty-chart flash in between.
    const key = `${symbol} ${intervalSeconds}`;
    if (stream.current !== null && stream.current !== key) {
      drop(); // trades of the stream that is leaving
      put([]);
      setAvwaps([]);
      // The latency belongs to the stream that measured it: MSFT's status bar
      // must not keep reporting how far behind AAPL's ticks were.
      samples.current = [];
      setLatencyMs(null);
    }
    stream.current = key;
    // A discarded anchor's series goes too. Nothing else ever removes one --
    // an avwap reply only replaces its own anchor's series -- so after
    // Discard or clear the chart kept drawing it as a frozen line.
    const wanted = new Set(JSON.parse(anchorsKey) as string[]);
    setAvwaps((current) => {
      const next = current.filter((s) => wanted.has(s.anchor));
      return next.length === current.length ? current : next;
    });

    return () => {
      // Nothing but a message ever touched these, so a teardown -- an error,
      // a url change, an unmount -- left the last median standing for as long
      // as the status bar cared to show it. The samples are this connection's
      // and go with it.
      samples.current = [];
      setLatencyMs(null);
      // Trades still waiting for their frame are this connection's too: applied now, while the stream they belong
      // to is the one on screen (a change of symbol or interval then clears them with the rest).
      flush();
    };
  }, [url, symbol, intervalSeconds, anchorsKey, flush]);
  // An unmounted card takes no update.
  useEffect(() => drop, [drop]);

  // A host that asks for the candle feed gets it on either socket: the server's bars, not its trades.
  const candleFeed = (globalThis as Record<symbol, unknown>)[CANDLE_FEED] === true;
  let socketUrl = url;
  if (relay && url !== null) {
    const target = new URL(url);
    // `feed` is one more selector the ticket signs; without it the relay sends trades, as it always has.
    target.search = new URLSearchParams({
      symbol, interval: String(intervalSeconds), anchors: anchorsKey, ...(candleFeed ? { feed: "candles" } : {}),
    }).toString();
    socketUrl = target.href;
  }
  const { status } = useReconnectingSocket(
    socketUrl === null || symbol === "" ? null : socketUrl,
    {
      onOpen: ({ socket: ws }) => {
        flush(); // the connection before this one
        // The totals belong to THIS connection, not to the hook: a
        // reconnect must re-gate every anchor until its own fresh avwap
        // reply lands, rather than reusing pre-drop pv/vol the server has no
        // memory of extending.
        totals.current = new Map();
        seeded.current = false;
        anchorStarts.current = new Map();
        // The relay's URL is the signed subscription. It sends one atomic
        // seed, then ONLY subsequent trades (or candles, with `feed`); never send legacy bars/sub here.
        if (relay) return;
        ws.send(JSON.stringify({ type: "bars", sym: symbol, interval: intervalSeconds }));
        if (candleFeed) {
          // The anchors go with it: the server extends their lines, and sends each line's value with its bar.
          ws.send(JSON.stringify({ type: "candle", sym: symbol, interval: intervalSeconds, anchors: JSON.parse(anchorsKey) }));
        } else ws.send(JSON.stringify({ type: "sub", syms: [symbol] }));
        for (const anchor of JSON.parse(anchorsKey) as string[]) {
          ws.send(JSON.stringify({ type: "avwap", sym: symbol, anchor, interval: intervalSeconds }));
        }
      },
      onClose: () => { flush(); seeded.current = false; },
      onMessage: (event, cycle) => {
        let message: Record<string, unknown>;
        try {
          message = JSON.parse(String(event.data));
        } catch (err) {
          void logError(`tick cache sent unparseable JSON: ${err}`);
          return;
        }
        // Anything but trades writes the candles or the lines whole: the trades that came before it go in first.
        if (message.table === "candle") {
          const ours = message.sym === symbol && Number(message.interval) === intervalSeconds;
          // The relay sends candles only after its seed, only when asked, and only this subscription's.
          if (relay && (!seeded.current || !candleFeed || !ours)) { cycle.retry(); return; }
          if (!ours) return;
          for (const r of (message.data ?? []) as Record<string, number | string>[]) {
            const bar = {
              time: seconds(String(r.barTime)), open: Number(r.open), high: Number(r.high),
              low: Number(r.low), close: Number(r.close), volume: Number(r.volume),
            };
            sentBars.current.set(bar.time, bar);
          }
          for (const line of (message.anchors ?? []) as { anchor: string; data?: { time: string; avwap: number }[] }[]) {
            let points = sentPoints.current.get(String(line.anchor));
            if (points === undefined) sentPoints.current.set(String(line.anchor), points = new Map());
            for (const p of line.data ?? []) points.set(bucket(seconds(String(p.time)), intervalSeconds), Number(p.avwap));
          }
          // `time`: the newest trade in these bars, for the latency the status bar shows (no trade arrives to stamp it).
          const stamp = typeof message.time === "string" ? Date.parse(`${message.time.slice(0, 23)}Z`) : NaN;
          if (Number.isFinite(stamp)) {
            const at = Date.now();
            samples.current.push({ at, ms: at - stamp });
            samples.current = samples.current.filter((sample) => at - sample.at <= LATENCY_WINDOW_MS);
          }
          callOff.current ??= foldOnFrame(flush);
          return;
        }
        if (message.table !== "trades") flush();
        if (relay && message.table === "chart_snapshot") {
          if (seeded.current || message.sym !== symbol || message.interval !== intervalSeconds ||
              message.version !== 1 || !Array.isArray(message.bars) || !Array.isArray(message.anchors)) {
            cycle.retry(); return;
          }
          const bars = message.bars as Record<string, number | string>[];
          const seeds = message.anchors as {
            anchor: string; from: string | null; pv: number; vol: number;
            data: { time: string; avwap: number }[];
          }[];
          totals.current = new Map(seeds.map(a => [a.anchor, { pv: a.pv, vol: a.vol }]));
          anchorStarts.current = new Map(seeds.map(a => [a.anchor, a.from]));
          put(bars.map(b => ({
            time: seconds(String(b.barTime)), open: Number(b.open), high: Number(b.high),
            low: Number(b.low), close: Number(b.close), volume: Number(b.volume),
          })));
          setAvwaps(seeds.map(a => ({
            anchor: a.anchor,
            points: a.data.map(p => ({ time: bucket(seconds(p.time), intervalSeconds), value: p.avwap })),
          })));
          seeded.current = true;
          return;
        }
        if (relay && (!seeded.current || message.table !== "trades" || candleFeed)) {
          cycle.retry(); return;
        }
        if (message.table === "bars") {
          const rows = (message.data ?? []) as Record<string, number | string>[];
          put(rows.map((r) => ({
            time: seconds(String(r.barTime)),
            open: Number(r.open), high: Number(r.high),
            low: Number(r.low), close: Number(r.close),
            volume: Number(r.volume),
          })));
          return;
        }
        if (message.table === "avwap") {
          const anchor = String(message.anchor);
          totals.current.set(anchor, {
            pv: Number(message.pv), vol: Number(message.vol),
          });
          const rows = (message.data ?? []) as Record<string, number | string>[];
          // Onto the bar grid, like the live ticks below. kdb stamps each row
          // with the LAST TRADE's time in its bar (08:06:59.182, not 08:06),
          // and a line point between two bars is a new slot on the chart's
          // one shared time scale: an anchor's ~200 points re-spaced the whole
          // x axis the moment it was added (2026-09-15). At a wider interval
          // bucketing can land two rows in one bar, and the chart
          // needs unique ascending times, so the later row wins -- the same
          // rule the live-tick fold below uses.
          const points: { time: number; value: number }[] = [];
          for (const r of rows) {
            const point = { time: bucket(seconds(String(r.time)), intervalSeconds), value: Number(r.avwap) };
            const last = points.at(-1);
            if (last !== undefined && last.time === point.time) points[points.length - 1] = point;
            else if (last === undefined || point.time > last.time) points.push(point);
          }
          setAvwaps((current) => {
            const rest = current.filter((s) => s.anchor !== anchor);
            return [...rest, { anchor, points }];
          });
          return;
        }
        if (message.table !== "trades") return;
        const trades = ((message.data ?? []) as Record<string, number | string>[])
          .filter((t) => String(t.sym) === symbol);
        if (trades.length === 0) return;

        const now = Date.now();
        for (const trade of trades) {
          // kdb's stamp is nanosecond ISO with no zone; `seconds()` above
          // truncates to the second, which is too coarse for a latency, so
          // the millisecond parse is done here from the first 23 characters.
          const stamp = Date.parse(`${String(trade.time).slice(0, 23)}Z`);
          if (Number.isFinite(stamp)) samples.current.push({ at: now, ms: now - stamp });
        }
        samples.current = samples.current.filter((sample) => now - sample.at <= LATENCY_WINDOW_MS);
        // Fold every trade into `totals.current` HERE, once per message --
        // not inside the setAvwaps updater below. React can invoke a
        // functional state update more than once for the same commit
        // (StrictMode's double-render is the one that bites in dev, but a
        // bailout-and-replay can too), and an updater that both reads and
        // writes the same ref would double-count every trade on a replay.
        // Precomputing each anchor's new points here keeps the updater a
        // pure function of `current` and this already-settled result.
        const deltas = new Map<string, { time: number; value: number }[]>();
        for (const [anchor, running] of totals.current) {
          let { pv, vol } = running;
          const points: { time: number; value: number }[] = [];
          for (const trade of trades) {
            if (relay) {
              const from = anchorStarts.current.get(anchor);
              // q timestamps have fixed nanosecond precision on both sides.
              // Future anchors and late trades before an anchor cannot enter its sum.
              if (from == null || String(trade.time) < from) continue;
            }
            const price = Number(trade.price);
            const size = Number(trade.size);
            // pv/vol are a running SUM: order doesn't matter, and every
            // tick folds in regardless of what happens to `points` below --
            // that's what keeps the *next* point's value correct even when
            // this tick's own point gets dropped.
            pv += price * size;
            vol += size;
            if (vol <= 0) continue;
            points.push({ time: bucket(seconds(String(trade.time)), intervalSeconds), value: pv / vol });
          }
          totals.current.set(anchor, { pv, vol });
          deltas.set(anchor, points);
        }

        waiting.current.push({ trades, deltas });
        callOff.current ??= foldOnFrame(flush);
      },
    },
    // Symbol, interval and anchors ride in frames sent after open, not in the
    // url, so a change to any of them needs a fresh connection to re-send.
    { reconnectKey: `${symbol} ${intervalSeconds} ${anchorsKey}` },
  );

  return { status, candles, last: candles.at(-1) ?? null, avwaps, latencyMs };
}
