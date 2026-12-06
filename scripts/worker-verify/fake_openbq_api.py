# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""verify-worker.sh only: a stand-in for openbq-api, run from the openbq-worker image.
/widgets.json lists one table widget (a dict keyed by widget id, as the real client reads it);
its endpoint serves rows a probe can replace (POST /probe {"rows": [...]}). Every route demands
the verify stack's Basic pair (OPENBB_API_USERNAME / _PASSWORD), as openbq-api does with auth on."""
import base64
import json
import os
import secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

WIDGETS = {"prices": {"endpoint": "/api/prices", "type": "table", "data": {"dataKey": "rows"}}}
ROWS = [{"sym": "A", "px": 10}]  # below the verify condition until a probe moves it
EXPECTED = "Basic " + base64.b64encode(
    f"{os.environ['OPENBB_API_USERNAME']}:{os.environ['OPENBB_API_PASSWORD']}".encode()).decode()


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, body=None):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", "Basic")
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _authed(self):
        if secrets.compare_digest(self.headers.get("Authorization", "").encode(), EXPECTED.encode()):
            return True
        self._send(401)
        return False

    def do_GET(self):
        if not self._authed():
            return
        path = self.path.split("?")[0]
        if path == "/widgets.json":
            self._send(200, WIDGETS)
        elif path == "/api/prices":
            self._send(200, {"rows": ROWS})
        else:
            self._send(404, {"detail": "not found"})

    def do_POST(self):
        if not self._authed():
            return
        if self.path != "/probe":
            return self._send(404, {"detail": "not found"})
        try:
            rows = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))["rows"]
            assert isinstance(rows, list) and all(isinstance(r, dict) for r in rows)
        except (ValueError, KeyError, AssertionError):
            return self._send(422, {"detail": 'expected {"rows": [object, ...]}'})
        ROWS[:] = rows
        self._send(200, {"rows": ROWS})


ThreadingHTTPServer(("0.0.0.0", 6900), Handler).serve_forever()
