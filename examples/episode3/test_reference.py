# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Integration checks against the assembled, pinned OpenBQ app (no fake registry)."""
import base64
import json
import unittest
from pathlib import Path
import reference_app
from fastapi.testclient import TestClient
from reference_app import app

class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pin = json.loads(Path(reference_app.__file__).with_name('source.json').read_text())['commit']
        cls.expected = {
            'a6293707576e16edda8305adda95b07b6a4b968b': (72, 78, 84),
            'f4feda902a60df9ef8b89ba8304d9bedcdbcb713': (84, 90, 96),
        }[pin]
        cls.client = TestClient(app)
    def test_reference_form_add_and_update(self):
        key = {'client_first_name': 'Reference', 'client_last_name': 'Test'}
        for action, values, expected, risk in [
            ('add_record', ['ETF'], 'ETF', 'Moderate'),
            ('update_record', ['ETF'], 'ETF', 'High'),
            ('update_record', ['ETF', 'Stocks'], 'ETF,Stocks', 'Low'),
        ]:
            response = self.client.post('/form_submit', json={
                **key, action: True, 'investment_types': values, 'risk_profile': risk,
            })
            self.assertEqual(response.status_code, 200)
            rows = [r for r in self.client.get('/all_forms').json()
                    if all(r[k] == v for k, v in key.items())]
            self.assertEqual(rows, [{**key, 'investment_types': expected, 'risk_profile': risk}])

    def test_catalog_resolution(self):
        widgets = self.client.get('/widgets.json').json()
        apps = self.client.get('/apps.json').json()
        self.assertEqual(len(apps), 2)
        self.assertEqual(len(widgets), self.expected[0])
        self.assertEqual(sum(len(t['layout']) for a in apps for t in a['tabs'].values()), self.expected[1])
        self.assertIn('omni-python-widget', widgets)
        for a in apps:
            for tab in a['tabs'].values():
                for card in tab['layout']:
                    self.assertIn(card['i'], widgets)
        represented = {card['i'] for a in apps for tab in a['tabs'].values() for card in tab['layout']}
        self.assertEqual(represented, set(widgets), 'Every reference widget needs a shipped example')
        bundle = self.client.get('/bundle.apps.json').json()
        self.assertEqual(len(bundle), 3)
        self.assertEqual(sum(len(t['layout']) for a in bundle for t in a['tabs'].values()), self.expected[2])
        self.assertEqual(apps[1]['name'], 'Episode 3 — Pivot examples')
        self.assertEqual(len(apps[1]['tabs']), 4)
        optional = self.client.get('/market-examples.apps.json').json()
        self.assertEqual(len(optional), 1)
        market = {card['i'] for a in optional for t in a['tabs'].values() for card in t['layout']}
        missing = market - widgets.keys() - {'note'}
        self.assertEqual(len(missing), 5)  # SEC + four yfinance routes.
    def test_reference_routes_and_pdf(self):
        self.assertEqual(self.client.get('/metric_widget').json()[0]['value'], '1,234,567')
        self.assertEqual(len(self.client.get('/table_widget').json()), 3)
        pdf = self.client.get('/pdf_widget_base64').json()
        self.assertTrue(base64.b64decode(pdf['content']).startswith(b'%PDF'))
        self.assertEqual(self.client.post('/form_submit', json={}).status_code, 400)
        self.assertEqual(self.client.post('/omni-python-widget', json={}).status_code, 403)
    def test_pivot_and_logo(self):
        self.assertEqual(len(self.client.get('/data/prices').json()), 5)
        self.assertEqual(len(self.client.get('/data/nulls').json()), 5)
        r = self.client.get('/assets/bdobb-logo.svg')
        self.assertEqual(r.status_code, 200)
        self.assertIn('image/svg+xml', r.headers['content-type'])
        self.assertEqual(self.client.get('/assets/../core.py').status_code, 404)
        self.assertEqual(self.client.get('/health').json()['status'], 'ok')
    def test_duplicate_demo_registration_refuses_without_mutation(self):
        from reference_app import install_demo
        from core import WIDGETS
        before = dict(WIDGETS)
        with self.assertRaisesRegex(ValueError, 'collide'):
            install_demo(app, WIDGETS)
        self.assertEqual(WIDGETS, before)

    def test_cors(self):
        r = self.client.options('/widgets.json', headers={'Origin':'https://demo.example.org','Access-Control-Request-Method':'GET'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['access-control-allow-origin'], 'https://demo.example.org')
    def test_omni_code_execution_is_gated(self):
        import os
        from unittest import mock
        sql = {'prompt': 'SELECT symbol FROM DATA LIMIT 1'}
        python = {'prompt': 'fig = go.Figure()'}
        origin = {'Origin': 'https://demo.example.org'}
        def post(path, body):
            return self.client.post(path, json=body, headers=origin)
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('OPENBQ_OMNI_EXEC_ALLOWED', None)
            r = post('/omni-sql-widget', sql)
            self.assertEqual(r.status_code, 403)
            self.assertIn("'sql'", r.json()['detail'])
            self.assertEqual(r.headers['access-control-allow-origin'], 'https://demo.example.org')
            self.assertEqual(post('/omni-python-widget', python).status_code, 403)
            self.assertEqual(post('/omni-widget', {'prompt': 'hi'}).status_code, 200)
        with mock.patch.dict(os.environ, {'OPENBQ_OMNI_EXEC_ALLOWED': 'sql'}):
            self.assertEqual(post('/omni-sql-widget', sql).status_code, 200)
            r = post('/omni-python-widget', python)
            self.assertEqual(r.status_code, 403)
            self.assertIn("'python'", r.json()['detail'])
        with mock.patch.dict(os.environ, {'OPENBQ_OMNI_EXEC_ALLOWED': 'sql, Python'}):
            self.assertEqual(post('/omni-python-widget', python).status_code, 200)
    def test_live_grid_websocket(self):
        with self.client.websocket_connect('/live_grid_ws') as ws:
            ws.send_json({'params': {'symbol': 'AAPL'}})
            message = ws.receive_json()
            self.assertTrue(message)

    def test_replacement_video_and_saved_legacy_selection(self):
        expected = 'https://www.youtube.com/watch?v=Gll8bRSoyGM'
        for selection in ['OpenBB - Full Demo', 'Open Data Platform Demo']:
            for endpoint in ['/get_video', '/get_video_with_transcript']:
                response = self.client.get(endpoint, params={'video_name': selection})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.text, expected)
        workspace = self.client.get('/get_video', params={'video_name': 'OpenBB Workspace Demo'})
        self.assertEqual(workspace.text, 'https://www.youtube.com/watch?v=uYyhswnZkSw')
        options = self.client.get('/get_video_options').json()
        self.assertIn('OpenBB - Full Demo', {option['value'] for option in options})
        raw = self.client.get('/get_video_with_transcript', params={'video_name': 'Open Data Platform Demo', 'raw': 'true'})
        self.assertIn('OpenBB - Full Demo', raw.text)
        self.assertIn('Transcript handled by the backend', raw.text)

    def test_vega_date_only_observations_keep_their_calendar_day(self):
        response = self.client.get('/vega_line')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual(data.get('format', {}).get('parse', {}).get('date'), "date:'%Y-%m-%d'")
        self.assertEqual(data['values'][0]['date'], '2024-01-01')
        self.assertEqual(data['values'][0]['price'], 100.88)
