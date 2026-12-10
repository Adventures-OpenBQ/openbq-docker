# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

def test_provider_identity():
    from openbq_massive import massive_provider

    assert massive_provider.name == "massive"
    # credentials=["api_key"] becomes the field massive_api_key
    assert massive_provider.credentials == ["massive_api_key"]


def test_entry_points_declared():
    import pathlib
    import pytest

    tomllib = pytest.importorskip("tomllib")  # stdlib from 3.11

    cfg = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
    eps = cfg["project"]["entry-points"]
    assert eps["openbb_provider_extension"]["massive"] == "openbq_massive:massive_provider"
    assert eps["openbb_core_extension"]["massive"] == "openbq_massive.massive_router:router"


def test_package_has_no_python_311_only_imports():
    import pathlib
    import re

    for p in pathlib.Path("openbq_massive").rglob("*.py"):
        assert not re.search(r"datetime import[^\n]*\bUTC\b|\btomllib\b", p.read_text()), p
