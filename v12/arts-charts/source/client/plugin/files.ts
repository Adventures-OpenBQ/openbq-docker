// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import type { HostDialog, HostFs } from "../src";

/** Renderer-owned preferences and layouts persist with the card, including across guest reloads. */
export function bindChartFiles(read: () => Record<string,string>, commit: (files: Record<string,string>) => void) {
  const pending = new Map<string,string>();
  const get = (path: string) => {
    const value = pending.get(path) ?? read()[path];
    if (typeof value !== "string") throw new Error("Missing chart file: " + path);
    return value;
  };
  const fs: HostFs = {
    exists: async path => pending.has(path) || Object.hasOwn(read(), path),
    readTextFile: async path => get(path),
    writeTextFile: async (path, data) => { pending.set(path,data); },
    readDir: async path => Object.keys(read()).filter(name=>name.startsWith(path+"/")).map(name=>({name:name.slice(path.length+1),isFile:true,isDirectory:false})),
    rename: async (from,to) => {
      const files = { ...read(), [to]:get(from) };
      delete files[from];
      pending.delete(from);
      commit(files);
    },
    remove: async path => {
      pending.delete(path);
      const files = read();
      if (Object.hasOwn(files,path)) { delete files[path]; commit(files); }
    },
    mkdir: async () => {},
    stat: async path => ({size: new TextEncoder().encode(get(path)).byteLength}),
  };
  const pick: HostDialog["open"] = options => new Promise(resolve=>{
    const input = document.createElement("input");
    input.type = "file";
    input.accept = options.filters?.flatMap(f=>f.extensions.map(ext=>"."+ext)).join(",") ?? "";
    input.oncancel = ()=>resolve(null);
    input.onchange = async () => {
      const file=input.files?.[0];
      if (!file || file.size > 4 * 1024 * 1024) { resolve(null); return; }
      const name = "import/"+file.name;
      try { pending.set(name, await file.text()); resolve(name); } catch { resolve(null); }
    };
    input.click();
  });
  return {fs,pick};
}
