// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1

// A price axis that does not read every bar on screen on every trade.
//
// To find its range KLineChart reads every visible row of every indicator on the axis: 2,000 rows a series, a panel,
// a trade. The series here hold their rows themselves (bars.ts) and know which were written since, so each keeps the
// lowest and highest of the rows a trade does not touch and reads only the newest two again. The answer is the same
// numbers the library's own scan gives.
//
// The patched library asks through a global (FIGURE_SPAN), per indicator; for one it gets no answer for, and in an
// unpatched library, it scans as before.
//
// On for every chart the plugin makes (registerArtsKline); resetFigureSpan() turns it off (the benchmark's `--no-span`).

export const FIGURE_SPAN = Symbol.for("arts-charts.figureSpan");

/** What the library hands over: an indicator of ours, by name, with its `extendData` and its current `result`. */
export interface SpanAsk { name: string; extendData?: unknown; result: unknown }
type Source = (ask: SpanAsk, from: number, to: number) => [number, number] | undefined;

const sources = new Map<string, Source>();
/** An indicator template says how its rows' span is found (series.ts, candles.ts). */
export function spanSource(name: string, source: Source): void { sources.set(name, source); }

const answer = (ask: SpanAsk, from: number, to: number): [number, number] | undefined => sources.get(ask.name)?.(ask, from, to);

/** Turns it on, for every chart on the page. */
export function registerFigureSpan(): void { (globalThis as Record<symbol, unknown>)[FIGURE_SPAN] = answer; }
/** Off again (tests). */
export function resetFigureSpan(): void { delete (globalThis as Record<symbol, unknown>)[FIGURE_SPAN]; }
