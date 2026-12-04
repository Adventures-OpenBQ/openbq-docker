# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from assemble import assemble

class AssemblyTests(unittest.TestCase):
    def test_cumulative_reference_profiles_preserve_v4_apps(self):
        root = Path(__file__).resolve().parent
        local = json.loads((root / 'apps.json').read_text())
        pivot = next(a for a in local if a['name'] == 'Episode 3 — Pivot examples')
        market = next(a for a in local if a['name'] == 'Episode 3 — Keyless market examples')
        for updated in [False, True]:
            with self.subTest(updated=updated), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / 'source'
                recipe = source / 'getting-started/reference-backend'
                recipe.mkdir(parents=True)
                (source / 'LICENSE').write_text('MIT fixture')
                reference = {'name': 'Onboarding App for Devs', 'tabs': {'keep-newer-tab': {'layout': [], 'keep': 'v4 existing content'}}}
                (recipe / 'apps.json').write_text(json.dumps([reference]))
                pin = 'f4feda902a60df9ef8b89ba8304d9bedcdbcb713' if updated else 'a6293707576e16edda8305adda95b07b6a4b968b'
                output = Path(tmp) / 'out'
                kwargs = {'source_manifest': root / 'source.updated.json'} if updated else {}
                with patch('assemble.subprocess.check_output', side_effect=[pin, '']), patch('assemble.subprocess.run'):
                    assemble(source, output, **kwargs)
                apps = json.loads((output / 'apps.json').read_text())
                self.assertEqual(apps[1], pivot, 'Preserve the V4 catalog rather than replacing it with the V3-only catalog')
                self.assertEqual(apps[0]['tabs']['keep-newer-tab'], reference['tabs']['keep-newer-tab'])
                coverage = apps[0]['tabs']['reference-coverage']['layout']
                self.assertEqual({c['i'] for c in coverage}, {'company_list', 'openbq_demo_nulls', 'openbq_demo_prices', 'plotly_chart_with_raw_data'})
                self.assertEqual(json.loads((output / 'bundle.apps.json').read_text())[1:], [pivot, market])
                self.assertEqual(json.loads((output / 'market-examples.apps.json').read_text()), [market])
    def test_wrong_revision_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch('assemble.subprocess.check_output', return_value='0' * 40):
            output = Path(tmp) / 'out'
            with self.assertRaisesRegex(ValueError, 'revision'):
                assemble(Path(tmp), output)
            self.assertFalse(output.exists())
    def test_dirty_checkout_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch('assemble.subprocess.check_output', side_effect=['a6293707576e16edda8305adda95b07b6a4b968b', ' M core.py']):
            output = Path(tmp) / 'out'
            with self.assertRaisesRegex(ValueError, 'clean'):
                assemble(Path(tmp), output)
            self.assertFalse(output.exists())
    def test_existing_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp, patch('assemble.subprocess.check_output', side_effect=['a6293707576e16edda8305adda95b07b6a4b968b', '']):
            output = Path(tmp) / 'out'
            output.mkdir()
            marker = output / 'marker'
            marker.write_text('keep')
            with self.assertRaisesRegex(ValueError, 'already exists'):
                assemble(Path(tmp), output)
            self.assertEqual(marker.read_text(), 'keep')
