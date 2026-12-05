// Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: BUSL-1.1
import { useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { ArtsChartsRenderer, configureArtsCharts, type ArtsChartsHost, type ChartCardState } from "../src";
import { cardFromBody, type ChartDocument } from "../src/lib/chartDocument";
import type { CatalogEntry } from "../src/lib/chart/studyExpression";
import { studySocketUrl } from "../src/lib/chartServer";
import { literalDates } from "../src/host/literalDates";
import { fromDate, getLocalTimeZone } from "@internationalized/date";
import { wireDatetime } from "../src/lib/dates";
import { addBusinessDays } from "../src/lib/tradingCalendar";
import { bindChartFiles } from "./files";
import { createChartStream } from "../src/lib/chartStream";
import manifest from "./plugin.json";
import "../src/arts-charts.css";
import "../../dev/tokens.css";
import "./frame.css";

type Saved = { document?: { id: string; revision: number }; chart?: ChartCardState; files?: Record<string,string>; params?: Record<string,string> };
type Traits = { params: Record<string,string | string[]>; state: Saved | null; theme: { mode: "dark" | "light" }; capabilities: string[] };
interface Model {
  get<K extends keyof Traits>(key: K): Traits[K];
  set<K extends keyof Traits>(key: K, value: Traits[K]): void;
  save_changes(): void;
  on(event: string, callback: (content?: unknown) => void): void;
  off(event: string, callback: (content?: unknown) => void): void;
}
type Invoke = (command: string, args: object, options?: { signal?: AbortSignal; buffers?: ArrayBufferView[] }) => Promise<[unknown, DataView[]]>;
const backend = { id: "card", name: "Art's Charts", baseUrl: "" };
const widget = { id: "arts_chart", params: manifest.contributes.widgets[0].params ?? [] };
const defaults = Object.fromEntries(widget.params.map(p => [p.paramName, p.value]));
// A multiSelect param (the symbol list) arrives as an array or a comma string and the renderer takes a comma
// string. It is always written back as an array: FINOS refuses a changed multiSelect value that is not one,
// and BDOBB joins one (MS-1b).
const multi = widget.params.filter(p => "multiSelect" in p && p.multiSelect).map(p => p.paramName);
const flat = (p?: Traits["params"]): Record<string,string> =>
  Object.fromEntries(Object.entries(p ?? {}).map(([key, value]) => [key, Array.isArray(value) ? value.join(",") : value]));
const toHost = (p: Record<string,string>): Traits["params"] => ({...p, ...Object.fromEntries(multi.filter(key => key in p)
  .map(key => [key, p[key].split(",").map(item => item.trim()).filter(Boolean)]))});
// FINOS refuses a params write naming a param the manifest does not declare (out_of_scope), so the chart's own
// params (`panels`, `source`, `provider`) live in the card's state and are handed back with the declared ones.
const declared = new Set(widget.params.map(p => p.paramName));
const only = (p: Record<string,string>, isDeclared: boolean) => Object.fromEntries(Object.entries(p).filter(([key]) => declared.has(key) === isDeclared));
const defaultState: ChartCardState = {};
const rangeEnd: ArtsChartsHost["dates"]["resolveExpression"] = (value, now, zone, ctx) => {
  // As in the host grammar: `T` is this instant, `m` a month like `mo`, and `bd` counts the card's trading days.
  const anchors: Record<string,Date | undefined> = { now, T: now, S: ctx?.start, E: ctx?.end, earliest: ctx?.bounds?.min, latest: ctx?.bounds?.max };
  const match = /^(now|T|S|E|earliest|latest)(?:([+-])(\d+)(mo|min|m|bd|d|h))?$/.exec(value);
  const anchor = match && anchors[match[1]];
  if (!anchor || !match) return null;
  const time = fromDate(anchor, zone || getLocalTimeZone());
  const amount = Number(match[3]) * (match[2] === "-" ? -1 : 1);
  if (match[4] === "bd") return ctx?.calendar ? addBusinessDays(ctx.calendar, time, amount) : null;
  return !match[2] ? time : time.add({ [{ mo: "months", m: "months", d: "days", h: "hours", min: "minutes" }[match[4]]!]: amount });
};
const dates: ArtsChartsHost["dates"] = {
  ...literalDates, resolveExpression: rangeEnd,
  resolveValue(type, text, ctx = {}) {
    const parsed = rangeEnd(text, ctx.now ?? new Date(), ctx.zone, ctx);
    return parsed ? wireDatetime(parsed) : literalDates.resolveValue(type, text, ctx);
  },
  previewExpression(_type, text, ctx = {}) {
    const parsed = rangeEnd(text, ctx.now ?? new Date(), ctx.zone, ctx);
    return parsed ? { text: wireDatetime(parsed), fallback: false } : null;
  },
};
function ask(message: string) {
  return new Promise<boolean>(resolve => {
    const dialog = document.createElement("dialog");
    const label = document.createElement("p");
    label.textContent = message;
    dialog.append(label);
    for (const [text, answer] of [["Cancel", false], ["Confirm", true]] as const) {
      const button = document.createElement("button");
      button.textContent = text;
      button.onclick = () => dialog.close(String(answer));
      dialog.append(button);
    }
    dialog.onclose = () => { resolve(dialog.returnValue === "true"); dialog.remove(); };
    document.body.append(dialog);
    dialog.showModal();
  });
}
export default {
  render({ model, el, experimental, signal }: { model: Model; el: HTMLElement; experimental: { invoke: Invoke }; signal: AbortSignal }) {
    const write = <K extends keyof Traits>(key: K, value: Traits[K]) => {
      if (key === "params") follow(flat(value as Traits["params"]));
      model.set(key, value);
      model.save_changes();
    };
    const files = bindChartFiles(() => model.get("state")?.files ?? {}, saved => write("state", { ...model.get("state"), files: saved }));
    const command = experimental.invoke;
    // Every read is one operation of the card's endpoint (server query.py): its args are that read's query.
    const read = async (op: string, args: Record<string, string>, requestSignal = signal) => {
      const [value] = await command("core:data:query", { body: { op, args } }, { signal: requestSignal });
      return value;
    };
    let registry: Promise<CatalogEntry[]> | undefined;
    const catalog = () => registry ??= read("ta_registry", {}).then(value => {
      if (!Array.isArray(value)) throw Error("Invalid study catalog");
      return value as CatalogEntry[];
    }).finally(() => { registry = undefined; });
    const save = async (filename: string, bytes: Uint8Array) => {
      await command("core:download:save", { filename }, { buffers: [bytes], signal });
      return true;
    };
    let theme = model.get("theme")?.mode ?? "dark";
    // core:data:stream: the host's `stream` and `stream-status` events arrive as msg:custom content. Receive-only.
    const stream = createChartStream();
    const onStream = (content?: unknown) => stream.receive(content);
    model.on("msg:custom", onStream);
    // The host opens the stream from the widget's declared params: once one changes, the old socket's view is not
    // this card's, and nothing streamed is drawn until the host's new socket says `connecting`.
    const streamed = (p?: Record<string,string>) => JSON.stringify(widget.params.map(({ paramName }) => ({...defaults, ...p})[paramName]));
    let streamedNow = streamed(flat(model.get("params")));
    function follow(p?: Record<string,string>) {
      const next = streamed(p);
      if (next !== streamedNow) { streamedNow = next; stream.invalidate(); }
    }
    configureArtsCharts({
      dates, chartStream: stream,
      fetchWidgetPath: (_backend, path, params) => path === "ta_registry" ? catalog() : read(path, params),
      // Study URLs identify queries only. The reader uses the host's authenticated GET.
      buildWidgetWsUrl: (_backend, _widget, params) => params?.symbol && (params.indicators || (params.macro && params.macro !== "none"))
        ? studySocketUrl("arts-study://card/ta_snapshot", params) : null,
      readStudySnapshot: (query, abort) => read("ta_snapshot", query, abort),
      fs: files.fs, dialog: { open: files.pick, confirm: ask },
      saveBinaryFile: (name, _filter, bytes) => save(name, bytes),
      saveTextFile: (name, _filter, text) => save(name, new TextEncoder().encode(text)),
      openUrl: async url => { await command("core:ui:open-link", { url }, { signal }); },
      log: (level, message) => console[level === "error" ? "error" : "info"](message),
      useResolvedTheme: () => theme,
      groups: { createGroup: async () => null, joinGroup: async () => {}, dropUngroupable: async () => {} },
      components: {
        DatetimePicker: ({ label, value, onChange }) => <input aria-label={label} value={value} onChange={e => onChange(e.target.value)} />,
        RelativeTab: ({label,value,onApply}) => <input aria-label={label} defaultValue={value} onBlur={e=>onApply(e.target.value)} />,
        AnchorChips: () => null, GroupLink: () => null,
      },
    });
    const root = createRoot(el);
    const patch = (partial: Partial<ChartCardState>) => {
      const saved = model.get("state") ?? {};
      write("state", {...saved, chart: {...saved.chart, ...partial}});
    };
    // The host appends one "bound:<param>" per group-linked param to capabilities; a host that has no groups never does.
    const boundParams = () => (model.get("capabilities") ?? []).filter(c => c.startsWith("bound:")).map(c => c.slice(6));
    const param = (partial: Record<string,string>) => {
      const own = only(partial, false);
      if (Object.keys(own).length) write("state", {...model.get("state"), params: {...model.get("state")?.params, ...own}});
      if (Object.keys(own).length < Object.keys(partial).length) write("params", toHost({...flat(model.get("params")), ...only(partial, true)}));
    };
    // The chart's own interval and studies go into params, so the stream follows them; a group-bound param is the group's.
    const streamParams = (values: Record<string,string>) => {
      const bound = new Set(boundParams());
      const changes = Object.fromEntries(Object.entries(values).filter(([key]) => !bound.has(key)));
      if (Object.keys(changes).length) param(changes);
    };
    function Chart({ params, state }: { params: Record<string,string>; state: ChartCardState }) {
      const [controls, setControls] = useState<ReactNode>(null);
      const [open, setOpen] = useState(false);
      return <section className="optional-arts-chart">
        <button type="button" className="chart-settings-toggle" aria-expanded={open} onClick={()=>setOpen(!open)}>Chart settings</button>
        {open && <div className="optional-chart-controls">{controls}</div>}
        <ArtsChartsRenderer widget={widget} backend={backend} state={state} params={params} capabilities={model.get("capabilities")}
          controlsSlot={setControls} paramsOpen={open} onOpenParams={()=>setOpen(true)} onOk={()=>setOpen(false)}
          onParam={param} onStreamParams={streamParams} onPatch={patch} onClear={()=>write("state",{...model.get("state"),chart:{}})} refreshKey={0}/>
      </section>;
    }
    let loadedId: string | undefined;
    let documentRead: AbortController | undefined;
    let pending = false;
    let documentError = "";
    function selectDocument(id: string) {
      documentRead?.abort();
      loadedId = id;
      pending = false;
      documentError = "";
      if (!id) {
        const saved = model.get("state");
        if (saved?.document) write("state", { files: saved.files });
        return;
      }
      const controller = new AbortController();
      documentRead = controller;
      const before = flat(model.get("params"));
      pending = true;
      void Promise.all([read("charts/" + id, {}, controller.signal), catalog()]).then(([data, entries]) => {
        if (controller.signal.aborted) return;
        const doc = data as ChartDocument;
        if (doc.id !== id || doc.deleted || doc.body?.schema !== "chart/1") throw Error("Invalid chart document");
        const saved = model.get("state") ?? {};
        if (saved.document?.id === id && saved.document.revision === doc.revision) return;
        const restored = cardFromBody(doc.body, name => entries.find(entry => entry.name.toLowerCase() === name.toLowerCase()));
        const currentParams = flat(model.get("params"));
        const bound = new Set(boundParams());
        const editable = Object.entries({...restored.params, interval: doc.body.interval})
          .filter(([key]) => !bound.has(key) && currentParams[key] === before[key]);
        // Publish chart and params together. A linked symbol changing while the GET was in flight wins.
        const restoredParams = {...currentParams, ...Object.fromEntries(editable)};
        model.set("state", {...saved, document: {id, revision: doc.revision}, chart: restored.state, params: {...saved.params, ...only(restoredParams, false)}});
        follow(restoredParams);
        model.set("params", toHost(only(restoredParams, true)));
        model.save_changes();
      }).catch(error => {
        if (!controller.signal.aborted) documentError = "Could not load the saved chart: " + (error instanceof Error ? error.message : String(error));
      }).finally(() => {
        if (controller.signal.aborted) return;
        pending = false;
        draw();
      });
    }
    const draw = () => {
      theme = model.get("theme")?.mode ?? "dark";
      document.documentElement.dataset.theme = theme;
      if (!model.get("capabilities")?.includes("core:data:query")) {
        root.render(<p role="alert">Art’s Charts requires a host with backend data access.</p>);
        return;
      }
      follow(flat(model.get("params")));
      const saved = model.get("state");
      const params = {...defaults,...flat(model.get("params")),...saved?.params};
      if (params.chart_id !== loadedId) selectDocument(params.chart_id);
      if (pending || (documentError && saved?.document?.id !== params.chart_id)) {
        root.render(<p role={pending ? "status" : "alert"}>{pending ? "Loading saved chart…" : documentError}</p>);
        return;
      }
      const state = saved?.chart ?? defaultState;
      const grouped = boundParams();
      root.render(<>{documentError && <p role="alert">{documentError}</p>}
        <Chart params={params} state={grouped.includes("interval") ? {...state, interval:params.interval} : state}/>
      </>);
    };
    const traits = ["params","state","theme","capabilities"];
    traits.forEach(key => model.on("change:" + key, draw));
    draw();
    return () => { traits.forEach(key => model.off("change:" + key, draw)); documentRead?.abort(); model.off("msg:custom", onStream); root.unmount(); };
  },
};
