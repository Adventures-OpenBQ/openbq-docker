# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""verify-worker.sh only: a stand-in for agent-rita, run from the openbq-worker image. POST
/v1/query answers one fixed text reply as the SSE the worker's client parses (rita.py:
`event: copilotMessageChunk` / `data: {"delta": ...}`). No model, no network."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPLY = "fake-rita reply: the watched widget condition held."


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path != "/v1/query":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = f"event: copilotMessageChunk\ndata: {json.dumps({'delta': REPLY})}\n\n".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


ThreadingHTTPServer(("0.0.0.0", 7777), Handler).serve_forever()
