// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

// The unit tests run from the source folder, so a module the Dockerfile forgets to copy passes
// there and stops the built image at startup (state-local.mjs did, 2026-12-01).
test("the image copies every module its entry points import", () => {
  const read = name => readFileSync(new URL(`./${name}`, import.meta.url), "utf8");
  const copied = new Set(read("Dockerfile").match(/^COPY (.+\.mjs) \.\/$/m)[1].split(" "));
  const seen = new Set(), todo = ["entry.mjs", "healthcheck.mjs", "verify.mjs", "check-upstreams.mjs"];
  while (todo.length) {
    const name = todo.pop();
    if (seen.has(name)) continue;
    seen.add(name);
    for (const [, next] of read(name).matchAll(/(?:from|import)\s*\(?\s*["']\.\/([\w.-]+\.mjs)["']/g)) todo.push(next);
  }
  assert.deepEqual([...seen].filter(name => !copied.has(name)), []);
});
