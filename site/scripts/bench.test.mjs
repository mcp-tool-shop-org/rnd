import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, it } from 'node:test';
import { loadBenchDataset, resetBenchDatasetCache } from '../src/lib/bench.ts';

function makeFixture(version) {
  return {
    generated_at: '2026-10-20T00:00:00Z',
    version,
    repo_url: 'https://github.com/mcp-tool-shop-org/rnd',
    stats: {
      entries_total: 1,
      instruments_total: 0,
      indexed_total: 1,
      questions_total: 0,
      claims_total: 0,
      claims_by_state: {},
      sources_total: 0,
      sources_by_tier: {},
      experiments_total: 0,
      experiments_with_readme: 0,
      charts_total: 0,
      catalog_total: 0,
      by_kind: {},
      by_relevance: {},
      top_fields: [],
    },
    entries: [],
    claims: [],
    instruments: [],
    experiments: [],
    charts: [],
    catalog: { meta: null, items: [] },
  };
}

describe('loadBenchDataset', () => {
  const tempDirs = [];

  afterEach(() => {
    resetBenchDatasetCache();
    while (tempDirs.length > 0) {
      rmSync(tempDirs.pop(), { recursive: true, force: true });
    }
  });

  it('loads a JSON fixture from an explicit path and caches it until reset', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-test-'));
    tempDirs.push(dir);
    const filePath = path.join(dir, 'bench-data.json');
    writeFileSync(filePath, JSON.stringify(makeFixture('1.0.0')), 'utf8');

    const first = loadBenchDataset(filePath);
    assert.equal(first.version, '1.0.0');

    // Overwrite on disk; cached object should still be returned until cache is reset
    writeFileSync(filePath, JSON.stringify(makeFixture('2.0.0')), 'utf8');
    const second = loadBenchDataset(filePath);
    assert.strictEqual(second, first);
    assert.equal(second.version, '1.0.0');

    resetBenchDatasetCache();
    const reloaded = loadBenchDataset(filePath);
    assert.equal(reloaded.version, '2.0.0');
  });

  it('reloads when called with a different path', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-test-'));
    tempDirs.push(dir);
    const pathA = path.join(dir, 'a.json');
    const pathB = path.join(dir, 'b.json');
    writeFileSync(pathA, JSON.stringify(makeFixture('1.0.0')), 'utf8');
    writeFileSync(pathB, JSON.stringify(makeFixture('2.0.0')), 'utf8');

    assert.equal(loadBenchDataset(pathA).version, '1.0.0');
    assert.equal(loadBenchDataset(pathB).version, '2.0.0');
  });

  it('resolves src/generated/bench-data.json relative to process.cwd() by default', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-cwd-'));
    tempDirs.push(dir);
    const genDir = path.join(dir, 'src', 'generated');
    mkdirSync(genDir, { recursive: true });
    writeFileSync(path.join(genDir, 'bench-data.json'), JSON.stringify(makeFixture('3.1.4')), 'utf8');

    const prevCwd = process.cwd();
    try {
      process.chdir(dir);
      const data = loadBenchDataset();
      assert.equal(data.version, '3.1.4');
    } finally {
      process.chdir(prevCwd);
    }
  });

  it('throws on missing files and malformed JSON', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-err-'));
    tempDirs.push(dir);

    assert.throws(() => loadBenchDataset(path.join(dir, 'does-not-exist.json')), {
      code: 'ENOENT',
    });

    const badJson = path.join(dir, 'bad.json');
    writeFileSync(badJson, '{not valid json', 'utf8');
    assert.throws(() => loadBenchDataset(badJson), SyntaxError);
  });
});
