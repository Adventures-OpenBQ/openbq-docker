#!/usr/bin/env python3
# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0

"""Offline smoke check: the provider and mirror router import and are consistent. No network, no key."""
import sys

EXPECTED_FETCHERS = 126  # 84 own keys + 42 massive-only aliases of the standard ones


def main() -> int:
    from openbq_massive import massive_provider
    from openbq_massive.massive_router import MIRRORS, router

    n = len(massive_provider.fetcher_dict)
    mirrors = sum(k in massive_provider.fetcher_dict for k in MIRRORS)
    routes = len(router.api_router.routes)
    print(f"provider={massive_provider.name} credentials={massive_provider.credentials} "
          f"fetchers={n} mirror_routes={routes}")
    assert massive_provider.name == "massive"
    assert massive_provider.credentials == ["massive_api_key"], massive_provider.credentials
    assert n == EXPECTED_FETCHERS, f"expected {EXPECTED_FETCHERS} fetchers, found {n}"
    assert routes == mirrors, f"{routes} mirror routes != {mirrors} MIRRORS keys in fetcher_dict"
    print("OK")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"FAIL: {e}")
        sys.exit(1)
