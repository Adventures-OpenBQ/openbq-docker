// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0

import { request } from "node:http";
import { pathToFileURL } from "node:url";
import { readConfig } from "./config.mjs";

/**
 * Check discovery instead of a provider route: stacks without the standard equity
 * extension still serve /widgets.json. The pair must return a nonempty JSON
 * catalogue, and the same request without it must be challenged. No provider is called.
 */
export async function checkUpstreams(config) {
  const catalogue = headers => new Promise((resolve, reject) => {
    const req = request(new URL("/widgets.json", config.apiOrigin), {
      headers, signal: AbortSignal.timeout(10000),
    }, res => {
      const chunks = [];
      let bytes = 0;
      res.on("data", chunk => {
        bytes += chunk.length;
        if (bytes > 16 * 1024 * 1024) {
          req.destroy(new Error("API catalogue preflight failed: response exceeds 16 MiB"));
        } else chunks.push(chunk);
      });
      res.on("error", reject);
      res.on("end", () => resolve({ code: res.statusCode, type: res.headers["content-type"], body: Buffer.concat(chunks).toString("utf8") }));
    });
    req.on("error", reject); req.end();
  });
  const authenticated = await catalogue({ Authorization: config.apiAuthorization });
  if (authenticated.code !== 200) throw new Error(`API auth preflight failed (HTTP ${authenticated.code})`);
  let widgets;
  try { widgets = JSON.parse(authenticated.body); } catch { /* rejected below without logging response contents */ }
  if (authenticated.type?.split(";")[0].trim().toLowerCase() !== "application/json" ||
      widgets === null || typeof widgets !== "object" || Array.isArray(widgets) || Object.keys(widgets).length === 0) {
    throw new Error("API catalogue preflight failed: expected a nonempty JSON widget catalogue");
  }
  const open = await catalogue({});
  if (open.code !== 401) throw new Error(`API lock preflight failed: no credential answered HTTP ${open.code}, wanted 401`);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    await checkUpstreams(readConfig());
    console.log("PASS: openbq-api authenticates the stack pair and is locked. No provider data requested.");
  } catch (error) { console.error(`STOP: ${error.message}; no public route should be opened.`); process.exitCode = 1; }
}
