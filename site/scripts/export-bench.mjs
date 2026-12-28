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

export function findPython(options = {}) {
  const repoRoot = options.repoRoot ?? REPO_ROOT;
  const env = options.env ?? process.env;
  const candidates = (
    options.candidates ?? [
      env.PYTHON,
      path.join(repoRoot, '.venv', 'Scripts', 'python.exe'),
      path.join(repoRoot, '.venv', 'bin', 'python'),
      'python3',
      'python',
    ]
  ).filter(Boolean);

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

export function exportBench(options = {}) {
  const repoRoot = options.repoRoot ?? REPO_ROOT;
  const siteRoot = options.siteRoot ?? SITE_ROOT;
  const genPath = options.genPath ?? path.join(siteRoot, 'src', 'generated', 'bench-data.json');
  const pubPath = options.pubPath ?? path.join(siteRoot, 'public', 'data', 'bench.json');
  const py = options.python ?? findPython({ repoRoot, env: options.env });
  const tmpDir = mkdtempSync(path.join(os.tmpdir(), 'rnd-bench-export-'));
  const tmpDb = path.join(tmpDir, 'rnd.db');

  try {
    mkdirSync(path.dirname(genPath), { recursive: true });
    mkdirSync(path.dirname(pubPath), { recursive: true });

    const env = { ...(options.env ?? process.env), PYTHONPATH: repoRoot };
    const res = spawnSync(
      py,
      ['-m', 'mcptoolshop_rnd', '--library', repoRoot, '--db', tmpDb, 'bench', 'export', '--out', genPath],
      { cwd: repoRoot, env, encoding: 'utf8' },
    );
    if (res.status !== 0) {
      const err = new Error(
        `export-bench: python exited with status ${res.status ?? 1}: ${(res.stderr || res.stdout || '').trim()}`,
      );
      err.status = res.status ?? 1;
      err.stdout = res.stdout || '';
      err.stderr = res.stderr || '';
      throw err;
    }

    const parsed = JSON.parse(readFileSync(genPath, 'utf8'));
    const compact = JSON.stringify(parsed);
    writeFileSync(pubPath, compact, 'utf8');
    const kb = (Buffer.byteLength(compact, 'utf8') / 1024).toFixed(1);
    return { parsed, kb, genPath, pubPath };
  } finally {
    rmSync(tmpDir, { recursive: true, force: true });
  }
}

function isDirectRun() {
  return Boolean(process.argv[1]) && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
}

if (isDirectRun()) {
  try {
    const { parsed, kb } = exportBench();
    const st = parsed.stats;
    console.log(
      `export-bench: ${st.entries_total} entries, ${st.claims_total} claims, ${st.experiments_total} experiments, ` +
        `${st.charts_total} charts, ${st.instruments_total} instruments, ${st.catalog_total} catalog items (${kb} KB compact)`,
    );
  } catch (err) {
    if (err.stdout) console.error(err.stdout);
    if (err.stderr) console.error(err.stderr);
    else if (!err.stdout) console.error(err.message);
    process.exit(err.status ?? 1);
  }
}
