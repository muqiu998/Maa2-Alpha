import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

import {
  attachFrostlineChat,
  buildBootstrapHeader,
  isLoopback,
  isStopRequest,
  resolveSessionCwd,
  sessionCostFromLedger,
  writePrivateFileAtomic,
} from '../chat.js';

function temporaryDirectory(t) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'maa2-chat-bridge-test-'));
  t.after(() => fs.rmSync(directory, { recursive: true, force: true }));
  return directory;
}

function fakeScoped(origin = 'http://127.0.0.1:50573/') {
  const warnings = [];
  const disposers = [];
  return {
    warnings,
    disposers,
    webServer: {
      routes: [],
      getOrigin() { return origin; },
      register(route) { this.routes.push(route); return () => {}; },
    },
    sessionController: {
      async create() { throw new Error('unexpected session create in offline test'); },
      async rename() {},
      async list() { return []; },
      async projections() { return {}; },
    },
    sessions: {},
    permissionPresets: new Map(),
    logger: { warn(...args) { warnings.push(args.join(' ')); } },
    effect(factory) {
      const dispose = factory();
      if (typeof dispose === 'function') disposers.push(dispose);
      return dispose;
    },
  };
}

function fakeResponse() {
  return {
    status: null,
    headers: {},
    body: '',
    writeHead(status, headers) { this.status = status; this.headers = headers; },
    end(body = '') { this.body = String(body); },
  };
}

test('private atomic write replaces content without leaving temporary files', (t) => {
  const directory = temporaryDirectory(t);
  const target = path.join(directory, 'ds-chat-bridge.json');
  writePrivateFileAtomic(target, JSON.stringify({ revision: 1 }));
  writePrivateFileAtomic(target, JSON.stringify({ revision: 2 }));
  assert.deepEqual(JSON.parse(fs.readFileSync(target, 'utf8')), { revision: 2 });
  assert.deepEqual(fs.readdirSync(directory), ['ds-chat-bridge.json']);
  if (process.platform !== 'win32') {
    assert.equal(fs.statSync(target).mode & 0o777, 0o600);
  }
});

test('chat bridge persists a random token privately and reuses it across a restart', (t) => {
  const directory = temporaryDirectory(t);
  const first = attachFrostlineChat(fakeScoped(), {}, directory);
  assert.match(first.token, /^[0-9a-f]{64}$/);
  const descriptorPath = path.join(directory, 'ds-chat-bridge.json');
  const stored = JSON.parse(fs.readFileSync(descriptorPath, 'utf8'));
  assert.equal(stored.token, first.token);
  assert.equal(stored.baseUrl, 'http://127.0.0.1:50573');
  assert.equal(stored.version, 1);
  assert.deepEqual(fs.readdirSync(directory), ['ds-chat-bridge.json']);
  if (process.platform !== 'win32') {
    assert.equal(fs.statSync(descriptorPath).mode & 0o777, 0o600);
  } else {
    // writePrivateFileAtomic only succeeds on Windows after the current-user
    // ACL restriction command succeeds. Do not print the token in failure text.
    assert.equal(fs.statSync(descriptorPath).isFile(), true);
  }

  const second = attachFrostlineChat(fakeScoped('http://127.0.0.1:51234/'), {}, directory);
  assert.equal(second.token, first.token);
  const reloaded = JSON.parse(fs.readFileSync(descriptorPath, 'utf8'));
  assert.equal(reloaded.token, first.token);
  assert.equal(reloaded.baseUrl, 'http://127.0.0.1:51234');
  assert.equal(fs.readdirSync(directory).length, 1);
  for (const dispose of first.scoped.disposers) dispose();
  for (const dispose of second.scoped.disposers) dispose();
});

test('loopback and token authorization reject non-local or mismatched requests', (t) => {
  const directory = temporaryDirectory(t);
  const bridge = attachFrostlineChat(fakeScoped(), {}, directory);
  const wrong = (bridge.token[0] === '0' ? '1' : '0') + bridge.token.slice(1);
  const request = (remoteAddress, token) => ({
    socket: { remoteAddress },
    headers: token === undefined ? {} : { 'x-frostline-token': token },
  });
  for (const address of ['127.0.0.1', '::1', '::ffff:127.0.0.1']) {
    assert.equal(isLoopback(address), true, address);
    assert.equal(bridge.authorized(request(address, bridge.token)), true, address);
  }
  for (const address of [undefined, '', '192.168.1.2', '10.0.0.1', '127.0.0.2', '::2', '127.0.0.1 ']) {
    assert.equal(isLoopback(address), false, String(address));
    assert.equal(bridge.authorized(request(address, bridge.token)), false, String(address));
  }
  assert.equal(bridge.authorized(request('127.0.0.1')), false);
  assert.equal(bridge.authorized(request('127.0.0.1', wrong)), false);
  assert.equal(bridge.authorized(request('127.0.0.1', bridge.token.slice(1))), false);
  assert.equal(bridge.authorized(request('127.0.0.1', `${bridge.token}0`)), false);
  assert.equal(bridge.authorized({ headers: { 'x-frostline-token': bridge.token } }), false);
});

test('every chat bridge route is loopback/token protected and failure bodies never reveal secrets', async (t) => {
  const directory = temporaryDirectory(t);
  const scoped = fakeScoped();
  const bridge = attachFrostlineChat(scoped, {}, directory);
  const routes = scoped.webServer.routes;
  assert.deepEqual(routes.map((route) => route.path).sort(), [
    '/api/arknights-progress/chat/new-session',
    '/api/arknights-progress/chat/permission',
    '/api/arknights-progress/chat/send',
    '/api/arknights-progress/chat/state',
    '/api/arknights-progress/chat/stop',
  ]);
  assert.ok(routes.every((route) => route.kind === 'exact' && route.auth === 'anonymous'));
  const wrong = (bridge.token[0] === '0' ? '1' : '0') + bridge.token.slice(1);
  for (const route of routes) {
    for (const request of [
      { method: 'POST', socket: { remoteAddress: '127.0.0.1' }, headers: {} },
      { method: 'POST', socket: { remoteAddress: '127.0.0.1' }, headers: { 'x-frostline-token': wrong } },
      { method: 'GET', socket: { remoteAddress: '192.168.1.5' }, headers: { 'x-frostline-token': bridge.token } },
    ]) {
      const response = fakeResponse();
      await route.handler(request, response);
      assert.equal(response.status, 401, route.path);
      assert.equal(response.headers['cache-control'], 'no-store');
      assert.ok(!response.body.includes(bridge.token), '401 response must never reflect the token');
      assert.equal(JSON.parse(response.body).error, '未授权的聊天桥请求');
    }
  }
  for (const dispose of scoped.disposers) dispose();
});

test('bootstrap guidance uses configured paths, declares modes and never permits automatic hard retries', () => {
  const workdir = 'X:\\Configured Workspace\\maa-agent';
  const manual = 'X:\\Configured Workspace\\progress-state.json';
  const header = buildBootstrapHeader(workdir, manual);
  assert.ok(header.includes(`工作目录是 ${workdir}；`));
  assert.ok(header.includes(`补录到「${manual}」`));
  assert.ok(!/D:[\\/]+ddd/i.test(header), 'source default must not contain a workstation path');
  assert.match(header, /--expected-stage <关卡代码> --mode <normal\|raid\|hard> --current-formation/);
  assert.match(header, /省略 --mode 等于 normal/);
  assert.match(header, /磨难\/险地只能「--abort-on-leak --max-attempts 1」/);
  assert.match(header, /漏怪退出后不会自动重开/);
  assert.match(header, /retry_navigation_failed、exit_not_verified 或 leak_retry_exhausted/);
  assert.match(header, /guard_warning 或 next=review_result_with_guard_warning/);
  assert.ok(!header.includes('再加「--abort-on-leak --max-attempts 3」；守护由'));
  const unconfigured = buildBootstrapHeader(null, '');
  assert.match(unconfigured, /尚未配置的 Maa-Agent 工作目录/);
  assert.match(unconfigured, /插件配置 manualStatePath 指定/);
});

test('session cwd comes from explicit configuration or the configured Maa-Agent runtime parent', (t) => {
  const directory = temporaryDirectory(t);
  assert.equal(resolveSessionCwd({ gameControlCwd: directory }), path.resolve(directory));
  const workspace = path.join(directory, 'custom-agent-workspace');
  fs.mkdirSync(path.join(workspace, '.runtime'), { recursive: true });
  fs.writeFileSync(path.join(workspace, 'AGENTS.md'), '# test rules\n', 'utf8');
  assert.equal(resolveSessionCwd({ runtimeDir: path.join(workspace, '.runtime') }), workspace);
  assert.equal(resolveSessionCwd({
    gameControlCwd: directory,
    runtimeDir: path.join(workspace, '.runtime'),
  }), path.resolve(directory), 'explicit gameControlCwd takes precedence');
});

test('stop intent recognizes commands but not explicit negation', () => {
  for (const text of ['停', '停一下', '停止！', '别打了', '不要玩了', 'stop', 'cancel']) {
    assert.equal(isStopRequest(text), true, text);
  }
  for (const text of ['不要停', '别停', '不要取消', '继续打', '现在在干嘛', '']) {
    assert.equal(isStopRequest(text), false, text);
  }
});

test('session cost stays scoped to the selected session and configured currency', () => {
  const ledger = {
    config: { currency: 'CNY', symbol: '¥', decimals: 4, fxRates: { CNY: 7 } },
    days: {
      '2026-12-22': { sessions: [
        { id: 'current-session', calls: 3, cost: 2, costCny: 14.12345 },
        { id: 'another-session', calls: 900, cost: 100, costCny: 700 },
      ] },
      '2026-12-23': { sessions: [{ id: 'current-session', calls: 2, cost: 1 }] },
    },
  };
  const result = sessionCostFromLedger(ledger, 'current-session');
  assert.equal(result.amount, 21.12345);
  assert.equal(result.calls, 5);
  assert.equal(result.currency, 'CNY');
  assert.equal(result.symbol, '¥');
  assert.equal(result.decimals, 4);
  assert.equal(sessionCostFromLedger(ledger, 'missing-session'), null);
  assert.equal(sessionCostFromLedger(null, 'current-session'), null);
});
