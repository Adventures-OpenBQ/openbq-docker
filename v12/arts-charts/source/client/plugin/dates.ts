// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { CalendarDate, Time, fromDate, getLocalTimeZone, toCalendarDateTime, toZoned, type ZonedDateTime } from "@internationalized/date";
import type { ArtsChartsHost } from "../src";
import type { Anchor, AnchorName, Expression, Unit } from "../src/host/dates";
import { literalDates } from "../src/host/literalDates";
import { wireDatetime } from "../src/lib/dates";
import { addBusinessDays, prevOpen, sessionOpen } from "../src/lib/tradingCalendar";

/**
 * The plugin's date grammar (ON-3 T1): exactly the notations the chart's own UI suggests, with the meanings the host
 * grammar documents. The suggestions are RangePopover's error line (now-5d, T-1mo, session_open, Q-1, an ISO date,
 * today-7d .. today -- the `..` is split by the popover), the range chips and defaults (now-1d, now-1mo, now-5bd,
 * T-3m), the palette placeholder AVWAP(T@14:00), and the custom interval box (2min, 4h, 2d, 1w, 1mo, 1M), which the
 * chart reads as `T-<duration>`.
 *
 *   atom   := anchor ( sign amount unit )? ( "@" HH ":" MM )?
 *   anchor := now | T | today | S | E | earliest | latest | session_open | Q<signed n>
 *   unit   := min | h | d | bd | w | m | mo | M          -- m, mo and M are months; minutes are min
 *
 * `T`, `today` and `now` are this instant; `S`/`E` the card's window and `earliest`/`latest` its loaded bars;
 * `session_open` is the open of the most recent session that has opened (today's once past, else the previous trading
 * day's), never a future instant; `Q<n>` is the start of the quarter n quarters from this one; `bd` steps the
 * exchange's trading days; `@HH:MM` is that wall time on the resolved date, applied last. A literal ISO date, and `OBS-n` (which only the server can count), stay literalDates'.
 * Anything else is not an expression, so the chart shows its existing "not a date" / "does not resolve" note.
 */
const ATOM = /^(now|today|T|S|E|earliest|latest|session_open|Q[+-]?\d{1,3})(?:([+-])(\d{1,4})(min|mo|bd|h|d|w|m|M))?(?:@(\d{2}):(\d{2}))?$/;
const UNIT: Record<string, Unit> = { min: "min", h: "h", d: "d", bd: "bd", w: "w", m: "m", mo: "m", M: "m" };
const FIELD = { min: "minutes", h: "hours", d: "days", w: "weeks", m: "months" } as const;

function parseExpression(value: string): Expression | null {
  const obs = literalDates.parseExpression(value);
  if (obs !== null) return obs;
  const match = ATOM.exec(value.trim());
  if (match === null) return null;
  const [, word, sign, amount, unit, hour, minute] = match;
  if (hour !== undefined && (Number(hour) > 23 || Number(minute) > 59)) return null;
  const anchor: Anchor = word.startsWith("Q") && word !== "Q"
    ? { kind: "period", period: "Q", n: Number(word.slice(1)) }
    : { kind: "named", name: (word === "today" ? "T" : word) as AnchorName };
  return { start: {
    anchor,
    offsets: sign === undefined ? [] : [{ sign: sign === "-" ? -1 : 1, amount: Number(amount), unit: UNIT[unit] }],
    ...(hour === undefined ? {} : { at: { kind: "clock" as const, hour: Number(hour), minute: Number(minute) } }),
  } };
}

const resolveExpression: ArtsChartsHost["dates"]["resolveExpression"] = (value, now, zone, ctx) => {
  const atom = parseExpression(value)?.start;
  if (atom === undefined) return null;
  const z = zone || getLocalTimeZone();
  const { anchor } = atom;
  let time: ZonedDateTime | null;
  if (anchor.kind === "period") {
    const today = fromDate(now, z);
    const start = new CalendarDate(today.year, Math.floor((today.month - 1) / 3) * 3 + 1, 1);
    time = toZoned(toCalendarDateTime(start), z).add({ months: 3 * anchor.n });
  } else if (anchor.kind !== "named") {
    return null; // OBS-n: the server's fact
  } else if (anchor.name === "session_open") {
    const cal = ctx?.calendar;
    if (cal === undefined) return null;
    // The most recent session that has opened, holidays included; never a future instant (ON-13: on a Sunday it
    // was Monday's open, so a range to it ended in the future and Performance drew nothing).
    const there = fromDate(now, cal.timezone);
    const day = prevOpen(cal, new CalendarDate(there.year, there.month, there.day));
    const opened = sessionOpen(cal, day);
    time = opened.compare(there) <= 0 ? opened : sessionOpen(cal, prevOpen(cal, day.subtract({ days: 1 })));
  } else {
    const at = ({ now, T: now, S: ctx?.start, E: ctx?.end, earliest: ctx?.bounds?.min, latest: ctx?.bounds?.max } as Record<string, Date | undefined>)[anchor.name];
    time = at === undefined ? null : fromDate(at, z);
  }
  for (const { sign, amount, unit } of atom.offsets) {
    if (time === null) return null;
    if (unit === "bd") time = ctx?.calendar ? addBusinessDays(ctx.calendar, time, sign * amount) : null;
    else time = time.add({ [FIELD[unit as keyof typeof FIELD]]: sign * amount });
  }
  if (time === null || atom.at?.kind !== "clock") return time;
  const day = fromDate(time.toDate(), z);
  return toZoned(toCalendarDateTime(new CalendarDate(day.year, day.month, day.day), new Time(atom.at.hour, atom.at.minute)), z);
};

export const dates: ArtsChartsHost["dates"] = {
  ...literalDates, parseExpression, resolveExpression,
  isExpression: (_type, value) => parseExpression(value) !== null,
  resolveValue(type, text, ctx = {}) {
    const parsed = resolveExpression(text, ctx.now ?? new Date(), ctx.zone, ctx);
    return parsed ? wireDatetime(parsed) : literalDates.resolveValue(type, text, ctx);
  },
  previewExpression(_type, text, ctx = {}) {
    const parsed = resolveExpression(text, ctx.now ?? new Date(), ctx.zone, ctx);
    return parsed ? { text: wireDatetime(parsed), fallback: false } : null;
  },
};
