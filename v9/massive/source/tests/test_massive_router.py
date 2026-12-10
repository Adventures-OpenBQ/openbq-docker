# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""obb.massive.* mirror parity: every standard-routable massive fetcher has a
mirror model mapped to the very same fetcher, and a mirror route at the
standard path under the massive prefix, offering only massive. Data-driven from
fetcher_dict and the loaded CommandMap -- NOT from massive_router.MIRRORS -- so
a missing or mistyped MIRRORS row fails here."""

import pytest
from openbb_core.app.router import CommandMap

from openbq_massive import massive_provider
from openbq_massive.massive_router import router


def _standard_paths() -> dict[str, str]:
    """Standard model -> path, from the loaded app (the mirrors' own /massive/ paths excluded)."""
    inv: dict[str, str] = {}
    for path, model in CommandMap().commands_model.items():
        if not path.startswith("/massive/"):
            inv.setdefault(model, path)
    return inv


def _mirror_routes() -> dict[str, object]:
    return {r.path: r for r in router.api_router.routes if getattr(r, "path", "")}


# Massive-specific keys and the Massive<Std> aliases both start with "Massive";
# a standard key is any other key.
STANDARD_KEYS = [k for k in massive_provider.fetcher_dict if not k.startswith("Massive")]
PATHS = _standard_paths()
ROUTABLE = [k for k in STANDARD_KEYS if k in PATHS]  # e.g. MarketMovers has no loaded path


@pytest.mark.parametrize("std_key", ROUTABLE)
def test_mirror_is_same_fetcher(std_key):
    assert massive_provider.fetcher_dict[f"Massive{std_key}"] is massive_provider.fetcher_dict[std_key]


@pytest.mark.parametrize("std_key", ROUTABLE)
def test_mirror_route_present(std_key):
    assert PATHS[std_key] in _mirror_routes(), f"missing mirror for {std_key} at {PATHS[std_key]}"


@pytest.mark.parametrize("std_key", ROUTABLE)
def test_mirror_path_binds_its_own_model(std_key):
    # Guards a swapped MIRRORS row: exchanged paths would still exist, offer only
    # massive and have unique ids, yet serve the wrong model.
    assert CommandMap().commands_model["/massive" + PATHS[std_key]] == f"Massive{std_key}"


def test_no_extra_mirror_routes():
    assert set(_mirror_routes()) == {PATHS[k] for k in ROUTABLE}


def test_mirror_schema_offers_only_massive_with_unique_operation_ids():
    from openbb_core.api.rest_api import app as rest_app

    paths = rest_app.openapi()["paths"]
    op_ids = []
    for std_key in ROUTABLE:
        full = "/api/v1/massive" + PATHS[std_key]
        assert full in paths, f"{full} not in schema"
        op = paths[full]["get"]
        op_ids.append(op["operationId"])
        prov = next((p for p in op.get("parameters", []) if p["name"] == "provider"), None)
        assert prov is not None, f"{full} has no provider param"
        # A single-provider param is emitted as {"const": ...} or {"enum": [...]}.
        schema = prov["schema"]
        assert (schema.get("enum") or [schema.get("const")]) == ["massive"], f"{full}: {schema}"
        assert op.get("widget_config", {}).get("category") == "Massive", f"{full} widget_config"
    assert len(set(op_ids)) == len(ROUTABLE), "generated mirrors share an operationId"


def test_standard_routes_are_loaded():
    # Without the standard routers installed ROUTABLE is empty and every parity
    # test above passes by collecting nothing.
    assert ROUTABLE, "no standard routes loaded: install the openbb standard routers"
