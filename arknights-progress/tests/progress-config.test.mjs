import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const expectedTitles = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', 'data', 'chapter-titles.json');

test('MAA2_HOME supplies portable per-user defaults without workstation paths', async (t) => {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'maa2-progress-config-'));
  const previous = process.env.MAA2_HOME;
  t.after(() => {
    if (previous === undefined) delete process.env.MAA2_HOME;
    else process.env.MAA2_HOME = previous;
    fs.rmSync(directory, { recursive: true, force: true });
  });
  process.env.MAA2_HOME = directory;
  const library = await import(`../progress.js?home=${Date.now()}`);
  const config = library.normalizeConfig({});
  assert.equal(config.stageTablePath, path.join(directory, 'stage_table.json'));
  assert.equal(config.runtimeDir, path.join(directory, 'runtime'));
  assert.equal(config.manualStatePath, path.join(directory, 'ark-progress-state.json'));
  assert.equal(config.fallbackChapter, 'act47side');
  assert.equal(config.chapterTitlesFile, expectedTitles);
  // A maintainer's ignored local file may exist on this machine; explicitly
  // pointing at an absent mapping proves no built-in activity names are bundled.
  const withoutOptionalFile = library.normalizeConfig({ chapterTitlesFile: path.join(directory, 'absent-titles.json') });
  assert.deepEqual(withoutOptionalFile.chapterTitles, {}, 'missing optional user mapping falls back without error');
  // USER DATA must follow the configured home, not a hardcoded drive.
  for (const key of ['stageTablePath', 'runtimeDir', 'manualStatePath']) {
    assert.ok(path.resolve(config[key]).startsWith(path.resolve(directory)), key);
  }
  assert.throws(
    () => new library.ProgressStore({}).getState(),
    /stage_table_not_configured/,
    'an unconfigured per-user directory should give an actionable error'
  );
});

test('explicit progress configuration takes precedence over defaults', () => {
  // Import without the cache-busting query too: normalizeConfig is deterministic.
  return import('../progress.js').then(({ normalizeConfig }) => {
    const explicit = normalizeConfig({
      stageTablePath: '/chosen/stages.json',
      runtimeDir: '/chosen/runtime',
      manualStatePath: '/chosen/manual.json',
      fallbackChapter: 'act26side',
      chapterTitlesFile: '/chosen/titles.json',
      chapterTitles: { act26side: 'Configured title' },
    });
    assert.equal(explicit.stageTablePath, '/chosen/stages.json');
    assert.equal(explicit.runtimeDir, '/chosen/runtime');
    assert.equal(explicit.manualStatePath, '/chosen/manual.json');
    assert.equal(explicit.chapterTitlesFile, '/chosen/titles.json');
    assert.equal(explicit.fallbackChapter, 'act26side');
    assert.equal(explicit.chapterTitles.act26side, 'Configured title');
  });
});
