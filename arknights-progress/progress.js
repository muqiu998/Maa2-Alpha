/**
 * Read-only derivation of Arknights chapter and stage progress.
 *
 * Sources:
 *   - stages: the installed game stage table (stage_table.json)
 *   - runs:   maa-agent run results under .runtime/runs
 *   - manual: a small JSON file for non-combat stage records (story/tutorial)
 *
 * Nothing in this module writes to disk.
 */
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const PLUGIN_DIR = path.dirname(fileURLToPath(import.meta.url));
const CHAPTER_TITLES_FILE = path.join(PLUGIN_DIR, 'data', 'chapter-titles.json');

function defaultDataPaths() {
  const configuredHome = process.env.MAA2_HOME && process.env.MAA2_HOME.trim();
  if (configuredHome) {
    const root = path.resolve(configuredHome);
    return {
      stageTablePath: path.join(root, 'stage_table.json'),
      runtimeDir: path.join(root, 'runtime'),
      manualStatePath: path.join(root, 'ark-progress-state.json'),
    };
  }
  // A source checkout keeps the Maa-Agent workspace next to this plugin.
  // Packaged installs do not have that layout and fall through to user data.
  const workspace = path.resolve(PLUGIN_DIR, '..');
  if (
    fs.existsSync(path.join(workspace, 'data', 'stage_table.json')) &&
    fs.existsSync(path.join(workspace, 'maa-agent', '.runtime'))
  ) {
    return {
      stageTablePath: path.join(workspace, 'data', 'stage_table.json'),
      runtimeDir: path.join(workspace, 'maa-agent', '.runtime'),
      manualStatePath: path.join(workspace, 'ark-progress-state.json'),
    };
  }
  const base = process.env.LOCALAPPDATA || process.env.APPDATA || os.homedir();
  const root = process.env.LOCALAPPDATA || process.env.APPDATA
    ? path.join(base, 'Maa2')
    : path.join(base, '.maa2');
  return {
    stageTablePath: path.join(root, 'stage_table.json'),
    runtimeDir: path.join(root, 'runtime'),
    manualStatePath: path.join(root, 'ark-progress-state.json'),
  };
}

const DEFAULT_PATHS = defaultDataPaths();
const DEFAULT_CONFIG = {
  stageTablePath: process.env.ARK_STAGE_TABLE || DEFAULT_PATHS.stageTablePath,
  runtimeDir: process.env.ARK_RUNTIME_DIR || DEFAULT_PATHS.runtimeDir,
  manualStatePath: process.env.ARK_MANUAL_STATE || DEFAULT_PATHS.manualStatePath,
  fallbackChapter: 'act47side',
  // Optional user-supplied mapping. No third-party wiki/game title table is
  // bundled or redistributed by the project; an absent file simply yields {}.
  chapterTitlesFile: process.env.MAA2_CHAPTER_TITLES || CHAPTER_TITLES_FILE,
  chapterTitles: {},
};

function readChapterTitleFile(file) {
  try {
    const parsed = JSON.parse(fs.readFileSync(file, 'utf8'));
    const titles = parsed && parsed.titles;
    if (!titles || typeof titles !== 'object' || Array.isArray(titles)) return {};
    return Object.fromEntries(Object.entries(titles).filter(([key, value]) => typeof key === 'string' && typeof value === 'string' && value.trim()));
  } catch {
    return {};
  }
}

const MAIN_TYPES = new Set(['MAIN', 'SUB', 'SPECIAL_STORY']);
const MAIN_ZONE_RE = /^(?:main_\d+|act\d+mainss_zone\d+)$/;
const ACTIVITY_SECTION_ORDER = ['main', 'ex', 'story', 'tutorial', 'extra', 'other'];
const MAINLINE_SECTION_ORDER = ['main', 'extra', 'interlude', 'tutorial', 'other'];
const categoryForSection = {
  main: 'combat',
  ex: 'combat',
  story: 'story',
  tutorial: 'tutorial',
  extra: 'extra',
  interlude: 'interlude',
  other: 'other',
};

function normalizeConfig(config = {}) {
  const chapterTitlesFile = config.chapterTitlesFile || DEFAULT_CONFIG.chapterTitlesFile;
  const chapterTitles = {
    ...DEFAULT_CONFIG.chapterTitles,
    ...readChapterTitleFile(chapterTitlesFile),
    ...(config.chapterTitles && typeof config.chapterTitles === 'object' ? config.chapterTitles : {}),
  };
  return {
    stageTablePath: config.stageTablePath || DEFAULT_CONFIG.stageTablePath,
    runtimeDir: config.runtimeDir || DEFAULT_CONFIG.runtimeDir,
    manualStatePath: config.manualStatePath || DEFAULT_CONFIG.manualStatePath,
    fallbackChapter: config.fallbackChapter || DEFAULT_CONFIG.fallbackChapter,
    chapterTitlesFile,
    chapterTitles,
  };
}

function codepointCompare(a, b) {
  return a < b ? -1 : a > b ? 1 : 0;
}

const naturalCollator = new Intl.Collator('zh-CN', { numeric: true, sensitivity: 'base' });

function compareCodes(a, b) {
  return naturalCollator.compare(a, b) || codepointCompare(a, b);
}

function activityKey(stageId) {
  if (!stageId) return null;
  const base = String(stageId).replace(/#f#$/, '');
  const underscore = base.indexOf('_');
  return underscore > 0 ? base.slice(0, underscore) : base;
}

function chapterOf(stage) {
  const type = stage.stageType || '';
  if (type === 'ACTIVITY') {
    const key = activityKey(stage.stageId);
    return key ? { key, kind: 'activity' } : null;
  }
  if (MAIN_TYPES.has(type) && MAIN_ZONE_RE.test(stage.zoneId || '')) {
    return { key: stage.zoneId, kind: 'mainline' };
  }
  return null;
}

function sectionOf(stage, chapterKind) {
  const code = stage.code || stage.stageId || '';
  if (chapterKind === 'activity') {
    const base = String(stage.stageId || '').replace(/#f#$/, '');
    if (/_ex\d+/i.test(base) || /-EX-/i.test(code)) return 'ex';
    if (/_st\d+/i.test(base) || /-ST-/i.test(code)) return 'story';
    if (/_tr\d+/i.test(base) || /-TR-/i.test(code)) return 'tutorial';
    if (/_sp\d+/i.test(base) || /-S-\d+/i.test(code)) return 'other';
    if (/_\d+/.test(base)) return 'main';
    return 'other';
  }
  if (/^TR-/i.test(code)) return 'tutorial';
  if (stage.stageType === 'SUB') return 'extra';
  if (stage.stageType === 'SPECIAL_STORY') return 'interlude';
  if (stage.stageType === 'MAIN') return 'main';
  return 'other';
}

function variantOf(stage, chapterKind) {
  const difficulty = stage.difficulty || 'NORMAL';
  if (difficulty === 'FOUR_STAR') return chapterKind === 'activity' ? 'raid' : 'hard';
  if (difficulty === 'SIX_STAR') return 'extra';
  return 'normal';
}

function mainlineNumber(key, nodes) {
  let match = /^main_(\d+)$/.exec(key);
  if (match) return Number(match[1]);
  for (const node of nodes) {
    match = /^(\d+)-/.exec(node.code);
    if (match) return Number(match[1]);
  }
  return null;
}

function entryCategory(entry) {
  if (entry.variant === 'raid') return 'raid';
  if (entry.variant === 'hard') return 'hard';
  if (entry.variant === 'extra') return 'extra';
  return categoryForSection[entry.section] || 'other';
}

function codePrefix(code) {
  const text = String(code || '');
  const dash = text.indexOf('-');
  return dash > 0 ? text.slice(0, dash) : text;
}

/**
 * Turn one stage_table.json object into chapter -> node -> stage entries.
 */
function buildStageData(table, config) {
  const rawStages = table && typeof table === 'object' ? table.stages || {} : {};
  const entries = [];
  const byId = new Map();
  const chapters = new Map();
  let totalEntries = 0;
  let otherEntryCount = 0;

  for (const [tableKey, raw] of Object.entries(rawStages)) {
    if (!raw || typeof raw !== 'object') continue;
    totalEntries += 1;
    const stage = { ...raw };
    if (!stage.stageId) stage.stageId = tableKey;
    const chapter = chapterOf(stage);
    if (!chapter) {
      otherEntryCount += 1;
      continue;
    }
    const code = String(stage.code || stage.stageId);
    const section = sectionOf(stage, chapter.kind);
    const variant = variantOf(stage, chapter.kind);
    const entry = {
      stageId: stage.stageId,
      code,
      name: stage.name || code,
      section,
      variant,
      category: 'other',
      chapterKey: chapter.key,
      chapterKind: chapter.kind,
    };
    entry.category = entryCategory(entry);
    entries.push(entry);
    byId.set(stage.stageId, entry);

    let chapterData = chapters.get(chapter.key);
    if (!chapterData) {
      chapterData = {
        key: chapter.key,
        kind: chapter.kind,
        title: '',
        prefix: '',
        chapterNumber: null,
        nodes: new Map(),
        entries: [],
        entryCount: 0,
        categoryTotals: {},
        sectionTotals: {},
      };
      chapters.set(chapter.key, chapterData);
    }
    chapterData.entries.push(entry);
    chapterData.entryCount += 1;
    chapterData.categoryTotals[entry.category] = (chapterData.categoryTotals[entry.category] || 0) + 1;
    chapterData.sectionTotals[entry.section] = (chapterData.sectionTotals[entry.section] || 0) + 1;

    let node = chapterData.nodes.get(code);
    if (!node) {
      node = {
        code,
        name: entry.name,
        section: entry.section,
        normal: null,
        raid: null,
        hard: null,
        extras: [],
      };
      chapterData.nodes.set(code, node);
    }
    const role = entry.variant;
    if (role === 'normal') {
      if (!node.normal) node.normal = entry;
    } else if (role === 'raid') {
      if (!node.raid) node.raid = entry;
    } else if (role === 'hard') {
      if (!node.hard) node.hard = entry;
    } else {
      node.extras.push(entry);
    }
  }

  for (const chapter of chapters.values()) {
    chapter.nodesArray = Array.from(chapter.nodes.values()).sort((a, b) => compareCodes(a.code, b.code));
    chapter.prefix = codePrefix(chapter.nodesArray[0]?.code);
    if (chapter.kind === 'mainline') {
      chapter.chapterNumber = mainlineNumber(chapter.key, chapter.nodesArray);
      chapter.title =
        config.chapterTitles[chapter.key] ||
        (chapter.chapterNumber === 0 ? '序章' : chapter.chapterNumber !== null ? `第${chapter.chapterNumber}章` : '主线篇章');
    } else {
      chapter.title = config.chapterTitles[chapter.key] || `活动 ${chapter.prefix || chapter.key}`;
    }
    delete chapter.nodes;
  }

  return {
    entries,
    byId,
    chapters,
    totalEntries,
    otherEntryCount,
  };
}

function isoOrNull(value) {
  if (typeof value !== 'string' || !value) return null;
  const timestamp = Date.parse(value);
  return Number.isFinite(timestamp) ? new Date(timestamp).toISOString() : null;
}

function timestampOfRun(result, fallbackMtime) {
  const candidates = [
    result?.after?.observed_at,
    result?.before?.observed_at,
    result?.observed_at,
  ];
  for (const candidate of candidates) {
    if (typeof candidate === 'string') {
      const parsed = Date.parse(candidate);
      if (Number.isFinite(parsed)) return parsed;
    }
  }
  return fallbackMtime;
}

function summarizeRun(runId, result, fallbackMtime) {
  const context = result && typeof result.context === 'object' ? result.context : {};
  const before = result && typeof result.before === 'object' ? result.before : {};
  const after = result && typeof result.after === 'object' ? result.after : {};
  const beforeText = String(before.recognized_text || '');
  const afterText = String(after.recognized_text || '');
  const stageId = context.stage_id || null;
  const attemptAt = timestampOfRun(result, fallbackMtime);
  const declaredMode = context.mode;
  const mode =
    declaredMode === 'normal' || declaredMode === 'raid' || declaredMode === 'hard'
      ? declaredMode
      : /开始突袭/.test(beforeText)
        ? 'raid'
        : /磨难/.test(beforeText)
          ? 'hard'
          : 'normal';
  const failed =
    result?.game_result === 'failed' ||
    after.state === 'failure' ||
    /任务失败|MISSION\s*FAILED/i.test(afterText);
  // A first clear can roll straight into a story cutscene before the game
  // reaches the settlement screen. In that case the executor is completed,
  // the state is not a failure, and the screen shows the story skip control.
  const postBattleStory =
    !failed &&
    result?.executor === 'completed' &&
    after.state !== 'settlement' &&
    after.state !== 'stage_ready' &&
    /自动\s*OFF|跳过|SKIP/i.test(afterText);
  const cleared =
    result?.game_result === 'full_clear' ||
    postBattleStory ||
    (!failed &&
      result?.executor === 'completed' &&
      after.state === 'settlement' &&
      /行动结束|MISSION\s*RESULTS/i.test(afterText));
  const status = cleared ? 'cleared' : failed ? 'failed' : 'unknown';
  const stars =
    typeof after.stars === 'number'
      ? after.stars
      : typeof result?.stars === 'number'
        ? result.stars
        : null;
  return {
    runId,
    stageId,
    mode,
    status,
    stars,
    attemptAt,
    at: new Date(attemptAt).toISOString(),
    executor: result?.executor || null,
    gameResult: result?.game_result || null,
    afterState: after.state || null,
  };
}

function emptyStatus() {
  return {
    cleared: false,
    attempts: 0,
    lastAttemptAt: null,
    lastAttemptStatus: null,
    lastSuccessAt: null,
    stars: null,
    source: null,
  };
}

function statusKey(chapterKey, code, mode) {
  return `${chapterKey}\u0000${code}\u0000${mode}`;
}

function addFactToStatus(map, entry, fact) {
  const key = statusKey(entry.chapterKey, entry.code, fact.mode);
  const status = map.get(key) || emptyStatus();
  status.attempts += 1;
  status.lastAttemptAt = fact.at;
  status.lastAttemptStatus = fact.status;
  if (fact.status === 'cleared') {
    status.cleared = true;
    status.lastSuccessAt = fact.at;
    if (fact.stars !== null) status.stars = fact.stars;
    status.source = 'runs';
  }
  map.set(key, status);
}

function addManualStatus(map, entry, styleMtimeMs, detail = null) {
  const key = statusKey(entry.chapterKey, entry.code, entry.variant);
  const status = map.get(key) || emptyStatus();
  status.cleared = true;
  status.source = 'manual';
  const recordedAt = detail && typeof detail.cleared_at === 'string' ? Date.parse(detail.cleared_at) : Number.NaN;
  if (Number.isFinite(recordedAt)) {
    if (!status.lastSuccessAt || Date.parse(status.lastSuccessAt) <= recordedAt) {
      status.lastSuccessAt = new Date(recordedAt).toISOString();
    }
  } else if (!status.lastSuccessAt) {
    status.lastSuccessAt = new Date(styleMtimeMs).toISOString();
  }
  if (detail && typeof detail.stars === 'number' && Number.isFinite(detail.stars)) {
    status.stars = detail.stars;
  }
  map.set(key, status);
}

function loadJsonCached(state, key, file) {
  let stat;
  try {
    stat = fs.statSync(file);
  } catch (error) {
    state[key] = null;
    return { value: null, missing: true, error: null };
  }
  const cached = state[key];
  if (cached && cached.mtimeMs === stat.mtimeMs && cached.size === stat.size) {
    return { value: cached.value, missing: false, error: null };
  }
  try {
    const value = JSON.parse(fs.readFileSync(file, 'utf8'));
    state[key] = { value, mtimeMs: stat.mtimeMs, size: stat.size };
    return { value, missing: false, error: null };
  } catch (error) {
    state[key] = null;
    return { value: null, missing: false, error };
  }
}

function formattedSummary(chapter, statusMap) {
  const clearedByCategory = {};
  let clearedEntries = 0;
  let hasRecords = false;
  for (const entry of chapter.entries) {
    const status = statusMap.get(statusKey(chapter.key, entry.code, entry.variant));
    if (!status) continue;
    if (status.attempts > 0 || status.cleared) hasRecords = true;
    if (status.cleared) {
      clearedEntries += 1;
      clearedByCategory[entry.category] = (clearedByCategory[entry.category] || 0) + 1;
    }
  }
  const categories = Object.entries(chapter.categoryTotals)
    .map(([key, total]) => ({ key, total, cleared: clearedByCategory[key] || 0 }))
    .sort((a, b) => categoryOrder(a.key) - categoryOrder(b.key));
  return {
    key: chapter.key,
    kind: chapter.kind,
    title: chapter.title,
    prefix: chapter.prefix,
    chapterNumber: chapter.chapterNumber,
    nodeCount: chapter.nodesArray.length,
    entryCount: chapter.entryCount,
    clearedEntries,
    hasRecords,
    categories,
  };
}

function categoryOrder(key) {
  return ['combat', 'raid', 'hard', 'story', 'tutorial', 'interlude', 'extra', 'other'].indexOf(key);
}

function variantFromStatus(entry, statusMap) {
  if (!entry) return null;
  const status = statusMap.get(statusKey(entry.chapterKey, entry.code, entry.variant));
  return {
    stageId: entry.stageId,
    cleared: Boolean(status && status.cleared),
    stars: status?.stars ?? null,
    attempts: status?.attempts ?? 0,
    lastAttemptAt: status?.lastAttemptAt ?? null,
    lastAttemptStatus: status?.lastAttemptStatus ?? null,
    lastSuccessAt: status?.lastSuccessAt ?? null,
    source: status?.source ?? null,
  };
}

function buildSectionRows(chapter, statusMap, current) {
  const sectionOrder = chapter.kind === 'mainline' ? MAINLINE_SECTION_ORDER : ACTIVITY_SECTION_ORDER;
  const sections = new Map();
  for (const node of chapter.nodesArray) {
    const row = {
      code: node.code,
      name: node.name,
      section: node.section,
      normal: variantFromStatus(node.normal, statusMap),
      raid: variantFromStatus(node.raid, statusMap),
      hard: variantFromStatus(node.hard, statusMap),
      extras: node.extras.map((entry) => ({
        stageId: entry.stageId,
        category: entry.category,
        ...variantFromStatus(entry, statusMap),
      })),
      current:
        current && current.code === node.code
          ? {
              mode: current.mode,
              cleared: current.cleared,
              attempts: current.attempts,
            }
          : null,
    };
    if (!sections.has(node.section)) sections.set(node.section, []);
    sections.get(node.section).push(row);
  }
  return sectionOrder
    .filter((key) => sections.has(key))
    .map((key) => ({
      key,
      labelKey: key,
      total: sections.get(key).length,
      stages: sections.get(key),
    }));
}

function getExistingTitle(config, chapter) {
  return chapter.kind === 'mainline'
    ? config.chapterTitles[chapter.key] ||
        (chapter.chapterNumber === 0
          ? '序章'
          : chapter.chapterNumber !== null
            ? `第${chapter.chapterNumber}章`
            : '主线篇章')
    : config.chapterTitles[chapter.key] || `活动 ${chapter.prefix || chapter.key}`;
}

export class ProgressStore {
  constructor(config = {}) {
    this.config = normalizeConfig(config);
    this.stageCache = null;
    this.runCache = new Map();
    this.manualCache = null;
    this.warnedMissingRuns = false;
  }

  readStageData() {
    const file = this.config.stageTablePath;
    if (!file || !fs.existsSync(file)) {
      throw new Error(`stage_table_not_configured: 找不到关卡表 ${file || '（未设置）'}；请在插件配置 stageTablePath、环境变量 ARK_STAGE_TABLE 或 MAA2_HOME 数据目录中提供关卡表`);
    }
    const stat = fs.statSync(file);
    if (
      this.stageCache &&
      this.stageCache.mtimeMs === stat.mtimeMs &&
      this.stageCache.size === stat.size
    ) {
      return this.stageCache.data;
    }
    const table = JSON.parse(fs.readFileSync(file, 'utf8'));
    const data = buildStageData(table, this.config);
    this.stageCache = { mtimeMs: stat.mtimeMs, size: stat.size, data };
    return data;
  }

  readManualState() {
    const result = loadJsonCached(this, 'manualCache', this.config.manualStatePath);
    if (result.missing) return { data: null, warnings: [] };
    if (result.error) {
      return {
        data: null,
        warnings: [`无法读取进度补录文件：${result.error.message}`],
      };
    }
    const data = result.value;
    if (!data || typeof data !== 'object' || Array.isArray(data)) {
      return { data: {}, warnings: ['进度补录文件不是 JSON 对象'] };
    }
    return { data, warnings: [] };
  }

  readRuns(stageData) {
    const runsDir = path.join(this.config.runtimeDir, 'runs');
    let dirs;
    try {
      dirs = fs.readdirSync(runsDir, { withFileTypes: true }).filter((directory) => directory.isDirectory());
    } catch {
      if (!this.warnedMissingRuns) {
        this.warnedMissingRuns = true;
      }
      this.runCache = new Map();
      return { facts: [], warnings: [`找不到运行记录目录：${runsDir}`] };
    }
    const nextCache = new Map();
    const warnings = [];
    for (const directory of dirs) {
      const resultPath = path.join(runsDir, directory.name, 'result.json');
      let stat;
      try {
        stat = fs.statSync(resultPath);
      } catch {
        continue;
      }
      const cached = this.runCache.get(directory.name);
      if (cached && cached.mtimeMs === stat.mtimeMs && cached.size === stat.size) {
        nextCache.set(directory.name, cached);
        continue;
      }
      try {
        const result = JSON.parse(fs.readFileSync(resultPath, 'utf8'));
        const fact = summarizeRun(directory.name, result, stat.mtimeMs);
        if (!fact.stageId) continue;
        nextCache.set(directory.name, { mtimeMs: stat.mtimeMs, size: stat.size, fact });
      } catch {
        // A run that is being written can be incomplete. It will be picked up
        // on a later poll; keep the UI on the previous result instead of failing.
        warnings.push(`跳过无法解析的运行记录：${directory.name}`);
      }
    }
    this.runCache = nextCache;
    const facts = Array.from(nextCache.values())
      .map((item) => item.fact)
      .sort((a, b) => b.attemptAt - a.attemptAt || codepointCompare(a.runId, b.runId));
    return { facts, warnings };
  }

  buildStatusMap(stageData, facts, manualData) {
    const map = new Map();
    for (const fact of facts.slice().reverse()) {
      const entry = stageData.byId.get(fact.stageId);
      if (!entry) continue;
      addFactToStatus(map, entry, fact);
    }
    if (manualData && manualData.cleared && typeof manualData.cleared === 'object') {
      const manualTime = this.manualCache?.mtimeMs || Date.now();
      const details = manualData.details && typeof manualData.details === 'object' ? manualData.details : {};
      for (const [stageId, modes] of Object.entries(manualData.cleared)) {
        const entry = stageData.byId.get(stageId);
        if (!entry) continue;
        if (!Array.isArray(modes)) continue;
        const detail = details[stageId] && typeof details[stageId] === 'object' ? details[stageId] : null;
        for (const mode of modes) {
          if (mode !== entry.variant) continue;
          addManualStatus(map, entry, manualTime, detail);
        }
      }
    }
    return map;
  }

  manualVerifiedEvents(stageData, manualData) {
    const events = [];
    if (!manualData || !manualData.cleared || typeof manualData.cleared !== 'object') return events;
    const details = manualData.details && typeof manualData.details === 'object' ? manualData.details : {};
    for (const [stageId, modes] of Object.entries(manualData.cleared)) {
      const entry = stageData.byId.get(stageId);
      if (!entry || !Array.isArray(modes) || !modes.includes(entry.variant)) continue;
      const detail = details[stageId];
      if (!detail || typeof detail !== 'object' || typeof detail.cleared_at !== 'string') continue;
      const at = Date.parse(detail.cleared_at);
      if (!Number.isFinite(at)) continue;
      events.push({ stageId, entry, mode: entry.variant, at });
    }
    return events;
  }

  getState(requestedChapter) {
    const stageData = this.readStageData();
    const manualResult = this.readManualState();
    const runResult = this.readRuns(stageData);
    const warnings = [...manualResult.warnings, ...runResult.warnings];
    const statusMap = this.buildStatusMap(stageData, runResult.facts, manualResult.data);

    const latestFact = runResult.facts[0] || null;
    const latestEntry = latestFact ? stageData.byId.get(latestFact.stageId) : null;
    let currentChapterKey = latestEntry?.chapterKey || this.config.fallbackChapter;
    const latestNode = latestEntry ? stageData.chapters.get(latestEntry.chapterKey)?.nodesArray?.find((node) => node.code === latestEntry.code) : null;
    const latestStatus = latestEntry
      ? statusMap.get(statusKey(latestEntry.chapterKey, latestEntry.code, latestFact.mode))
      : null;
    let current = latestEntry
      ? {
          chapterKey: latestEntry.chapterKey,
          code: latestEntry.code,
          name: latestNode?.name || latestEntry.name,
          mode: latestFact.mode,
          at: latestFact.at,
          runId: latestFact.runId,
          attempts: latestStatus?.attempts ?? 0,
          cleared: Boolean(latestStatus?.cleared),
          clearedAt: latestStatus?.lastSuccessAt ?? null,
          clearedSource: latestStatus?.source ?? null,
          attemptStatus: latestFact.status,
          stars: latestStatus?.stars ?? null,
        }
      : null;

    const manualEvents = this.manualVerifiedEvents(stageData, manualResult.data);
    let latestManual = null;
    for (const event of manualEvents) {
      if (!latestManual || event.at > latestManual.at || (event.at === latestManual.at && event.stageId > latestManual.stageId)) {
        latestManual = event;
      }
    }
    if (latestManual && (!latestFact || latestManual.at > latestFact.attemptAt)) {
      currentChapterKey = latestManual.entry.chapterKey;
      const manualChapter = stageData.chapters.get(currentChapterKey);
      const manualNode = manualChapter?.nodesArray?.find((node) => node.code === latestManual.entry.code);
      const manualStatus = statusMap.get(statusKey(currentChapterKey, latestManual.entry.code, latestManual.mode)) || {};
      current = {
        chapterKey: currentChapterKey,
        code: latestManual.entry.code,
        name: manualNode?.name || latestManual.entry.name,
        mode: latestManual.mode,
        at: new Date(latestManual.at).toISOString(),
        runId: null,
        attempts: manualStatus.attempts ?? 0,
        cleared: true,
        clearedAt: manualStatus.lastSuccessAt || new Date(latestManual.at).toISOString(),
        clearedSource: 'manual',
        attemptStatus: 'cleared',
        stars: manualStatus.stars ?? null,
      };
    }

    const manualLatestByChapter = new Map();
    for (const event of manualEvents) {
      const key = event.entry.chapterKey;
      manualLatestByChapter.set(key, Math.max(manualLatestByChapter.get(key) || 0, event.at));
    }

    const chapterList = (kind) => {
      const list = [];
      for (const chapter of stageData.chapters.values()) {
        if (chapter.kind !== kind) continue;
        if (kind === 'activity' && chapter.key !== currentChapterKey) {
          let hasFacts = false;
          let hasManual = false;
          for (const entry of chapter.entries) {
            const status = statusMap.get(statusKey(chapter.key, entry.code, entry.variant));
            if (status && status.attempts > 0) hasFacts = true;
            if (status && status.source === 'manual' && status.cleared) hasManual = true;
            if (hasFacts || hasManual) break;
          }
          if (!hasFacts && !hasManual) continue;
        }
        const summary = formattedSummary(chapter, statusMap);
        summary.title = getExistingTitle(this.config, chapter);
        list.push({ chapter, summary });
      }
      if (kind === 'mainline') {
        list.sort(
          (a, b) =>
            (a.chapter.chapterNumber ?? Number.MAX_SAFE_INTEGER) -
              (b.chapter.chapterNumber ?? Number.MAX_SAFE_INTEGER) ||
            compareCodes(a.chapter.key, b.chapter.key),
        );
      } else {
        list.sort((a, b) => {
          if (a.chapter.key === currentChapterKey) return -1;
          if (b.chapter.key === currentChapterKey) return 1;
          const aTime = Math.max(
            0,
            manualLatestByChapter.get(a.chapter.key) || 0,
            ...runResult.facts
              .filter((fact) => stageData.byId.get(fact.stageId)?.chapterKey === a.chapter.key)
              .map((fact) => fact.attemptAt),
          );
          const bTime = Math.max(
            0,
            manualLatestByChapter.get(b.chapter.key) || 0,
            ...runResult.facts
              .filter((fact) => stageData.byId.get(fact.stageId)?.chapterKey === b.chapter.key)
              .map((fact) => fact.attemptAt),
          );
          return bTime - aTime || compareCodes(a.chapter.prefix, b.chapter.prefix);
        });
      }
      return list.map((item) => item.summary);
    };

    const requested = typeof requestedChapter === 'string' && requestedChapter ? requestedChapter : null;
    const requestedChapterData = requested ? stageData.chapters.get(requested) : null;
    const selectedChapterData =
      requestedChapterData || stageData.chapters.get(currentChapterKey) || stageData.chapters.values().next().value;

    const selectedCurrent =
      current && selectedChapterData && current.chapterKey === selectedChapterData.key ? current : null;
    const selectedSummary = formattedSummary(selectedChapterData, statusMap);
    const selectedDetail = {
      ...selectedSummary,
      title: getExistingTitle(this.config, selectedChapterData),
      current: selectedCurrent,
      sections: buildSectionRows(selectedChapterData, statusMap, selectedCurrent),
    };

    const currentChapterData = stageData.chapters.get(currentChapterKey);
    const currentChapter = currentChapterData
      ? {
          ...formattedSummary(currentChapterData, statusMap),
          title: getExistingTitle(this.config, currentChapterData),
        }
      : null;

    const mainline = chapterList('mainline');
    const events = chapterList('activity');

    return {
      generatedAt: new Date().toISOString(),
      currentChapterKey,
      selectedChapterKey: selectedChapterData.key,
      overview: {
        totalEntries: stageData.totalEntries,
        totalChapters: mainline.length + Array.from(stageData.chapters.values()).filter((c) => c.kind === 'activity').length,
        mainlineChapters: mainline.length,
        activityChapters: Array.from(stageData.chapters.values()).filter((c) => c.kind === 'activity').length,
        otherEntries: stageData.otherEntryCount,
        runCount: runResult.facts.length,
      },
      chapters: { events, mainline },
      currentChapter,
      chapter: selectedDetail,
      sources: {
        stageTable: path.basename(this.config.stageTablePath),
        runtime: 'maa-agent/.runtime/runs',
        manualState: path.basename(this.config.manualStatePath),
        manualStatePresent: Boolean(manualResult.data),
      },
      warnings,
    };
  }
}

export { normalizeConfig };
