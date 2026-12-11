# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""The five Art's Charts routes as one APIRouter over one bar source.

Ported from live-grid's app/main.py (openbb-docker @ c83446c0): the same
routes, query parameters, frames and close codes. The bar plumbing is one
ComposedBars (history per provider, the current session from live-grid when it
covers the symbol; composed.py), which also paces every fetch, and the EODHD
engine is gone: every study is computed locally in Polars over its bars.
"""
from __future__ import annotations

import asyncio
import dataclasses
import logging
import os
import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING

import httpx
import openbq_ta
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from arts_charts import studies
from arts_charts.catalog import catalog
from arts_charts.calendar import XNYS, ExchangeCalendar, UsEquitySessions
from arts_charts.classify import classify
from arts_charts.odp_bars import NotConfigured, Refused, check_width, servable_interval, wants_clock
from arts_charts.ta.macros import load_all as load_macros_all
from arts_charts.ta.macros import to_wire as macro_to_wire
from arts_charts.ta.panes import all_reqs, assign
from arts_charts.ta.payload import (
    ChartParams, Unknown, any_repaints, bars_to_frame, build_payload, chart_subtitle, delta_start,
    parse_indicators, vs_of, with_anchor,
    definition_signature,
)
from openbq_ta.registry import REGISTRY, StudyError
from openbq_ta.studies import installed
from arts_charts.ta.series_payload import build_series_payload, series_delta
from arts_charts.performance import measure_phase
from arts_charts.stream import stream_router
from arts_charts.study_cache import SharedCalculations
from arts_charts.ta.session import regular_only
from arts_charts.ta.warmup import pad_start, warmup_bars

if TYPE_CHECKING:  # composed.py reaches back here through conditions -> chart_body
    from arts_charts.composed import ComposedBars
    from arts_charts.live_grid import ChartStream

log = logging.getLogger("arts_charts")

BarSource = Callable[[str, str, str, str], Awaitable[tuple[list[dict], dict]]]
#: The server default when a request names no provider (ARTS_CHARTS_DEFAULT_PROVIDER).
PROVIDER = "yfinance"
#: Every history provider a chart may name; one this server has no source for is a 422.
PROVIDERS = ("yfinance", "eodhd", "massive", "temporaldb")


def default_provider() -> str:
    """The provider of a chart that names none: ARTS_CHARTS_DEFAULT_PROVIDER, read per call."""
    return os.environ.get("ARTS_CHARTS_DEFAULT_PROVIDER", PROVIDER)

#: live-grid's /series failure body, key for key, so a client reads it unchanged.
ERROR_CACHE = {"cache": "error", "rows_from_cache": 0, "rows_from_upstream": 0,
               "rows_from_ticks": 0, "gaps_fetched": 0, "upstream_ms": 0.0, "kdb_ms": 0.0,
               "seam": None, "rows_from_vault": 0, "vault_days": [], "vault_fetched": [],
               "vault_refused": False}


def brief(exc: BaseException) -> str:
    """A client-safe account of a failure: httpx's own text embeds the upstream URL."""
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code == 403:  # any provider's 403; ODP answers a Massive entitlement failure this way
            return "not entitled"
        return f"HTTP {exc.response.status_code}"
    return type(exc).__name__


def close_reason(exc: BaseException) -> str:
    """A websocket close reason: the limit is 123 bytes, not characters."""
    return str(exc).encode("utf-8")[:123].decode("utf-8", errors="ignore")


def refuse(params: ChartParams) -> None:
    """Raise Refused for what this server cannot serve: another provider, an
    interval the provider does not list, or a study that asks for EODHD's engine."""
    if params.provider not in PROVIDERS:
        raise Refused(f"provider {params.provider!r} is not served; served: "
                      f"{', '.join(PROVIDERS)}")
    if params.bar_start not in ("open", "clock"):
        raise Refused(f"bar_start {params.bar_start!r} is not served; served: open, clock")
    check_width(params.interval)
    servable_interval(params.interval, params.provider,
                      wants_clock(params.interval, params.symbol, params.bar_start))
    macro = (load_macros_all().get(params.macro)
             if params.macro and params.macro != "none" else None)
    for req in all_reqs(assign(macro, parse_indicators(params.indicators))):
        if (req.source or params.source) == "eodhd":
            raise Refused(f"{req.name}: source=eodhd is not served; every study here is "
                          f"computed locally in Polars")


# The door's `symbol` rule (funnel-gateway policy.mjs TA_SYMBOL_RE) without its "=F" arm, which
# the indicators grammar cannot carry: the server's ticker rule (spec 2026-11-13 cross-symbol §3).
TICKER = re.compile(r"[A-Za-z0-9.^_-]{1,24}")
MAX_VERSUS = 4


def versus(params: ChartParams) -> tuple[list[str], dict[str, str]]:
    """The other tickers this chart's cross-symbol studies read -- at most MAX_VERSUS, each a
    ticker -- and, for every one not served, the note its studies get instead."""
    macro = (load_macros_all().get(params.macro)
             if params.macro and params.macro != "none" else None)
    wanted: list[str] = []
    refused: dict[str, str] = {}
    for req in all_reqs(assign(macro, parse_indicators(params.indicators))):
        vs = vs_of(req)
        if vs is None or vs in wanted or vs in refused:
            continue
        if TICKER.fullmatch(vs) is None:
            refused[vs] = f"not a ticker: {vs}"
        elif len(wanted) == MAX_VERSUS:
            refused[vs] = f"cross-symbol studies are limited to {MAX_VERSUS} other tickers"
        else:
            wanted.append(vs)
    return wanted, refused


def session_seconds(sessions, symbol: str, day: str) -> float | None:
    """The regular session's length on `day`, in seconds, or None.

    What warmup.ts's padStart reads: the US session, and None -- "no
    calendar", padded as a 6.5h session -- for a symbol with no exchange
    calendar here (crypto, forex), or a calendar that cannot be read.
    """
    if classify(symbol) != "us":
        return None
    try:
        opened, closed = sessions.open_close(symbol, date.fromisoformat(day))
    except Exception as exc:  # noqa: BLE001 - a missing calendar pads generously, it does not fail
        log.warning("warm-up: no session hours for %s on %s (%s); assuming 6.5h", symbol, day, exc)
        return None
    return (closed - opened).total_seconds()


def router(bars: ComposedBars, calendar: ExchangeCalendar | None = None,
           default_provider: str = PROVIDER, chart_stream: ChartStream | None = None) -> APIRouter:
    """The five routes over `bars`; a request naming no provider gets `default_provider`.
    Custom studies load from TA_STUDIES_DIR now, before the catalog is projected,
    exactly as live-grid's create_app did. The card's combined socket (stream.py) shares the
    study feed with /ta_series_ws and takes its candles from `chart_stream`."""
    api = APIRouter()
    studies.load_all()
    sessions = UsEquitySessions(classify, calendar)
    calculations = SharedCalculations()

    async def fetch(symbol: str, interval: str, start: str, end: str, provider: str,
                    session: str = "extended", fresh: bool = False, bar_start: str = "open"):
        return await bars(symbol, interval, start, end, provider, session=session, fresh=fresh,
                          bar_start=bar_start)

    async def fetch_versus(params: ChartParams, tickers: list[str], start: str, end: str,
                           fresh: bool = False) -> dict[str, object]:
        """Each `vs` ticker's (bars, meta), or the exception its fetch raised: the card's
        interval, window, provider and session (spec 2026-11-13 cross-symbol §3)."""
        got = await asyncio.gather(
            *(fetch(t, params.interval, start, end, params.provider, params.session, fresh,
                  params.bar_start)
              for t in tickers), return_exceptions=True)
        return dict(zip(tickers, got))

    def window(start: str | None, end: str | None) -> tuple[str, str]:
        today = date.today()
        return (start or str(today - timedelta(days=365)), end or str(today))

    def warmup_for(params: ChartParams):
        """The daily sessions before a chart, for a `bd` window (live-grid warmup_for).

        ponytail: a failed fetch is kept for the life of the closure, so an
        outage costs one call per socket rather than one per push.
        """
        memo: dict = {}

        async def _load(first, n_sessions: int):
            key = (first.date(), n_sessions)
            if key not in memo:
                try:
                    rows, _ = await fetch(
                        params.symbol, "1d",
                        str(first.date() - timedelta(days=n_sessions * 3 + 10)), str(first.date()),
                        params.provider)
                    memo[key] = bars_to_frame(rows, basis=params.basis)
                except Exception as exc:  # noqa: BLE001 - a missing warm-up must not kill the chart
                    log.warning("bd warm-up unavailable for %s: %s", params.symbol, exc)
                    memo[key] = None
            return memo[key]
        return _load

    async def series_state(params: ChartParams, warmup, answer, versus_answers=None, refused=None,
                           requests=None, executor=None):
        """One computation of a study chart over an answer already fetched:
        (panes, frame, annotations, meta, bars_error). `answer` is the bar
        source's (bars, meta) or the exception it raised; a failure degrades
        to no bars, as live-grid's socket always did. A bad macro or indicator
        RAISES (KeyError, ValueError) -- the socket closes on it, the snapshot
        answers 404/422. `versus_answers` are fetch_versus's; a failed one leaves only its
        studies off with `bars unavailable for <vs>`, beside `refused`'s notes."""
        if isinstance(answer, BaseException):
            log.warning("bars unavailable for %s: %s", params.symbol, answer)
            rows, meta, bars_error = [], {}, answer
        else:
            (rows, meta), bars_error = answer, None
        if params.session == "regular":
            rows = regular_only(rows, params.symbol, params.interval)
        others, refused = {}, dict(refused or {})
        for vs, got in (versus_answers or {}).items():
            if isinstance(got, BaseException):
                log.warning("bars unavailable for %s: %s", vs, got)
                refused[vs] = f"bars unavailable for {vs}"
                continue
            vs_rows = got[0]
            if params.session == "regular":
                vs_rows = regular_only(vs_rows, vs, params.interval)
            others[vs] = bars_to_frame(vs_rows, basis=params.basis)
        panes, frame, annotations = await build_payload(
            params, bars_to_frame(rows, basis=params.basis),
            warmup=warmup, others=others, refused=refused, requests=requests, executor=executor,
            shared=calculations,
        )
        return panes, frame, annotations, meta, bars_error

    async def auto_warmup(params: ChartParams, raw_start: str | None, s: str):
        """`warmup=auto`: (start, warmup_start, warmup_bars) -- live-grid's rule, verbatim."""
        if not raw_start:
            return s, None, 0
        if re.fullmatch(r"0+[smhdw]", params.interval):
            raise StudyError(f"interval {params.interval!r} has no length")
        macro = (load_macros_all().get(params.macro)
                 if params.macro and params.macro != "none" else None)
        reqs = all_reqs(assign(macro, parse_indicators(params.indicators)))
        n_bars = warmup_bars(
            [{"name": r.name, "params": r.params} for r in reqs],
            lambda name: list(REGISTRY[name].windows) if name in REGISTRY else None,
        )
        if calendar:
            await calendar.load_around(XNYS, datetime.fromisoformat(s[:10]).replace(tzinfo=timezone.utc))
        seconds = await asyncio.to_thread(session_seconds, sessions, params.symbol, s[:10])
        padded = pad_start(s[:10], n_bars, params.interval, seconds)
        return padded, padded, n_bars

    from arts_charts.study_results import study_router
    api.include_router(study_router(fetch, series_state, default_provider))

    @api.get("/ta_registry")
    async def ta_registry() -> JSONResponse:
        # eodhd: null on every entry -- there is no EODHD source behind this router,
        # so the client's advanced_chart_eodhd widget lists nothing. Projected per
        # request, so an installed study appears without a restart.
        return JSONResponse([{**entry, "eodhd": None} for entry in catalog()])

    @api.get("/health")
    async def health() -> dict:
        """Liveness, and the engine version (spec 2026-11-04 §3: verify_charts compares it
        with live-grid's)."""
        return {"status": "ok", "openbq_ta": openbq_ta.__version__,
                "study_calculations": calculations.stats()}

    def studies_folder():
        """The studies folder, or 404 when managing studies is off (TA_STUDIES_API)."""
        directory = studies.studies_dir()
        if directory is None or not studies.api_enabled():
            raise HTTPException(404, "Not Found")
        return directory

    @api.get("/ta_studies")
    async def ta_studies() -> dict:
        studies_folder()
        return {"installed": installed()}

    @api.put("/ta_studies/{stem}")
    async def ta_studies_install(stem: str, request: Request) -> dict:
        directory = studies_folder()
        if stem == studies.PACK_STEM:
            raise HTTPException(409, "the Art's Charts pack is installed by the server itself")
        body = await request.body()
        if len(body) > 262_144:
            raise HTTPException(413, "a study file is at most 256 KiB")
        try:
            # In the event loop, not a thread: the registry is a plain dict that every
            # chart request reads.
            names = studies.install(directory, stem, body.decode("utf-8"))
        except (StudyError, UnicodeDecodeError) as exc:
            raise HTTPException(400, str(exc)) from None
        return {"stem": stem, "studies": names}

    @api.delete("/ta_studies/{stem}")
    async def ta_studies_remove(stem: str) -> dict:
        directory = studies_folder()
        if stem == studies.PACK_STEM:
            raise HTTPException(409, "the Art's Charts pack is installed by the server itself")
        names = studies.remove(directory, stem)
        if not names:
            raise HTTPException(404, f"no study file {stem!r} is installed")
        return {"removed": names}

    @api.get("/ta_macros")
    def ta_macros() -> JSONResponse:
        """Every chart macro, whole, read from disk per request (live-grid, verbatim)."""
        try:
            macros = load_macros_all()
        except Exception as exc:  # noqa: BLE001 - a bad macro must not blank the list
            log.warning("macro discovery failed: %s", exc)
            macros = {}
        wired = []
        for name, macro in sorted(macros.items()):
            try:
                wired.append(macro_to_wire(macro))
            except Exception as exc:  # noqa: BLE001 - one unserialisable macro must not 500 the list
                log.warning("skipping macro %s on /ta_macros: %s", name, type(exc).__name__)
        return JSONResponse(wired)

    @api.get("/series")
    async def series(symbol: str = "AAPL", interval: str = "1d", start: str | None = None,
                     end: str | None = None, provider: str | None = None,
                     session: str = "extended", bar_start: str = "open"):
        provider = provider or default_provider
        try:
            refuse(ChartParams(symbol=symbol, interval=interval, provider=provider,
                               bar_start=bar_start))
            bars.check(provider, interval)
        except Refused as exc:
            raise HTTPException(400, str(exc)) from exc
        except NotConfigured as exc:
            raise HTTPException(422, str(exc)) from exc
        s, e = window(start, end)
        try:
            rows, meta = await fetch(symbol, interval, s, e, provider, session, bar_start=bar_start)
        except Exception as exc:  # noqa: BLE001
            log.warning("series failed for %s: %s", symbol, exc)
            return JSONResponse(
                {"symbol": symbol, "interval": interval, "start": s, "end": e, "bars": [],
                 "cache": {**ERROR_CACHE, "error": brief(exc)}},
                status_code=502,
            )
        return {"symbol": symbol, "interval": interval, "start": s, "end": e,
                "bars": rows, "cache": meta}

    @api.websocket("/ta_series_ws")
    async def ta_series_ws(ws: WebSocket) -> None:
        """The chart client's study feed (live-grid, ported)."""
        await ws.accept()
        await study_feed(ws.query_params, ws.send_json, ws.close)

    def study_params(query, s, e) -> ChartParams:
        return ChartParams(
            symbol=query.get("symbol", "AAPL"),
            interval=query.get("interval", "1d"),
            source=query.get("source", "local"),
            macro=query.get("macro", "none"),
            indicators=with_anchor(query.get("indicators", ""), query.get("anchor")),
            start=s, end=e, provider=query.get("provider") or default_provider,
            basis=query.get("basis", "adjusted"),
            session=query.get("session", "extended"),
            bar_start=query.get("bar_start", "open"),
        )

    def checked(params: ChartParams):
        """The study feed's refusals; the versus tickers it wants when it serves `params`."""
        refuse(params)
        bars.check(params.provider, params.interval)
        wanted, refused = versus(params)
        definition_signature(params)  # validate macro existence before entering the stream
        return wanted, refused

    def study_refusal(query) -> str | None:
        """Why the study feed would refuse `query` (its close reason), or None."""
        try:
            checked(study_params(query, *window(query.get("start"), query.get("end"))))
        except Exception as exc:  # noqa: BLE001 - every refusal is the feed's own
            return close_reason(exc)
        return None

    async def study_feed(query, send, close) -> None:
        """A study socket's frames for `query`, through `send(frame)`; `close(code, reason)`
        ends it on a refusal.

        The first frame is a full `series` push. With no tick source, nothing
        moves until the pacer refetches (once a bar), so only then is anything
        pushed again: a full push when a delta cannot carry the truth, a delta
        otherwise, by live-grid's own rule. `warmup=auto` moves `start` first.
        """
        s, e = window(query.get("start"), query.get("end"))
        requested_start = s
        params = study_params(query, s, e)
        warm: dict = {}
        try:
            wanted, refused = checked(params)
        except Exception as exc:  # noqa: BLE001 - a refusal is as permanent as a bad macro
            log.warning("ta_series_ws refused for %s: %s", params.symbol, exc)
            await close(code=1011, reason=close_reason(exc))
            return
        interval_s = float(os.getenv("TA_PUSH_INTERVAL_MS", "1000")) / 1000.0
        warmup = warmup_for(params)
        previous: list[str] = []
        previous_marks: tuple[str, ...] = ()
        previous_definition: str | None = None
        previous_frame = None
        failed = False  # the last push said `bars unavailable`: the card dropped its studies
        rev = 0
        answer: object = None
        answers_versus: dict = {}
        try:
            while True:
                started = asyncio.get_running_loop().time()
                try:
                    definition = definition_signature(params)
                    definition_changed = definition != previous_definition
                    if definition_changed:
                        refuse(params)
                        if query.get("warmup") == "auto":
                            s, warm_start, warm_bars = await auto_warmup(
                                params, query.get("start"), requested_start)
                            params = dataclasses.replace(params, start=s)
                            warm = {"warmup_start": warm_start, "warmup_bars": warm_bars}
                            warmup = warmup_for(params)
                        wanted, refused = versus(params)
                except Exception as exc:  # noqa: BLE001 - invalid reload must close, not hang
                    log.warning("ta_series_ws definition refused for %s: %s", params.symbol, exc)
                    await close(code=1011, reason=close_reason(exc))
                    return
                # The card's bars and each vs ticker's are fetched together; an exception is the
                # answer (a bars outage degrades, it does not end the stream).
                fetched, fetched_versus = await asyncio.gather(
                    fetch(params.symbol, params.interval, s, e, params.provider, params.session,
                          bar_start=params.bar_start),
                    fetch_versus(params, wanted, s, e), return_exceptions=True)
                # The source hands back the SAME answer (or the same failure) until
                # something moved (composed.py): otherwise nothing is pushed. A vs
                # ticker's answer counts like the card's own (spec 2026-11-13 cross-symbol §3).
                if definition_changed or fetched is not answer or any(
                        fetched_versus[t] is not answers_versus.get(t) for t in wanted):
                    answer, answers_versus = fetched, fetched_versus
                    try:
                        with measure_phase("study_compute", rev):
                            panes, frame, annotations, _, bars_error = await series_state(
                                params, warmup, answer, answers_versus, refused)
                    except Exception as exc:  # noqa: BLE001 - bad macro/indicator: end the stream
                        log.warning("ta_series_ws failed for %s: %s", params.symbol, exc)
                        await close(code=1011, reason=close_reason(exc))
                        return
                    subtitle = chart_subtitle(params)
                    if bars_error is not None:
                        subtitle += f"  ·  bars unavailable: {brief(bars_error)}"
                    dates = [str(d) for d in frame["date"].to_list()] if frame.height else []
                    marks = tuple(sorted({a.column for a in annotations}))
                    # After a failed push the card holds no studies to apply a delta to, so the
                    # recovery is a whole series too.
                    if (rev == 0 or definition_changed or any_repaints(panes) or bars_error is not None
                            or failed or marks != previous_marks):
                        payload = build_series_payload(
                            frame, panes, params.symbol, subtitle, annotations, params.source)
                        with measure_phase("socket_send", rev):
                            await send({"type": "series", "rev": rev, **payload, **warm})
                    else:
                        payload = series_delta(
                            frame, panes,
                            delta_start(panes, previous, dates, frame, params.symbol, previous_frame),
                            annotations, params.source,
                        )
                        with measure_phase("socket_send", rev):
                            await send({"type": "delta", "rev": rev, **payload})
                    previous, previous_marks, rev = dates, marks, rev + 1
                    failed = bars_error is not None
                    previous_definition, previous_frame = definition, frame
                elapsed = asyncio.get_running_loop().time() - started
                await asyncio.sleep(max(0.0, interval_s - elapsed))
        except WebSocketDisconnect:
            return
        except Exception as exc:  # noqa: BLE001
            log.warning("ta_series_ws ended for %s: %s", params.symbol, exc)
            return

    api.include_router(stream_router(study_feed, chart_stream, study_refusal))

    @api.get("/ta_snapshot")
    async def ta_snapshot(symbol: str = "AAPL", interval: str = "1d", source: str = "local",
                          macro: str = "none", indicators: str = "",
                          anchor: str | None = None, start: str | None = None,
                          end: str | None = None, provider: str | None = None,
                          basis: str = "adjusted", session: str = "extended",
                          warmup: str = "none", fresh: bool = False,
                          bar_start: str = "open") -> JSONResponse:
        """`/ta_series_ws`'s first frame over plain HTTP, plus what it was built from.

        No "degrade and keep going": a refusal is a 400, an unknown macro or
        indicator a 404, a bad parameter a 422, and bars that cannot be had a
        502 that names no upstream detail. `fresh` skips the pacer's reused answer (the
        watch worker judges a completed bar, never a read made while it formed).
        """
        s, e = window(start, end)
        params = ChartParams(symbol, interval, source, macro, with_anchor(indicators, anchor),
                             s, e, provider or default_provider, basis, session, bar_start)
        try:
            refuse(params)
            bars.check(params.provider, params.interval)  # NotConfigured: the 422 below
            warm_start, warm_bars = None, 0
            if warmup == "auto":
                s, warm_start, warm_bars = await auto_warmup(params, start, s)
                params = dataclasses.replace(params, start=s)
            wanted, refused = versus(params)
            try:
                answer: object = await fetch(symbol, interval, s, e, params.provider,
                                             params.session, fresh, params.bar_start)
            except Exception as exc:  # noqa: BLE001 - becomes the 502 below, never the upstream text
                answer = exc
            panes, frame, annotations, meta, bars_error = await series_state(
                params, warmup_for(params), answer,
                # A failed card fetch is a 502 below, so its vs bars are not asked for.
                {} if isinstance(answer, BaseException) else await fetch_versus(params, wanted, s, e, fresh),
                refused)
        # The server's and its TA engine's own refusals say why; any other KeyError/ValueError is a fixed detail,
        # its text only in the log (CodeQL py/stack-trace-exposure).
        except Refused as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        except Unknown as exc:
            return JSONResponse({"detail": str(exc).strip("'\"")}, status_code=404)
        except (NotConfigured, StudyError) as exc:
            return JSONResponse({"detail": str(exc)}, status_code=422)
        except KeyError as exc:
            log.warning("ta_snapshot %s: %r", symbol, exc)
            return JSONResponse({"detail": "the chart request names something that does not exist"},
                                status_code=404)
        except ValueError as exc:
            log.warning("ta_snapshot %s: %r", symbol, exc)
            return JSONResponse({"detail": "the chart request is not valid"}, status_code=422)
        if bars_error is not None:
            return JSONResponse({"detail": "bars unavailable"}, status_code=502)
        payload = build_series_payload(frame, panes, params.symbol, chart_subtitle(params),
                                       annotations, params.source)
        return JSONResponse({
            **payload,
            "annotations": [{"column": a.column, "source": a.source, "note": a.note}
                            for a in annotations],
            "chosen_provider": params.provider,
            "reason": "requested",
            # ponytail: every bar is called history, live-grid's included; meta.live says
            # whether the session is live. Mark bars by origin if a reader ever needs it.
            "bar_origin": ["history"] * frame.height,
            "meta": meta,
            "warmup_start": warm_start,
            "warmup_bars": warm_bars,
        })

    return api
