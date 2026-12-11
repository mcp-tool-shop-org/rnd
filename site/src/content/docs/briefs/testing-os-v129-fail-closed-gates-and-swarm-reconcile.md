---
title: "Closing four fail-open traps in a multi-agent test control plane (testing-os v1.29.0)"
description: "How dogfood-lab/testing-os v1.29.0 turned silent scenario 404s, corrupt record skips, and mid-rewind Git/SQLite crashes into fail-closed gates and deterministic reconciliation—plus two release-spine catches."
date: 2026-12-11
status: confirmed
shelf: shipped in dogfood-lab/testing-os v1.29.0
---

## The question

When a testing control plane enforces release quality across an entire organization of repos (`7` `@dogfood-lab/*` packages, SQLite swarm orchestration, and ingested dogfood receipts), the scariest bugs aren't loud crashes—they are **fail-open silences** where a missing file, a corrupt JSON record, or an interrupted `git reset --hard` lets a pipeline keep marching on green.

During our `v1.28.1` technical audit of `dogfood-lab/testing-os`, four exact fail-open seams showed up. `v1.29.0` (`77da81e9` -> `8ec57647` -> `7d5ddcfe`) closed all four, and shipping it surfaced two more release-spine lessons worth recording while fresh.

## What we found

### 1. Required scenarios that weren't run—or returned `404`—silently downgraded to warnings

In `v1.28.1`, two adjacent halves of policy verification failed open:

- `packages/verify/validators/policy.js` checked execution modes and CI requirements for the scenarios a submission *included*, without asserting that every scenario listed in `surfacePolicy.required_scenarios` had actually been submitted.
- `packages/ingest/load-context.js` caught a `404 not_found` when fetching `dogfood/scenarios/<id>.yaml` at the attested commit and pushed a soft warning (*"required_steps unenforced"*) instead of an error.

In `v1.29.0`, both paths now respect `enforcement.mode` (`required` by default whenever a repo policy exists and isn't `exempt` or `warn-only`): omitting a policy-required scenario (`policy.js:319-335`) or returning `404 not_found` on a required scenario definition (`load-context.js:689-698`) **fails closed with a hard rejection** instead of silently passing with a warning nobody reads.

### 2. Read-only strict corpus & chain-integrity gates (`CorpusIntegrityError`)

Index rebuilders often skip unparseable JSON files so one bad artifact doesn't break a dashboard. That convenience turns dangerous when the same code runs as a CI integrity check.

`v1.29.0` adds `{ dryRun, strict }` modes to `rebuildIndexes()` (`packages/ingest/rebuild-indexes.js:58-77`, `240-245`): under `--strict`, any unparseable record (`corrupted[]`) or record lacking `run_id` (`skipped[]`) throws a typed `CorpusIntegrityError` (`code: 'INDEX_CORPUS_CORRUPT'`) with an operator hint pointing to `node packages/ingest/run.js --verify-chain --all`. Under `dryRun`, `npm run verify` runs the full corpus check without creating or touching `indexes/`.

### 3. Crash-safe Git + SQLite rewinding via schema v11 `rewind_journal` & `swarm reconcile`

`swarm rewind` bridges two stores that cannot share an atomic transaction: Git `HEAD` (`git reset --hard`) and SQLite `control-plane.db`. If a process dies or hits `SQLITE_BUSY` after Git moves `HEAD` but before Phase 3 updates the database, the working tree and control plane disagree silently.

`v1.29.0` solves this with classic write-ahead intent logging across three layers:

1. **Write-ahead intent before touching Git (`packages/dogfood-swarm/db/schema.js:426-445`):** Schema v11 adds `rewind_journal` (`target_tag`, `target_sha`, `pre_head_sha`, `cwd`, `scoped_runs`, `reason`, `state`). Logging `intent_logged` inside a `BEGIN IMMEDIATE` transaction *before* invoking `git reset --hard` guarantees that SQLite write-lock contention fails cleanly before the working tree is touched.
2. **Deterministic recovery verb (`packages/dogfood-swarm/commands/reconcile.js:1-90`):** `swarm reconcile` previews in dry-run by default and requires both `--apply` and a non-empty `--reason "<text>"` (prefixed `reconcile:` on every emitted state-event row). It executes zero raw SQL status updates—every change routes through `transitionWave` and `transitionAgent` inside one `BEGIN IMMEDIATE` transaction—comparing live Git `HEAD` against `target_sha` (replay `aborted_for_rewind` -> `healed`) and `pre_head_sha` (mark `aborted` without touching active waves), or flagging `manual_inspection_required` when `HEAD` matches neither. In the same pass, it transitions overdue `dispatched`/`running` agents to `timed_out` via `classifyTimeouts` so `swarm redrive` unblocks cleanly without touching completed agent receipts.
3. **Non-destructive pre-flight lock probe (`packages/dogfood-swarm/commands/doctor.js:809-843`):** `swarm doctor` check `#9` opens `control-plane.db` with `fileMustExist: true` and runs `BEGIN IMMEDIATE; ROLLBACK;` to surface active write-lock contention or orphaned `intent_logged` rows without ever creating or mutating a database.

### 4. Two release-spine catches from live `v1.29.0` verification

| Catch | What happened on `v1.29.0` | Fix applied |
| :--- | :--- | :--- |
| **Lockfile newline parity (`7d5ddcfe`)** | Updating `package-lock.json` on Windows flipped 7,494 line endings relative to `package.json`, tripping the lockfile-drift gate. | Aligned `package-lock.json` LF parity (`7d5ddcfe`), clearing CI run `48672094528` cleanly. |
| **Immutable Releases & `Signed-Releases`** | All `7/7` `@dogfood-lab/*@1.29.0` npm packages shipped with OIDC SLSA provenance, yet GitHub Release `v1.29.0` had `0` uploaded attested assets (`isImmutable: false`), leaving Scorecard `Signed-Releases: -1` (`7.1/10`). | Enabled `PUT /repos/dogfood-lab/testing-os/immutable-releases` and upgraded `.github/workflows/release.yml` to pack tarballs + `SHA256SUMS`, attest via SHA-pinned `actions/attest-build-provenance`, and seal via atomic `--draft` -> `upload --clobber` -> `--draft=false`. |

## Caveats

- **Scorecard `Signed-Releases` updates on the next tagged release:** Enabling Immutable Releases and merging atomic draft-publish prepares `dogfood-lab/testing-os` for `v1.29.1+` / `v1.30.0+`; already-published `v1.29.0` remains non-immutable retroactively.
- **Third-party dependency vulnerabilities still cap Scorecard:** Live Scorecard (`7.1/10`) also reflects `Vulnerabilities: 0` (`82` reported transitive advisories across workspace/site tooling) and `Pinned-Dependencies: 5`, which are tracked separately from the release-signing fix.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-11-testing-os-v129-fail-closed-gates-and-swarm-reconcile.md`.
- `dogfood-lab/testing-os`: [`v1.29.0`](https://github.com/dogfood-lab/testing-os/releases/tag/v1.29.0) (`77da81e9` -> `8ec57647` -> `7d5ddcfe`, CI run `48672094528`, Release run `48670056497`, Pages run `48669990550`, `0` open CodeQL alerts on `main`, `7/7` `@dogfood-lab/*@1.29.0` npm OIDC + SLSA provenance, `ghcr.io/dogfood-lab/atlas:1.29.0`).
- OpenSSF Scorecard: [`api.scorecard.dev` (`7.1/10`, `CI-Tests: 10`, `7d5ddcfe`)](https://api.scorecard.dev/projects/github.com/dogfood-lab/testing-os) · Live Handbook: [`dogfood-lab.github.io/testing-os/handbook/`](https://dogfood-lab.github.io/testing-os/handbook/).
