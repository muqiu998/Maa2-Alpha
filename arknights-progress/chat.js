/**
 * Local bridge between the Frostline desktop window and a dedicated DSH
 * "game control" session.
 *
 * The Python window is outside the browser session, so its HTTP requests use a
 * random local token instead of the browser's connection credentials. The
 * bridge owns one dedicated Session, sends prompts to it, normalizes its
 * message events, and exposes the result on exact localhost-only routes.
 */
import { spawnSync } from 'node:child_process';
import { randomBytes, randomUUID, timingSafeEqual } from 'node:crypto';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const BRIDGE_FILENAME = 'ds-chat-bridge.json';
const ROUTE_PREFIX = '/api/arknights-progress/chat';
const TOKEN_HEADER = 'x-frostline-token';
const FULL_ACCESS_PRESET = 'danger-full-access';
const DEFAULT_SESSION_TITLE = '明日方舟 · 游戏控制';
const SESSION_SNAPSHOT_MESSAGES = 160;
const MAX_MESSAGE_LENGTH = 6000;
const MAX_BODY_BYTES = 24 * 1024;
const PENDING_TTL_MS = 5 * 60 * 1000;
const COST_LEDGER_RELATIVE = path.join('storages', 'cost-meter', 'ledger.json');
const DESCRIPTOR_MODE = 0o600;

function restrictPrivateFile(filePath) {
  if (process.platform !== 'win32') {
    fs.chmodSync(filePath, DESCRIPTOR_MODE);
    return;
  }
  const user = process.env.USERNAME
    ? (process.env.USERDOMAIN ? `${process.env.USERDOMAIN}\\${process.env.USERNAME}` : process.env.USERNAME)
    : os.userInfo().username;
  const icacls = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'icacls.exe');
  const result = spawnSync(
    icacls,
    [filePath, '/inheritance:r', '/grant:r', `${user}:(F)`],
    { windowsHide: true, encoding: 'utf8', timeout: 10000 }
  );
  if (result.error) throw result.error;
  if (result.status !== 0) throw new Error(`icacls failed with exit code ${result.status}`);
}

function writePrivateFileAtomic(filePath, content) {
  const directory = path.dirname(filePath);
  fs.mkdirSync(directory, { recursive: true, mode: 0o700 });
  const temporary = path.join(directory, `.${path.basename(filePath)}.${process.pid}.${randomBytes(8).toString('hex')}.tmp`);
  let descriptor = null;
  try {
    descriptor = fs.openSync(temporary, 'wx', DESCRIPTOR_MODE);
    restrictPrivateFile(temporary);
    fs.writeSync(descriptor, Buffer.from(content, 'utf8'));
    fs.fsyncSync(descriptor);
    fs.closeSync(descriptor);
    descriptor = null;
    fs.renameSync(temporary, filePath);
  } catch (error) {
    if (descriptor !== null) {
      try { fs.closeSync(descriptor); } catch { /* best-effort cleanup */ }
    }
    try { fs.unlinkSync(temporary); } catch { /* already renamed or never created */ }
    throw error;
  }
}

const BOOTSTRAP_START = '【FROSTLINE 游戏控制会话】';
const USER_MARKER = '\n\n--- 用户指令 ---\n\n';
const STOP_BUTTON_TEXT = '停止当前游戏操作';
const STOP_GUIDANCE = `\n\n【FROSTLINE 停止请求】立即停止当前游戏操作：取消或终止正在运行的 Maa-Agent 任务与 DSH 后台作业，不要开始新的关卡；如果正在战斗，请安全停止并确认当前状态。不要继续执行原任务，用一句简短的话回复用户。`;
const STOP_COMMANDS = new Set([
  '停',
  '停下',
  '停下来',
  '停一下',
  '停一停',
  '停掉',
  '停止',
  '停止运行',
  '停止操作',
  '停止当前操作',
  '停止当前任务',
  '停止任务',
  '停止游戏',
  '停止游戏操作',
  '停止所有操作',
  '停止一切操作',
  '立即停止',
  '马上停止',
  '暂停',
  '取消',
  '取消操作',
  '取消当前操作',
  '取消任务',
  '别动',
  '别动了',
  '别打了',
  '别玩了',
  '不打了',
  '不要打了',
  '不要玩了',
  'stop',
  'cancel',
]);
function buildBootstrapHeader(sessionCwd, manualStatePath) {
  const workdir = sessionCwd || '（尚未配置的 Maa-Agent 工作目录）';
  const manualRecord = manualStatePath || '（插件配置 manualStatePath 指定的手动补录文件）';
  return `${BOOTSTRAP_START}

你现在是用户通过 Frostline 桌面窗口的「游戏指挥」聊天框连接的专用游戏控制助手。工作目录是 ${workdir}；请先阅读该目录的 README.md 和 AGENTS.md，并严格按它们的规则操作。

交流方式：
- 用简短的中文纯文本直接回复用户，说明你正在做什么、结果如何。不要使用表格、长代码块或冗长总结。
- 每开始一个操作、完成一个阶段或遇到异常，都用一两句话汇报。
- 需要用户确认时，请直接用普通文字提问，不要调用交互式问答或审批组件。
- 你运行时用户仍可能插话。把新消息当作对当前任务的补充：只是提问时，先用一两句话回答再继续当前任务；要求停止时，立即停止游戏操作、取消或终止正在运行的 Maa-Agent 任务和后台作业，不再开始新关卡，然后确认当前状态。
- 执行较长的游戏操作时，优先使用可轮询、可取消的 Maa-Agent 命令，及时查看用户的新消息，不要长时间阻塞。

游戏操作：
- 优先使用该工作目录的 .venv\\Scripts\\python.exe -m maa_agent；若环境不同，以 Maa-Agent README/AGENTS 与 doctor 确认的 CLI 调用方式为准，不要假定固定安装盘符或额外命令行工具已在 PATH。先读规则并检查环境（例如 doctor、observe、home/stage、run-copilot、poll）；具体流程遵循 README.md 和 AGENTS.md。
- 需要打关并把战绩同步到 Frostline 时，用「.venv\\Scripts\\python.exe -m maa_agent run-copilot <作业文件> --expected-stage <关卡代码> --mode <normal|raid|hard> --current-formation」。必须在已核验的准备页上按当前选中的模式显式声明：普通用 normal、突袭用 raid、磨难/险地用 hard；省略 --mode 等于 normal，绝不能拿默认值去打突袭或磨难。如果用户要求“漏一个怪就立刻放弃重开”，普通/突袭再加「--abort-on-leak --max-attempts 3」；守卫会取消、退出并核验模式后重试，不需要你反复观察截图。磨难/险地只能「--abort-on-leak --max-attempts 1」：漏怪退出后不会自动重开，必须停下来请用户确认磨难环境并手动重选，之后才可再执行。若返回 retry_navigation_failed、exit_not_verified 或 leak_retry_exhausted，立即停止并如实汇报；若结果含 guard_warning 或 next=review_result_with_guard_warning，必须说明漏怪守护曾降级或未建立有效基线，不能声称全程受保护。不要为了绕过自动编队而改用不写运行记录的直连「maa.exe copilot」；如果直连是唯一可行路径，确认胜利后必须把对应 stageId 和模式补录到「${manualRecord}」并告知用户。
- 执行前先观察当前画面；如果游戏已经在运行就复用，不要重复启动或盲目点击。
- 未经用户明确同意，不要消耗理智药、源石、招募凭证，不要抽卡，不要开始无关关卡。
- 执行器 completed 不代表战斗三星；按 MAA 的验证步骤确认结果，不要编造结果。

用户会通过同一个聊天框继续给你指令。下面是用户的第一条指令：`;
}

function resolveSessionCwd(config) {
  const configured = config && typeof config.gameControlCwd === 'string' ? config.gameControlCwd.trim() : '';
  if (configured) return path.resolve(configured);
  const runtimeDir = config && typeof config.runtimeDir === 'string' ? config.runtimeDir.trim() : '';
  if (runtimeDir && path.basename(path.resolve(runtimeDir)).toLowerCase() === '.runtime') {
    const candidate = path.dirname(path.resolve(runtimeDir));
    if (fs.existsSync(path.join(candidate, 'AGENTS.md'))) return candidate;
  }
  const workspace = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
  const sourceCheckout = path.join(workspace, 'maa-agent');
  if (fs.existsSync(path.join(sourceCheckout, 'AGENTS.md'))) return sourceCheckout;
  return null;
}

function errorMessage(error) {
  return error && error.message ? error.message : String(error);
}

function sessionCostFromLedger(ledger, sessionId) {
  if (!ledger || !ledger.config || !ledger.days || !sessionId) return null;
  const config = ledger.config;
  const currency = String(config.currency || 'USD').toUpperCase();
  const symbol = typeof config.symbol === 'string' && config.symbol
    ? config.symbol
    : currency === 'CNY' ? '¥' : currency === 'EUR' ? '€' : '$';
  const currencyKey = `cost${currency.charAt(0)}${currency.slice(1).toLowerCase()}`;
  const rate = Number.isFinite(Number(config.fxRates && config.fxRates[currency]))
    ? Number(config.fxRates[currency])
    : currency === 'USD' ? 1 : null;
  let amount = 0;
  let calls = 0;
  let found = false;
  for (const day of Object.values(ledger.days)) {
    const sessions = day && Array.isArray(day.sessions) ? day.sessions : [];
    for (const session of sessions) {
      if (!session || session.id !== sessionId) continue;
      found = true;
      calls += Number(session.calls) || 0;
      if (typeof session[currencyKey] === 'number') {
        amount += session[currencyKey];
      } else if (typeof session.cost === 'number' && rate !== null) {
        amount += session.cost * rate;
      }
    }
  }
  if (!found) return null;
  const decimals = Number.isInteger(config.decimals) && config.decimals >= 0 && config.decimals <= 4
    ? config.decimals
    : 2;
  return { amount, currency, symbol, decimals, calls };
}

function isLoopback(address) {
  return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}

function sendJson(response, status, value) {
  const body = JSON.stringify(value);
  response.writeHead(status, {
    'content-type': 'application/json; charset=utf-8',
    'cache-control': 'no-store',
    'content-length': Buffer.byteLength(body),
  });
  response.end(body);
}

async function readJsonBody(request, limit = MAX_BODY_BYTES) {
  const chunks = [];
  let size = 0;
  for await (const chunk of request) {
    size += chunk.length;
    if (size > limit) {
      const error = new Error('请求体过大');
      error.statusCode = 413;
      throw error;
    }
    chunks.push(chunk);
  }
  if (size === 0) return {};
  try {
    const value = JSON.parse(Buffer.concat(chunks).toString('utf8'));
    return value && typeof value === 'object' ? value : {};
  } catch {
    const error = new Error('请求体不是有效的 JSON');
    error.statusCode = 400;
    throw error;
  }
}

function messageText(content) {
  if (!Array.isArray(content)) return '';
  const parts = [];
  for (const block of content) {
    if (block && block.type === 'text' && typeof block.text === 'string') {
      parts.push(block.text);
    }
  }
  return parts.join('\n').trim();
}

function displayUserText(text) {
  let display = text;
  if (text.startsWith(BOOTSTRAP_START)) {
    const marker = text.indexOf(USER_MARKER);
    if (marker >= 0) display = text.slice(marker + USER_MARKER.length);
  }
  if (display.endsWith(STOP_GUIDANCE)) display = display.slice(0, -STOP_GUIDANCE.length);
  return display || text;
}

function isStopRequest(text) {
  const normalized = String(text || '')
    .trim()
    .toLowerCase()
    .replace(/[\s\u3000。.!！?？,，、~～…]/g, '');
  if (!normalized) return false;
  if (/不要停|别停|不能停|不用停|不要取消|别取消/.test(normalized)) return false;
  if (STOP_COMMANDS.has(normalized)) return true;
  const command = normalized
    .replace(/^(请|麻烦你|麻烦|给我|快|快速|立即|马上|先|你)/, '')
    .replace(/(吧|啊|呀|一下|了)$/, '');
  return STOP_COMMANDS.has(command);
}

class FrostlineChatBridge {
  constructor(scoped, config, appDir) {
    this.scoped = scoped;
    this.config = config || {};
    this.webServer = scoped.webServer;
    this.sessionController = scoped.sessionController;
    this.sessions = scoped.sessions;
    this.permissionPresets = scoped.permissionPresets;
    this.appDir = appDir;
    this.descriptorPath = path.join(appDir, BRIDGE_FILENAME);
    this.sessionCwd = resolveSessionCwd(this.config);
    const configuredManual = this.config && typeof this.config.manualStatePath === 'string' ? this.config.manualStatePath.trim() : '';
    const manualStatePath = configuredManual
      || (this.sessionCwd ? path.join(path.dirname(this.sessionCwd), 'ark-progress-state.json') : '');
    this.bootstrapHeader = buildBootstrapHeader(this.sessionCwd, manualStatePath);
    this.sessionTitle =
      this.config && typeof this.config.gameControlTitle === 'string' && this.config.gameControlTitle.trim()
        ? this.config.gameControlTitle.trim()
        : DEFAULT_SESSION_TITLE;
    this.baseUrl = String(this.webServer.getOrigin()).replace(/\/+$/, '');
    const dshHome = process.env.DSH_HOME && process.env.DSH_HOME.trim()
      ? process.env.DSH_HOME.trim()
      : path.join(os.homedir(), '.dsh');
    this.costLedgerPath = this.config && typeof this.config.costLedgerPath === 'string' && this.config.costLedgerPath.trim()
      ? this.config.costLedgerPath.trim()
      : path.join(dshHome, COST_LEDGER_RELATIVE);
    this.costCache = { mtimeMs: null, size: null, value: null };
    this.descriptor = this.loadDescriptor();
    this.token = this.descriptor.token;
    this.sessionId = typeof this.descriptor.sessionId === 'string' ? this.descriptor.sessionId : null;
    this.bootstrapDelivered = this.descriptor.bootstrapDelivered === true;
    this.bootstrapSeen = false;
    this.messages = new Map();
    this.pending = new Map();
    this.permission = null;
    this.canGrantFullAccess = true;
    this.running = false;
    this.pendingInput = [];
    this.snapshotReady = false;
    this.streamGeneration = 0;
    this.disposed = false;
    this.lastStreamError = null;
    this.streamActive = false;
    this.streamAbort = null;
    this.startingStream = null;
    this.creatingSession = null;
    this.readyTask = null;
    this.writeDescriptor();
    this.registerRoutes();
    this.scoped.effect(() => () => this.dispose(), 'arknights-progress: chat bridge lifecycle');
  }

  loadDescriptor() {
    let descriptor = {};
    try {
      const parsed = JSON.parse(fs.readFileSync(this.descriptorPath, 'utf8'));
      if (parsed && typeof parsed === 'object') descriptor = parsed;
    } catch {
      // No usable descriptor yet.
    }
    const token =
      typeof descriptor.token === 'string' && /^[0-9a-f]{32,128}$/i.test(descriptor.token)
        ? descriptor.token
        : randomBytes(32).toString('hex');
    return { ...descriptor, token };
  }

  writeDescriptor() {
    this.descriptor = {
      version: 1,
      baseUrl: this.baseUrl,
      token: this.token,
      sessionId: this.sessionId,
      sessionTitle: this.sessionTitle,
      bootstrapDelivered: this.bootstrapDelivered,
      updatedAt: Date.now(),
    };
    try {
      writePrivateFileAtomic(this.descriptorPath, JSON.stringify(this.descriptor, null, 2));
    } catch (error) {
      this.scoped.logger?.warn?.('arknights-progress: could not write chat bridge descriptor: %s', errorMessage(error));
    }
  }

  registerRoutes() {
    const routes = [
      ['state', (request, response) => this.handleState(request, response)],
      ['send', (request, response) => this.handleSend(request, response)],
      ['stop', (request, response) => this.handleStop(request, response)],
      ['new-session', (request, response) => this.handleNewSession(request, response)],
      ['permission', (request, response) => this.handlePermission(request, response)],
    ];
    for (const [name, handler] of routes) {
      this.scoped.effect(
        () =>
          this.webServer.register({
            kind: 'exact',
            path: `${ROUTE_PREFIX}/${name}`,
            // Requests come from Frostline, outside the browser cookie jar.
            // These routes require our loopback + per-install token instead.
            auth: 'anonymous',
            handler,
          }),
        `arknights-progress: chat ${name} route`
      );
    }
  }

  requireSessionCwd() {
    if (!this.sessionCwd) {
      throw new Error('game_control_cwd_not_configured: set gameControlCwd to a Maa-Agent workspace containing AGENTS.md');
    }
    return this.sessionCwd;
  }

  authorized(request) {
    if (!isLoopback(request.socket && request.socket.remoteAddress)) return false;
    const supplied = request.headers[TOKEN_HEADER];
    if (typeof supplied !== 'string') return false;
    const left = Buffer.from(supplied);
    const right = Buffer.from(this.token);
    return left.length === right.length && timingSafeEqual(left, right);
  }

  async ensureSession() {
    if (this.sessionId) return;
    if (this.creatingSession) return this.creatingSession;
    this.creatingSession = (async () => {
      const created = await this.sessionController.create({
        cwd: this.requireSessionCwd(),
        agentPreset: 'standard',
      });
      this.sessionId = String(created.sessionId);
      this.bootstrapDelivered = false;
      this.bootstrapSeen = false;
      this.messages.clear();
      this.pending.clear();
      this.permission = null;
      this.writeDescriptor();
      try {
        await this.sessionController.rename({
          sessionId: this.sessionId,
          title: this.sessionTitle,
        });
      } catch {
        // The generated title still leaves a usable dedicated Session.
      }
    })();
    try {
      await this.creatingSession;
    } finally {
      this.creatingSession = null;
    }
  }

  async ensureStream() {
    if (this.streamActive) return;
    if (this.startingStream) return this.startingStream;
    this.streamGeneration += 1;
    const generation = this.streamGeneration;
    this.startingStream = (async () => {
      if (this.disposed || !this.sessionId) return;
      const controller = new AbortController();
      this.streamAbort = controller;
      this.streamActive = true;
      this.lastStreamError = null;
      let resolveSnapshot;
      const snapshot = new Promise((resolve) => {
        resolveSnapshot = resolve;
      });

      void (async () => {
        try {
          const frames = this.sessionController.follow(
            {
              address: { kind: 'session', sessionId: this.sessionId },
              activate: true,
              maxMessages: SESSION_SNAPSHOT_MESSAGES,
            },
            controller.signal
          );
          for await (const frame of frames) {
            if (this.disposed || generation !== this.streamGeneration) break;
            if (!frame || typeof frame !== 'object') continue;
            if (frame.type === 'snapshot') {
              this.handleSnapshot(frame);
              resolveSnapshot();
            } else if (frame.type === 'event') {
              this.handleEvent(frame.event);
            }
          }
          if (!this.disposed && !controller.signal.aborted && generation === this.streamGeneration) {
            this.lastStreamError = 'DSH 会话事件流已结束';
          }
        } catch (error) {
          if (!this.disposed && !controller.signal.aborted && generation === this.streamGeneration) {
            this.lastStreamError = errorMessage(error);
          }
        } finally {
          if (generation === this.streamGeneration) {
            this.streamActive = false;
            if (this.streamAbort === controller) this.streamAbort = null;
          }
          resolveSnapshot();
        }
      })();

      await Promise.race([
        snapshot,
        new Promise((resolve) => {
          setTimeout(resolve, 7000);
        }),
      ]);
    })();
    const starting = this.startingStream;
    try {
      await starting;
    } finally {
      if (this.startingStream === starting) this.startingStream = null;
    }
  }

  stopStream() {
    this.streamGeneration += 1;
    if (this.streamAbort) {
      try {
        this.streamAbort.abort();
      } catch {
        // The stream is already closing.
      }
    }
    this.streamAbort = null;
    this.streamActive = false;
    this.startingStream = null;
    this.snapshotReady = false;
    this.lastStreamError = null;
  }

  async refreshPermission() {
    const session = this.sessionId ? this.sessions.get(this.sessionId) : undefined;
    if (session) {
      try {
        this.permission = this.permissionPresets.current(session);
      } catch {
        // Keep the permission from the latest follow snapshot when available.
      }
    }
    try {
      const catalog = this.permissionPresets.catalog();
      this.canGrantFullAccess =
        Array.isArray(catalog && catalog.options) &&
        catalog.options.some((option) => option && option.value === FULL_ACCESS_PRESET);
    } catch {
      this.canGrantFullAccess = true;
    }
  }

  async ensureReady() {
    if (this.readyTask) return this.readyTask;
    this.readyTask = (async () => {
      await this.ensureSession();
      await this.ensureStream();
      await this.refreshPermission();
    })();
    try {
      await this.readyTask;
    } finally {
      this.readyTask = null;
    }
  }

  readState() {
    return this.sessionController
      .state(
        { sessionId: this.sessionId },
        AbortSignal.timeout(6000)
      )
      .catch(() => null);
  }

  readSessionCost() {
    if (!this.sessionId) return null;
    let stat;
    try {
      stat = fs.statSync(this.costLedgerPath);
    } catch (error) {
      if (error && error.code === 'ENOENT') return null;
      return this.costCache.sessionId === this.sessionId ? this.costCache.value : null;
    }
    if (this.costCache.sessionId === this.sessionId
      && this.costCache.value
      && this.costCache.mtimeMs === stat.mtimeMs
      && this.costCache.size === stat.size) {
      return this.costCache.value;
    }
    try {
      const ledger = JSON.parse(fs.readFileSync(this.costLedgerPath, 'utf8'));
      const value = sessionCostFromLedger(ledger, this.sessionId);
      this.costCache = { sessionId: this.sessionId, mtimeMs: stat.mtimeMs, size: stat.size, value };
      return value;
    } catch (error) {
      // cost-meter is an optional companion plugin; do not fail the chat
      // simply because its ledger is temporarily missing or being rewritten.
      return this.costCache.sessionId === this.sessionId ? this.costCache.value : null;
    }
  }

  async readContext() {
    if (!this.sessionId) return null;
    try {
      const projections = await this.sessionController.projections(
        { sessionId: this.sessionId },
        AbortSignal.timeout(6000)
      );
      const values = projections && projections.values ? projections.values : null;
      const pressure = values && values.contextPressure;
      if (!pressure || typeof pressure !== 'object') return null;
      const used = Number(pressure.pressureTokens ?? pressure.projectedTokens);
      const window = Number(pressure.contextWindow);
      if (!Number.isFinite(used) || !Number.isFinite(window) || window <= 0) return null;
      const projected = Number(pressure.projectedTokens);
      return {
        usedTokens: Math.max(0, used),
        projectedTokens: Number.isFinite(projected) ? Math.max(0, projected) : null,
        windowTokens: window,
        ratio: Math.max(0, Math.min(1, used / window)),
      };
    } catch {
      return null;
    }
  }

  cleanupPending() {
    const cutoff = Date.now() - PENDING_TTL_MS;
    for (const [requestId, item] of this.pending) {
      if (!item || item.time < cutoff) this.pending.delete(requestId);
    }
  }

  async clearQueuedInput(state) {
    const queue = Array.isArray(state && state.queue) ? state.queue : [];
    let removed = 0;
    for (const item of queue) {
      if (!item || typeof item.id !== 'string') continue;
      try {
        await this.sessionController.updateQueue({
          sessionId: this.sessionId,
          itemId: item.id,
          action: { kind: 'remove' },
        });
        removed += 1;
      } catch {
        // The item may already have been claimed by the active turn.
      }
    }
    return removed;
  }

  handleSnapshot(frame) {
    this.messages.clear();
    this.bootstrapSeen = false;
    const records = Array.isArray(frame.records) ? frame.records : [];
    for (const record of records) {
      if (record && record.type === 'event') this.handleEvent(record.event);
    }
    const permissions = frame.projections && frame.projections.values && frame.projections.values.permissions;
    if (permissions && typeof permissions.currentValue === 'string') {
      this.permission = permissions.currentValue;
    }
    this.snapshotReady = true;
  }

  handleEvent(event) {
    if (!event || typeof event !== 'object') return;
    const surface = event.surfaceOp;
    if (surface && typeof surface === 'object' && surface.op === 'replace') {
      const start = Number(surface.startSeq);
      const end = Number(surface.endSeq);
      if (Number.isFinite(start) && Number.isFinite(end)) {
        for (const seq of [...this.messages.keys()]) {
          if (seq >= start && seq <= end) this.messages.delete(seq);
        }
      }
    }
    if (event.type !== 'user/message' && event.type !== 'assistant/message') return;
    const data = event.data;
    if (!data || typeof data !== 'object') return;
    // assistant/message wraps its Message under `message` with turn/step/usage;
    // user/message carries the Message fields directly. Context injections also
    // arrive as role=user events, so display them only when their producer is
    // the actual user.
    const message =
      data.message && typeof data.message === 'object' && data.message.role ? data.message : data;
    if (message.role === 'user') {
      const source = message.source && typeof message.source === 'object' ? message.source : null;
      if (!source || source.kind !== 'user') return;
      const text = messageText(message.content);
      if (!text) return;
      const seq = Number(event.seq);
      if (!Number.isFinite(seq)) return;
      if (typeof source.rpcId === 'string') this.pending.delete(source.rpcId);
      if (text.startsWith(BOOTSTRAP_START)) this.bootstrapSeen = true;
      this.messages.set(seq, {
        seq,
        role: 'user',
        text: displayUserText(text),
        time: Number(event.time) || Date.now(),
      });
      return;
    }
    if (message.role === 'assistant') {
      const text = messageText(message.content);
      if (!text) return;
      const seq = Number(event.seq);
      if (!Number.isFinite(seq)) return;
      this.messages.set(seq, {
        seq,
        role: 'assistant',
        text,
        time: Number(event.time) || Date.now(),
      });
    }
  }

  visibleMessages() {
    const durable = [...this.messages.values()].sort((left, right) => left.seq - right.seq);
    const pending = [...this.pending.entries()]
      .sort((left, right) => left[1].time - right[1].time)
      .map(([requestId, item]) => ({
        seq: Number.MAX_SAFE_INTEGER,
        role: 'user',
        text: item.text,
        time: item.time,
        pending: true,
        requestId,
      }));
    return [...durable, ...pending].slice(-SESSION_SNAPSHOT_MESSAGES);
  }

  async handleState(request, response) {
    if (!this.authorized(request)) {
      sendJson(response, 401, { error: '未授权的聊天桥请求' });
      return;
    }
    if ((request.method || 'GET') !== 'GET') {
      response.writeHead(405, { allow: 'GET' });
      response.end();
      return;
    }
    try {
      await this.ensureReady();
      if (!this.streamActive && this.lastStreamError) {
        sendJson(response, 503, { error: this.lastStreamError, code: 'stream-unavailable' });
        return;
      }
      const state = await this.readState();
      this.running = Boolean(state && state.running);
      this.pendingInput = Array.isArray(state && state.pendingInput) ? state.pendingInput : [];
      this.cleanupPending();
      await this.refreshPermission();
      const cost = this.readSessionCost();
      const context = await this.readContext();
      sendJson(response, 200, {
        ok: true,
        sessionId: this.sessionId,
        sessionTitle: this.sessionTitle,
        permission: this.permission,
        canGrantFullAccess: this.canGrantFullAccess,
        ready: this.snapshotReady,
        running: this.running,
        active: Boolean(state && state.active),
        pendingInput: this.pendingInput,
        messages: this.visibleMessages(),
        bootstrapDelivered: this.bootstrapDelivered,
        streamError: this.lastStreamError,
        cost,
        context,
        serverTime: Date.now(),
      });
    } catch (error) {
      sendJson(response, 503, { error: errorMessage(error), code: 'chat-unavailable' });
    }
  }

  async handleSend(request, response) {
    if (!this.authorized(request)) {
      sendJson(response, 401, { error: '未授权的聊天桥请求' });
      return;
    }
    if ((request.method || 'GET') !== 'POST') {
      response.writeHead(405, { allow: 'POST' });
      response.end();
      return;
    }
    let body;
    try {
      body = await readJsonBody(request);
    } catch (error) {
      sendJson(response, error.statusCode || 400, { error: errorMessage(error) });
      return;
    }
    const userText = typeof body.text === 'string' ? body.text.trim() : '';
    if (!userText) {
      sendJson(response, 400, { error: '消息不能为空' });
      return;
    }
    if (userText.length > MAX_MESSAGE_LENGTH) {
      sendJson(response, 413, { error: `消息过长（最多 ${MAX_MESSAGE_LENGTH} 个字符）` });
      return;
    }

    try {
      const stopIntent = isStopRequest(userText);
      await this.ensureReady();
      await this.refreshPermission();
      if (this.permission !== FULL_ACCESS_PRESET && !stopIntent) {
        sendJson(response, 409, {
          error: '游戏控制会话需要全权限才能运行 Maa-Agent 并启动游戏；请先在聊天界面开启。',
          code: 'permission-required',
          permission: this.permission,
        });
        return;
      }
      if (!this.streamActive && this.lastStreamError) {
        sendJson(response, 503, { error: this.lastStreamError, code: 'stream-unavailable' });
        return;
      }

      const state = await this.readState();
      const running = Boolean(state && state.running);
      this.running = running;

      const requestId = randomUUID();
      const includeBootstrap = !this.bootstrapDelivered && !this.bootstrapSeen;
      const promptText = stopIntent ? `${userText}${STOP_GUIDANCE}` : userText;
      const content = includeBootstrap ? `${this.bootstrapHeader}${USER_MARKER}${promptText}` : promptText;
      this.pending.set(requestId, { text: userText, time: Date.now() });

      // A running Agent receives ordinary chat as steering, so it can answer
      // between steps. A stop request aborts the active turn first, then starts
      // a dedicated stop/cleanup turn that is not itself the cancelled turn.
      let cancelError = null;
      let clearedQueueItems = 0;
      if (stopIntent) {
        clearedQueueItems = await this.clearQueuedInput(state);
        try {
          await this.sessionController.cancel({ sessionId: this.sessionId });
        } catch (error) {
          cancelError = errorMessage(error);
        }
      }
      const mode = !stopIntent && running ? 'steer' : 'queue';
      try {
        await this.sessionController.prompt(
          {
            requestId,
            sessionId: this.sessionId,
            mode,
            content: [{ type: 'text', text: content }],
          },
          AbortSignal.timeout(15000)
        );
      } catch (error) {
        this.pending.delete(requestId);
        throw error;
      }
      if (includeBootstrap) {
        this.bootstrapDelivered = true;
        this.writeDescriptor();
      }
      sendJson(response, 200, {
        ok: true,
        accepted: true,
        requestId,
        mode,
        stop: stopIntent,
        ...(clearedQueueItems ? { clearedQueueItems } : {}),
        ...(cancelError ? { cancelError } : {}),
      });
    } catch (error) {
      sendJson(response, 502, { error: errorMessage(error), code: 'prompt-failed' });
    }
  }

  async handleStop(request, response) {
    if (!this.authorized(request)) {
      sendJson(response, 401, { error: '未授权的聊天桥请求' });
      return;
    }
    if ((request.method || 'GET') !== 'POST') {
      response.writeHead(405, { allow: 'POST' });
      response.end();
      return;
    }
    try {
      await this.ensureReady();
      await this.refreshPermission();
      const state = await this.readState();
      const requestId = randomUUID();
      this.pending.set(requestId, { text: STOP_BUTTON_TEXT, time: Date.now() });
      const clearedQueueItems = await this.clearQueuedInput(state);
      let cancelError = null;
      try {
        await this.sessionController.cancel({ sessionId: this.sessionId });
      } catch (error) {
        cancelError = errorMessage(error);
      }
      // After cancel, use a fresh follow-up turn so the Agent can tear down any
      // Maa-Agent job that the abort alone did not terminate, and confirm it.
      try {
        await this.sessionController.prompt(
          {
            requestId,
            sessionId: this.sessionId,
            mode: 'queue',
            content: [{ type: 'text', text: `${STOP_BUTTON_TEXT}${STOP_GUIDANCE}` }],
          },
          AbortSignal.timeout(15000)
        );
      } catch (error) {
        this.pending.delete(requestId);
        throw error;
      }
      sendJson(response, 200, {
        ok: true,
        accepted: true,
        requestId,
        stop: true,
        ...(clearedQueueItems ? { clearedQueueItems } : {}),
        ...(cancelError ? { cancelError } : {}),
      });
    } catch (error) {
      sendJson(response, 502, { error: errorMessage(error), code: 'stop-failed' });
    }
  }

  async handleNewSession(request, response) {
    if (!this.authorized(request)) {
      sendJson(response, 401, { error: '未授权的聊天桥请求' });
      return;
    }
    if ((request.method || 'GET') !== 'POST') {
      response.writeHead(405, { allow: 'POST' });
      response.end();
      return;
    }
    try {
      await this.ensureReady();
      await this.refreshPermission();
      const state = await this.readState();
      if (!state) {
        sendJson(response, 503, { error: '无法确认当前会话是否空闲，请稍后重试', code: 'state-unavailable' });
        return;
      }
      const pendingInput = Array.isArray(state.pendingInput) ? state.pendingInput : [];
      const queue = Array.isArray(state.queue) ? state.queue : [];
      if (state.running || queue.length || pendingInput.length) {
        sendJson(response, 409, {
          error: 'Agent 正在运行或还有待处理的排队/确认事项，请先停止并处理后再新建会话。',
          code: 'session-busy',
        });
        return;
      }
      const cwd = this.requireSessionCwd();
      const previousSessionId = this.sessionId;
      const created = await this.sessionController.create({
        cwd,
        agentPreset: 'standard',
      });
      const newSessionId = String(created.sessionId);
      try {
        await this.sessionController.rename({
          sessionId: newSessionId,
          title: this.sessionTitle,
        });
      } catch {
        // The generated title still leaves a usable dedicated Session.
      }
      this.stopStream();
      this.sessionId = newSessionId;
      this.bootstrapDelivered = false;
      this.bootstrapSeen = false;
      this.messages.clear();
      this.pending.clear();
      this.permission = null;
      this.running = false;
      this.pendingInput = [];
      this.lastStreamError = null;
      this.costCache = { sessionId: null, mtimeMs: null, size: null, value: null };
      this.writeDescriptor();
      await this.ensureReady();
      sendJson(response, 200, {
        ok: true,
        sessionId: this.sessionId,
        previousSessionId,
      });
    } catch (error) {
      sendJson(response, 500, { error: errorMessage(error), code: 'new-session-failed' });
    }
  }

  async handlePermission(request, response) {
    if (!this.authorized(request)) {
      sendJson(response, 401, { error: '未授权的聊天桥请求' });
      return;
    }
    if ((request.method || 'GET') !== 'POST') {
      response.writeHead(405, { allow: 'POST' });
      response.end();
      return;
    }
    let body;
    try {
      body = await readJsonBody(request);
    } catch (error) {
      sendJson(response, error.statusCode || 400, { error: errorMessage(error) });
      return;
    }
    if (body.confirm !== 'full-access') {
      sendJson(response, 400, { error: '需要明确确认开启完全权限' });
      return;
    }
    try {
      await this.ensureReady();
      const session = this.sessionId ? this.sessions.get(this.sessionId) : undefined;
      if (!session) {
        sendJson(response, 503, { error: '游戏控制会话尚未就绪，请稍后重试' });
        return;
      }
      this.permissionPresets.set(session, FULL_ACCESS_PRESET);
      this.permission = FULL_ACCESS_PRESET;
      sendJson(response, 200, { ok: true, permission: FULL_ACCESS_PRESET });
    } catch (error) {
      sendJson(response, 500, { error: errorMessage(error), code: 'permission-failed' });
    }
  }

  dispose() {
    this.disposed = true;
    if (this.streamAbort) this.streamAbort.abort();
    this.streamAbort = null;
    this.streamActive = false;
    this.creatingSession = null;
    this.startingStream = null;
    this.readyTask = null;
  }
}

export function attachFrostlineChat(scoped, config, appDir) {
  return new FrostlineChatBridge(scoped, config, appDir);
}

export {
  DESCRIPTOR_MODE,
  buildBootstrapHeader,
  isLoopback,
  isStopRequest,
  resolveSessionCwd,
  sessionCostFromLedger,
  writePrivateFileAtomic,
};
