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

    def test_fresh_assembly_updates_retired_video_without_dropping_newer_tabs(self):
        root = Path(__file__).resolve().parent
        pin = json.loads((root / 'source.json').read_text())
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source'
            recipe = source / pin['directory']
            recipe.mkdir(parents=True)
            (source / 'LICENSE').write_text('MIT fixture')
            reference = {'name': 'Onboarding App for Devs', 'tabs': {
                'newer-tab': {'layout': [{'state': {'params': {'video_name': 'Open Data Platform Demo'}}}], 'keep': 'newer widgets'},
                'preserved-tab': {'layout': [], 'keep': [1, 2, 3]},
            }}
            (recipe / 'apps.json').write_text(json.dumps([reference]))
            (recipe / 'widgets_youtube.py').write_text('# retired video module')
            output = Path(tmp) / 'out'
            with patch('assemble.subprocess.check_output', side_effect=[pin['commit'], '']), patch('assemble.subprocess.run'):
                assemble(source, output)
            apps = json.loads((output / 'apps.json').read_text())
            self.assertEqual(apps[0]['tabs']['newer-tab']['layout'][0]['state']['params']['video_name'], 'OpenBB - Full Demo')
            self.assertEqual(apps[0]['tabs']['newer-tab']['keep'], 'newer widgets')
            self.assertEqual(apps[0]['tabs']['preserved-tab'], reference['tabs']['preserved-tab'])
            self.assertIn('reference-coverage', apps[0]['tabs'])
            video = (output / 'widgets_youtube.py').read_text()
            self.assertIn('Gll8bRSoyGM', video)
            self.assertIn('def _find_video(', video)
            self.assertIn('if video_name == "Open Data Platform Demo"', video)
            bundled = json.loads((output / 'bundle.apps.json').read_text())
            self.assertEqual(bundled[0], apps[0])

    def test_selected_reference_manifest_controls_revision_and_shipped_provenance(self):
        root = Path(__file__).resolve().parent
        selected = root / 'source.updated.json'
        pin = {'repository': 'https://github.com/openbq-org/backends-for-openbb.git',
               'commit': 'f4feda902a60df9ef8b89ba8304d9bedcdbcb713',
               'directory': 'getting-started/reference-backend', 'license': 'MIT'}
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'source'
            recipe = source / pin['directory']
            recipe.mkdir(parents=True)
            (source / 'LICENSE').write_text('MIT fixture')
            (recipe / 'apps.json').write_text(json.dumps([{'name': 'Onboarding App for Devs', 'tabs': {
                'updated-only': {'layout': [], 'keep': 'updated widgets'}}}]))
            output = Path(tmp) / 'out'
            with patch('assemble.subprocess.check_output', side_effect=[pin['commit'], '']), patch('assemble.subprocess.run'):
                assemble(source, output, source_manifest=selected)
            self.assertEqual(json.loads((output / 'source.json').read_text()), pin)
            self.assertIn('updated-only', json.loads((output / 'apps.json').read_text())[0]['tabs'])
            self.assertEqual(json.loads((root / 'source.json').read_text())['commit'], 'a6293707576e16edda8305adda95b07b6a4b968b')

    def test_updated_reference_selection_rejects_published_checkout(self):
        with tempfile.TemporaryDirectory() as tmp, patch('assemble.subprocess.check_output', return_value='a6293707576e16edda8305adda95b07b6a4b968b'):
            output = Path(tmp) / 'out'
            with self.assertRaisesRegex(ValueError, 'revision'):
                assemble(Path(tmp), output, source_manifest=Path(__file__).resolve().parent / 'source.updated.json')
            self.assertFalse(output.exists())
