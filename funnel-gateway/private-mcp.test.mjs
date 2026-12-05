// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
// SPDX-License-Identifier: Apache-2.0
import assert from "node:assert/strict";
import test from "node:test";
import { upstreamPath } from "./policy.mjs";

test("provider MCP and its children are private", () => {
  for (const route of ["yfinance/mcp", "yfinance/mcp/tvchart/targets", "yfinance/mcp/rrg/targets", "other/mcp/tools"]) {
    assert.equal(upstreamPath(new URL("/api/api/v1/" + route, "https://example.invalid"), {}), null);
  }
});
