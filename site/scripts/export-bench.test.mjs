import assert from 'node:assert/strict';
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, describe, it } from 'node:test';
import { exportBench, findPython } from './export-bench.mjs';

describe('findPython', () => {
  it('finds a working Python >= 3.10 interpreter on this machine', () => {
    const py = findPython();
    assert.equal(typeof py, 'string');
    assert.ok(py.length > 0);
  });

  it('throws when no candidate satisfies Python >= 3.10', () => {
    assert.throws(
      () =>
        findPython({
          candidates: ['/nonexistent/path/to/python3', 'definitely-not-a-python-binary-xyz'],
        }),
      /Python >= 3\.10 is required/,
    );
  });
});

describe('exportBench', () => {
  const tempDirs = [];

  afterEach(() => {
    while (tempDirs.length > 0) {
      rmSync(tempDirs.pop(), { recursive: true, force: true });
    }
  });

  it('exports bench-data.json and compact bench.json into temporary paths', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-export-bench-test-'));
    tempDirs.push(dir);
    const genPath = path.join(dir, 'generated', 'bench-data.json');
    const pubPath = path.join(dir, 'public', 'bench.json');

    const result = exportBench({ genPath, pubPath });
    assert.equal(existsSync(genPath), true);
    assert.equal(existsSync(pubPath), true);
    assert.equal(result.genPath, genPath);
    assert.equal(result.pubPath, pubPath);
    assert.ok(result.parsed.stats.entries_total > 0);

    const pubRaw = readFileSync(pubPath, 'utf8');
    assert.equal(pubRaw.includes('\n'), false);
    assert.deepEqual(JSON.parse(pubRaw), result.parsed);
  });

  it('throws an error with status when python fails to export', () => {
    const dir = mkdtempSync(path.join(os.tmpdir(), 'rnd-export-bench-fail-'));
    tempDirs.push(dir);
    const missingRepo = path.join(dir, 'missing-repo');
    const genPath = path.join(dir, 'generated', 'bench-data.json');
    const pubPath = path.join(dir, 'public', 'bench.json');

    assert.throws(
      () => exportBench({ repoRoot: missingRepo, genPath, pubPath }),
      (err) => {
        assert.match(err.message, /python exited with status/);
        assert.equal(typeof err.status, 'number');
        assert.notEqual(err.status, 0);
        return true;
      },
    );
  });
});
