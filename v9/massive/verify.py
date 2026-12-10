# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Build gate: openbq-massive on the locked ODP.

The Dockerfile's api stage copies this file next to v9/massive/tests and runs it after
openbb-build. No Massive key and no network are used.
"""
import importlib.metadata as metadata
import unittest
from pathlib import Path

assert metadata.version('openbb-core') == '2.0.1'
assert metadata.version('openbb-platform-api') == '2.0.1'
assert metadata.version('openbq-massive') == '0.1.0'
from openbq_massive import massive_provider  # noqa: E402

assert massive_provider.name == 'massive'

suite = unittest.defaultTestLoader.discover(str(Path(__file__).with_name('tests')))
assert unittest.TextTestRunner(verbosity=1).run(suite).wasSuccessful()
print('PASS: openbq-massive 0.1.0, 41 obb.massive.* mirrors, each offering only massive, and a missing key answering below 500')
