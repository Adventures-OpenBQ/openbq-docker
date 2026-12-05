# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""`GET /plugin/arts-charts.zip`: the plugin package this server ships, from the file named by
ARTS_CHARTS_PLUGIN_ZIP. A fixed path: the manifest inside the ZIP names the version."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse


def plugin_zip_router() -> APIRouter:
    r = APIRouter()

    @r.get("/plugin/arts-charts.zip")
    def plugin_zip() -> FileResponse:
        p = os.environ.get("ARTS_CHARTS_PLUGIN_ZIP")
        if not p or not Path(p).is_file():
            raise HTTPException(404, "no plugin package: set ARTS_CHARTS_PLUGIN_ZIP to the ZIP")
        return FileResponse(p, media_type="application/zip")

    return r
