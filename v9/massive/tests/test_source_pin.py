# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Compare the vendored files to the SHA-256 inventory of the pinned Git tree."""
import hashlib
import json
from pathlib import Path


def test_vendored_source_matches_pinned_manifest():
    package = Path(__file__).resolve().parents[1]
    pin = json.loads((package / "source.json").read_text())
    assert pin["commit"] == "bf83ae18cb68a9e10b4d9192658847dbdaac7a8a"
    assert pin["version"] == "0.1.0"
    assert "tag" not in pin
    source = package / "source"
    vendored_manifest = {
        path.relative_to(source).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in source.rglob("*")
        if path.is_file() and not {"__pycache__", ".pytest_cache", ".ruff_cache"}.intersection(path.parts)
    }
    assert vendored_manifest == pin["files_sha256"]
