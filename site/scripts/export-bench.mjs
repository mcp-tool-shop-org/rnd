#!/usr/bin/env node
/**
 * Generate gitignored Research Bench JSON payloads from the live rnd library
 * using the zero-dependency `mcptoolshop_rnd` Python package:
 *   - site/src/generated/bench-data.json  (imported by Astro at build time)
 *   - site/public/data/bench.json         (compact JSON fetched by /bench/ client explorer)
 */

import { spawnSync } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT_DIR = path.dirname(fileURLToPath(import.meta.url));
const SITE_ROOT = path.resolve(SCRIPT_DIR, '..');
const REPO_ROOT = path.resolve(SITE_ROOT, '..');

function findPython() {
  const candidates = [
    process.env.PYTHON,
    path.join(REPO_ROOT, '.venv', 'Scripts', 'python.exe'),
    path.join(REPO_ROOT, '.venv', 'bin', 'python'),
    'python3',
    'python',
  ].filter(Boolean);

  for (const cand of candidates) {
    if ((cand.includes(path.sep) || cand.includes('/')) && !existsSync(cand)) continue;
    const probe = spawnSync(
      cand,
      ['-c', 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 2)'],
      { encoding: 'utf8' },
    );
    if (probe.status === 0) return cand;
  }
  throw new Error('export-bench: Python >= 3.10 is required to run `python -m mcptoolshop_rnd bench export`.');
}

const py = findPython();
const tmpDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-export-'));
const tmpDb = path.join(tmpDir, 'rnd.db');
const genPath = path.join(SITE_ROOT, 'src', 'generated', 'bench-data.json');
const pubPath = path.join(SITE_ROOT, 'public', 'data', 'bench.json');

try {
  mkdirSync(path.dirname(genPath), { recursive: true });
  mkdirSync(path.dirname(pubPath), { recursive: true });

  const env = { ...process.env, PYTHONPATH: REPO_ROOT };
  const res = spawnSync(
    py,
    ['-m', 'mcptoolshop_rnd', '--library', REPO_ROOT, '--db', tmpDb, 'bench', 'export', '--out', genPath],
    { cwd: REPO_ROOT, env, encoding: 'utf8' },
  );
  if (res.status !== 0) {
    console.error(res.stdout || '');
    console.error(res.stderr || '');
    process.exit(res.status ?? 1);
  }

  const parsed = JSON.parse(readFileSync(genPath, 'utf8'));
  writeFileSync(pubPath, JSON.stringify(parsed), 'utf8');
  const kb = (Buffer.byteLength(JSON.stringify(parsed), 'utf8') / 1024).toFixed(1);
  const st = parsed.stats;
  console.log(
    `export-bench: ${st.entries_total} entries, ${st.claims_total} claims, ${st.experiments_total} experiments, ` +
      `${st.charts_total} charts, ${st.instruments_total} instruments, ${st.catalog_total} catalog items (${kb} KB compact)`,
  );
} finally {
  rmSync(tmpDir, { recursive: true, force: true });
}
