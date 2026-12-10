# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""openbq-massive on this line's ODP: the locked packages and the standard routers.

Run where openbq-massive is installed (the Dockerfile's api image; v9/massive/verify.py
runs this module at build time):

    python -m unittest discover -s v9/massive/tests

No Massive key and no network.
"""
import json
import os
import subprocess
import sys
import textwrap
import unittest

MIRRORS = 41  # mirror commands under /massive/ on the locked ODP with the standard routers


def _run(code: str, **env: str) -> dict:
    """Run `code` in a fresh interpreter (its own Env and app); return its JSON."""
    run = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(code)],
        env={**os.environ, **env}, capture_output=True, text=True, timeout=900, check=False,
    )
    if run.returncode:
        raise AssertionError(run.stderr[-4000:])
    return json.loads(run.stdout.strip().splitlines()[-1])


class MirrorNamespace(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from openbb_core.api.rest_api import app
        from openbb_core.app.router import CommandMap

        cls.paths = app.openapi()["paths"]
        cls.models = CommandMap().commands_model

    def test_every_mirror_is_mounted_with_its_own_model(self):
        mirrors = {p: m for p, m in self.models.items() if p.startswith("/massive/")}
        self.assertEqual(len(mirrors), MIRRORS)
        for path, model in mirrors.items():
            self.assertTrue(model.startswith("Massive"), path)
            self.assertIn("/api/v1" + path, self.paths)

    def test_every_mirror_offers_only_massive(self):
        for path in self.models:
            if not path.startswith("/massive/"):
                continue
            op = self.paths["/api/v1" + path]["get"]
            schema = next(p for p in op["parameters"] if p["name"] == "provider")["schema"]
            self.assertEqual(schema.get("enum") or [schema.get("const")], ["massive"], path)


class Credential(unittest.TestCase):
    def test_env_key_reaches_the_provider_credentials(self):
        out = _run(
            """
            import json
            from openbb_core.app.model.credentials import Credentials
            print(json.dumps({"key": Credentials().massive_api_key.get_secret_value()}))
            """,
            **{"MASSIVE_API_KEY": "PLACEHOLDER"},
        )
        self.assertEqual(out["key"], "PLACEHOLDER")

    def test_missing_key_is_not_a_server_error(self):
        out = _run(
            """
            import json
            from fastapi.testclient import TestClient
            from openbb_core.api.rest_api import app

            r = TestClient(app).get("/api/v1/massive/equity/price/historical", params={"symbol": "AAPL"})
            print(json.dumps({"status": r.status_code}))
            """,
            **{"MASSIVE_API_KEY": ""},
        )
        self.assertNotEqual(out["status"], 200)
        self.assertLess(out["status"], 500)
