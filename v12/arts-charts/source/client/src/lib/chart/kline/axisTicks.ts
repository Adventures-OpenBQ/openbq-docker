// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// Pure time-axis label rule (spec "Time-axis labels"). No DOM, no klinecharts: the caller supplies bars by
// index, their local calendar parts, pixel positions and a text measurer.

export interface LocalParts { year: number; month: number; day: number; hour: number; minute: number; second: number }
export interface Tick { coord: number; value: number | string; text: string }

export interface TimeAxisInput {
  count: number;                       // bars 0..count-1
  timestampAt: (i: number) => number;
  partsAt: (i: number) => LocalParts;  // local wall-clock parts of bar i's start (chart timezone)
  intervalSec: number;
  from: number;                        // visible index range: from inclusive, to exclusive (may lie outside 0..count)
  to: number;
  width: number;                       // plot pane width in px
  xAt: (i: number) => number;          // pixel centre of bar i, valid for any integer i
  textWidth: (s: string) => number;
}

export type TimeAxisMode = "clock" | "day" | "month" | "year" | "decade";
export interface TimeAxisResult {
  mode: TimeAxisMode | "none";
  ticks: Tick[];
  bounds: number[];                    // boundary-line x's, ascending
  dates: string[];                     // clock mode only: MM-DD of the day starting at each bound
  centred: boolean;                    // true when labels sit centred between bounds
}

const DAY_SEC = 86400;
const MARGIN = 4;                      // px kept between a centred label and its boundary lines
const GAP = 8;                         // px kept between neighbouring clock labels
const STEPS = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 14400, 21600, 43200];
const pad2 = (n: number) => (n < 10 ? "0" : "") + n;

interface Level { key: (p: LocalParts) => number; text: (p: LocalParts) => string }
const LEVELS: Record<Exclude<TimeAxisMode, "clock">, Level> = {
  day: { key: (p) => p.year * 10000 + p.month * 100 + p.day, text: (p) => `${pad2(p.month)}-${pad2(p.day)}` },
  month: { key: (p) => p.year * 100 + p.month, text: (p) => `${p.year}-${pad2(p.month)}` },
  year: { key: (p) => p.year, text: (p) => String(p.year) },
  decade: { key: (p) => Math.floor(p.year / 10), text: (p) => `${Math.floor(p.year / 10) * 10}s` },
};
const dayKey = LEVELS.day.key;

// 12-hour clock text of a bar's own start time: 9:30AM, 12:00PM, 12:00:05AM (seconds only below a minute).
export function clockText(p: LocalParts, seconds: boolean): string {
  return `${p.hour % 12 || 12}:${pad2(p.minute)}${seconds ? ":" + pad2(p.second) : ""}${p.hour < 12 ? "AM" : "PM"}`;
}

// Local calendar parts of a timestamp in an IANA zone; memoised because createTicks runs on every scroll frame.
export function localPartsFn(timeZone: string): (ts: number) => LocalParts {
  const f = new Intl.DateTimeFormat("en-US", {
    timeZone, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric",
  });
  const cache = new Map<number, LocalParts>();
  return (ts) => {
    let p = cache.get(ts);
    if (!p) {
      const o: Record<string, number> = {};
      for (const { type, value } of f.formatToParts(ts)) o[type] = +value;
      p = { year: o.year!, month: o.month!, day: o.day!, hour: o.hour! % 24, minute: o.minute!, second: o.second! };
      if (cache.size > 100000) cache.clear();
      cache.set(ts, p);
    }
    return p;
  };
}

interface Run { left: number; right: number; leftKnown: boolean; rightKnown: boolean; text: string; ts: number }

// Consecutive visible bars sharing one period key. A boundary is "known" when the neighbouring bar exists and
// belongs to another period; at the data edges, or past the visible range, the period may continue.
function runsOf(inp: TimeAxisInput, lvl: Level, lo: number, hi: number): Run[] {
  const keyAt = (i: number) => lvl.key(inp.partsAt(i));
  const out: Run[] = [];
  let a = lo;
  let ka = keyAt(lo);
  for (let i = lo + 1; i <= hi; i++) {
    const kb = i < hi ? keyAt(i) : NaN;
    if (i < hi && kb === ka) continue;
    const b = i - 1;
    out.push({
      left: (inp.xAt(a - 1) + inp.xAt(a)) / 2,
      right: (inp.xAt(b) + inp.xAt(b + 1)) / 2,
      leftKnown: a === lo ? lo > 0 && keyAt(lo - 1) !== ka : true,
      rightKnown: i === hi ? hi < inp.count && keyAt(hi) !== ka : true,
      text: lvl.text(inp.partsAt(a)),
      ts: inp.timestampAt(a),
    });
    a = i;
    ka = kb;
  }
  return out;
}

function boundsOf(rs: Run[], width: number): number[] {
  const b: number[] = [];
  for (const r of rs) if (r.leftKnown && r.left >= 0 && r.left <= width) b.push(r.left);
  const last = rs[rs.length - 1];
  if (last?.rightKnown && last.right >= 0 && last.right <= width) b.push(last.right);
  return b;
}

const visible = (rs: Run[], width: number) => rs.filter((r) => r.right > 0 && r.left < width);

function periodTicks(inp: TimeAxisInput, mode: Exclude<TimeAxisMode, "clock">, lo: number, hi: number): TimeAxisResult | null {
  const W = inp.width;
  const rs = visible(runsOf(inp, LEVELS[mode], lo, hi), W);
  const ticks: Tick[] = [];
  for (const r of rs) {
    const need = inp.textWidth(r.text) + 2 * MARGIN;
    const whole = r.leftKnown && r.rightKnown && r.left >= 0 && r.right <= W;
    const vl = Math.max(r.left, 0);
    const vr = Math.min(r.right, W);
    if (whole && r.right - r.left < need) return null; // the narrowest whole period must leave its label room
    if (whole || vr - vl >= need) ticks.push({ coord: (vl + vr) / 2, value: r.ts, text: r.text });
  }
  return ticks.length ? { mode, ticks, bounds: boundsOf(rs, W), dates: [], centred: true } : null;
}

function clockTicks(inp: TimeAxisInput, lo: number, hi: number): TimeAxisResult | null {
  const W = inp.width;
  // The bars on screen are one stretch (a later bar is never left of an earlier one), found from its two ends: asking
  // every bar in the range for its x was most of this rule's cost on a pan.
  let a = lo, b = hi - 1;
  while (a <= b && !(inp.xAt(a) >= 0)) a++;
  while (b >= a && !(inp.xAt(b) <= W)) b--;
  if (a <= b && !(inp.xAt(a) <= W)) b = a - 1; // the whole range lies right of the pane
  const n = Math.max(b - a + 1, 0);
  const secOfDay = (p: LocalParts) => p.hour * 3600 + p.minute * 60 + p.second;
  // Each bar's day and second of the day, read once (slot 0 is the bar before the first on screen): every step tried
  // below asks for both of every bar on screen, and a far zoom tries most of the steps before one fits.
  const day = new Float64Array(n + 1), sec = new Float64Array(n + 1);
  for (let k = a > 0 ? 0 : 1; k <= n; k++) { const p = inp.partsAt(a - 1 + k); day[k] = dayKey(p); sec[k] = secOfDay(p); }
  const bounds: number[] = [];
  const dates: string[] = [];
  for (let k = 1; k <= n; k++) {
    const i = a - 1 + k;
    if (i > 0 && day[k - 1] !== day[k]) {
      bounds.push(inp.xAt(i)); // through the day's first bar centre, the same x as its tick
      dates.push(LEVELS.day.text(inp.partsAt(i)));
    }
  }
  for (const step of STEPS) {
    if (step < inp.intervalSec) continue;
    const ticks: Tick[] = [];
    let prevEnd = -Infinity; // right edge of the previous label, plus the gap
    let fits = true;
    for (let k = 1; k <= n; k++) {
      const i = a - 1 + k;
      if (i > 0 && day[k - 1] === day[k] && Math.floor(sec[k - 1]! / step) === Math.floor(sec[k]! / step)) continue; // not the first bar of its step
      const text = clockText(inp.partsAt(i), step < 60);
      const w = inp.textWidth(text);
      const x = inp.xAt(i);
      if (x - w / 2 < 0) continue; // would be clipped at the left edge
      if (x - w / 2 < prevEnd) { fits = false; break; }
      prevEnd = x + w / 2 + GAP;
      ticks.push({ coord: x, value: inp.timestampAt(i), text });
    }
    if (fits && ticks.length) return { mode: "clock", ticks, bounds, dates, centred: false };
  }
  return null;
}

// Never blank: no level fits, so label the widest decade on screen, nudged inside the pane.
function widestTick(inp: TimeAxisInput, lo: number, hi: number): TimeAxisResult {
  const W = inp.width;
  const rs = visible(runsOf(inp, LEVELS.decade, lo, hi), W);
  const ext = (r: Run) => Math.min(r.right, W) - Math.max(r.left, 0);
  const r = rs.reduce((m, c) => (ext(c) > ext(m) ? c : m), rs[0]!);
  const w = inp.textWidth(r.text);
  const mid = (Math.max(r.left, 0) + Math.min(r.right, W)) / 2;
  const coord = w <= W ? Math.min(Math.max(mid, w / 2), W - w / 2) : W / 2;
  return { mode: "decade", ticks: [{ coord, value: r.ts, text: r.text }], bounds: boundsOf(rs, W), dates: [], centred: true };
}

export function computeTicks(inp: TimeAxisInput): TimeAxisResult {
  const lo = Math.max(Math.floor(inp.from), 0);
  const hi = Math.min(Math.ceil(inp.to), inp.count);
  const none: TimeAxisResult = { mode: "none", ticks: [], bounds: [], dates: [], centred: false };
  if (lo >= hi || inp.width <= 0) return none;
  const intraday = inp.intervalSec < DAY_SEC;
  if (intraday) {
    const c = clockTicks(inp, lo, hi);
    if (c) return c;
  }
  for (const mode of intraday ? (["day", "month", "year", "decade"] as const) : (["month", "year", "decade"] as const)) {
    const r = periodTicks(inp, mode, lo, hi);
    if (r) return r;
  }
  return visible(runsOf(inp, LEVELS.decade, lo, hi), inp.width).length ? widestTick(inp, lo, hi) : none;
}

/**
 * One result per view: `make` runs only when a part of `key` differs from the last call's. The time axis is asked for
 * the same view by the axis and by every pane's boundary lines on one repaint, and again on each live tick that moves
 * no bar.
 */
export function keptResult<T>(): (key: readonly unknown[], make: () => T) => T {
  let last: readonly unknown[] | null = null;
  let held: T;
  return (key, make) => {
    if (last === null || last.length !== key.length || key.some((k, i) => !Object.is(k, last![i]))) {
      held = make();
      last = key;
    }
    return held;
  };
}
