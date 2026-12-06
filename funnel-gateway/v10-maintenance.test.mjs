// Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
import test from 'node:test';
import assert from 'node:assert/strict';
import { once } from 'node:events';
import { request } from 'node:http';
import { mkdtemp, mkdir, writeFile, utimes, access, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { validateConfig } from './config.mjs';
import { createGateway } from './server.mjs';
import { readState } from './state-store.mjs';

const tailnet = ['example-tailnet', 'ts', 'net'].join('.');
const settings = { origin: `https://openbq.${tailnet}:10000` };
const secrets = { token: 'synthetic_test_credential_not_for_deployment', apiUsername: 'testuser', apiPassword: 'synthetic-password' };

test('V10 explicitly enables Rita only at the fixed private service with a forced model', () => {
  const config = validateConfig({ ...settings, rita: true, ritaModel: 'openai:test-fixture' }, secrets);
  assert.equal(config.ritaUpstream, 'http://openbq-rita-door:7778');
  assert.equal(config.ritaModel, 'openai:test-fixture');
  assert.equal(validateConfig(settings, secrets).ritaUpstream, null);
  assert.throws(() => validateConfig({ ...settings, rita: true }, secrets));
  assert.throws(() => validateConfig({ ...settings, ritaOrigin: 'https://provider.example.com' }, secrets));
});

test('V10 explicitly enables MCP only at the fixed private service', () => {
  assert.equal(validateConfig({ ...settings, mcp: true }, secrets).mcpUpstream, 'http://openbq-mcp:6901');
  assert.equal(validateConfig(settings, secrets).mcpUpstream, null);
  assert.throws(() => validateConfig({ ...settings, mcpUpstream: 'http://other.example.com' }, secrets));
});

test('V10 refuses Temporal and V11 PostgreSQL deployment selectors rather than silently ignoring them', () => {
  for (const extra of [{ temporalDB: false }, { temporalDB: true }, { apiUpstream: 'v11' }, { stateStorage: 'postgresql' }]) {
    assert.throws(() => validateConfig({ ...settings, ...extra }, secrets));
  }
});

test('V10 local state sweeps only stale legacy temporaries while preserving valid data and fresh writes', async t => {
  const root = await mkdtemp(join(tmpdir(), 'v10-state-cleanup-'));
  t.after(() => rm(root, { recursive: true, force: true }));
  const dir = join(root, '42'); await mkdir(dir);
  await writeFile(join(dir, 'settings.json'), '{"theme":"dark"}');
  const stale = join(dir, '.tmp-stale'), fresh = join(dir, '.tmp-active');
  await writeFile(stale, 'old temporary'); await writeFile(fresh, 'active temporary');
  const before = new Date(Date.now() - 120000); await utimes(stale, before, before);
  assert.deepEqual(readState(dir), { 'settings.json': '{"theme":"dark"}' });
  await assert.rejects(access(stale), { code: 'ENOENT' });
  await access(fresh); await access(join(dir, 'settings.json'));
});

test('V10 never forwards an authenticated Temporal route to an upstream', async t => {
  const calls = [];
  const server = createGateway(validateConfig(settings, secrets), {
    requestJson: async (...args) => { calls.push(args); return { results: [] }; },
  });
  t.after(() => server.closeGateway());
  server.listen(0, '127.0.0.1'); await once(server, 'listening');
  for (const path of ['/temporal/schema', '/temporal/query']) {
    const status = await new Promise((resolve, reject) => {
      const req = request({ hostname: '127.0.0.1', port: server.address().port, path,
        headers: { Host: new URL(settings.origin).host, Authorization: `Bearer ${secrets.token}` } }, res => {
        res.resume(); res.on('end', () => resolve(res.statusCode));
      });
      req.on('error', reject); req.end();
    });
    assert.equal(status, 404);
  }
  assert.equal(calls.length, 0);
});
