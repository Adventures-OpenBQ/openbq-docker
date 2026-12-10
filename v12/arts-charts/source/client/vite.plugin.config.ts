// Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
// SPDX-License-Identifier: BUSL-1.1
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    target: "safari16.4", outDir: "dist/plugin", emptyOutDir: true,
    lib: { entry: "plugin/entry.tsx", formats: ["es"], fileName: () => "entry.js", cssFileName: "entry" },
    rollupOptions: { output: { inlineDynamicImports: true } },
  },
});
