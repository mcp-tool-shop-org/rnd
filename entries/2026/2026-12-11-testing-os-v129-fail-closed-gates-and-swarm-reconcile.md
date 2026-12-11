---
id: 2026-12-11-testing-os-v129-fail-closed-gates-and-swarm-reconcile
title: "Fail-closed required scenarios, strict corpus gates, and crash-safe swarm reconcile in testing-os v1.29.0"
date: 2026-12-11
kind: finding
relevance: act
fields: [testing, reliability, security, supply-chain, sqlite, orchestration]
tags: [testing-os, atlas, dogfood-swarm, fail-closed, sqlite, wal, rewind-journal, immutable-releases, lockfile]
---

## Summary

`dogfood-lab/testing-os v1.29.0` (`77da81e9` -> `8ec57647` -> `7d5ddcfe`, shipping `7/7` OIDC-published `@dogfood-lab/*@1.29.0` npm packages with SLSA provenance plus `ghcr.io/dogfood-lab/atlas:1.29.0`) closed four subtle fail-open reliability traps uncovered by the `v1.28.1` technical audit: (1) missing scenario definitions (`404 not_found`) and omitted per-surface `required_scenarios` previously downgraded to warnings instead of rejecting under `enforcement.mode: required`; (2) `rebuildIndexes` silently tolerated corrupt JSON or missing-`run_id` records rather than offering a read-only `--strict` fail-closed corpus gate (`CorpusIntegrityError` / `INDEX_CORPUS_CORRUPT`); (3) a process crash or `SQLITE_BUSY` between `git reset --hard` and SQLite finalization during `swarm rewind` could leave Git `HEAD` and control-plane state split, now closed by a schema-v11 write-ahead `rewind_journal` paired with `swarm reconcile` and `doctor` check `#9`; and (4) cross-OS `package-lock.json` CRLF/LF mismatch (`7d5ddcfe`) and unattested non-immutable GitHub Releases surfaced concrete release-spine hardening lessons now applied directly to `dogfood-lab/testing-os`.

## Key points

- **Closing two silent fail-open gaps in dogfood policy verification (`packages/verify/validators/policy.js:232-336`, `packages/ingest/load-context.js:627-700`).**
  - Previously, `validatePolicy()` checked execution modes and CI requirements for submitted scenarios without verifying that every scenario listed in `surfacePolicy.required_scenarios` actually ran, while `loadScenarios()` turned a `404 not_found` scenario fetch into a soft warning (*"required_steps unenforced"*).
  - Under `v1.29.0`, `enforcement.mode: required` (the default whenever a repo policy exists and is not `exempt` or `warn-only`) now fails closed in both places: missing `required_scenarios` entries raise policy errors, and a `404 not_found` on any policy-required `dogfood/scenarios/<id>.yaml` at the attested commit rejects ingestion instead of silently skipping `required_steps`.

- **Fail-closed read-only corpus integrity gate (`packages/ingest/rebuild-indexes.js:58-77`, `240-245`).**
  - Adding `{ dryRun, strict }` options to `rebuildIndexes` introduced a typed `CorpusIntegrityError` (`code: 'INDEX_CORPUS_CORRUPT'`) that fails closed on any unparseable record JSON (`corrupted[]`) or record lacking `run_id` (`skipped[]`) without mutating `indexes/` during `dryRun`, wired directly into `npm run verify` alongside offline chain-integrity checks (`--verify-chain --all`).

- **Crash-safe Git/SQLite coordination via schema v11 `rewind_journal` + `swarm reconcile` (`packages/dogfood-swarm/db/schema.js:14,426-445`, `commands/reconcile.js:1-90`, `commands/doctor.js:809-843`).**
  - Rewinding a swarm touches two non-transactional stores—Git `HEAD` (`git reset --hard`) and SQLite `control-plane.db`. Schema v11 adds a write-ahead `rewind_journal` table logged inside `BEGIN IMMEDIATE` *before* touching Git so lock contention aborts cleanly before moving `HEAD`.
  - If a crash still occurs mid-rewind, `swarm reconcile` (dry-run by default; requires `--apply` + mandatory `--reason "<text>"` recorded with `reconcile:` prefix; zero raw SQL status updates—every transition routes through `transitionWave` / `transitionAgent` in one `BEGIN IMMEDIATE` transaction) inspects Git `HEAD` against `target_sha` vs `pre_head_sha` to deterministically heal, abort, or flag `manual_inspection_required`, while transitioning overdue `dispatched`/`running` agents via `classifyTimeouts` so `swarm redrive` unblocks cleanly.
  - `swarm doctor` check `#9` (`checkRewindJournalAndLock`) runs a non-destructive `BEGIN IMMEDIATE; ROLLBACK;` write-lock probe and flags any orphaned `intent_logged` rows without creating or mutating the DB.

- **Two release-engineering catches from `v1.29.0` (`7d5ddcfe` & Immutable Releases follow-up).**
  - **Lockfile newline parity (`7d5ddcfe`):** Regenerating `package-lock.json` on Windows flipped 7,494 line endings (`CRLF` vs `LF`) relative to `package.json`, tripping the lockfile-drift gate until newline parity was aligned.
  - **Immutable Releases & `Signed-Releases`:** Although all `7/7` `@dogfood-lab/*@1.29.0` npm packages shipped with OIDC SLSA provenance (`dist.attestations` verified live), `v1.29.0`'s GitHub Release had no uploaded/attested assets (`isImmutable: false`, leaving OpenSSF Scorecard `Signed-Releases: -1` / overall `7.1`). Enabling `PUT /repos/dogfood-lab/testing-os/immutable-releases` and adding tarball packing + SHA-pinned `actions/attest-build-provenance` + atomic draft-publish (`--draft` -> `upload --clobber` -> `--draft=false`) closes that gap for all subsequent tags.

## Studio relevance

`act`: Treat `404` policy/definition lookups and corrupt corpus records as fail-closed errors under `enforcement.mode: required`; use write-ahead intent journals (`BEGIN IMMEDIATE` before external side effects like `git reset --hard`) plus dry-run-by-default `reconcile` verbs wherever SQLite coordinates filesystem or Git state; enforce newline parity on lockfile bumps; and pair GitHub Immutable Releases with atomic draft-publish + `actions/attest-build-provenance` across all `dogfood-lab` and `mcp-tool-shop-org` repos.

## Claims

- [verified] [c-8a4f2d19] `dogfood-lab/testing-os v1.29.0` (`77da81e9`, `8ec57647`, `7d5ddcfe`) closed fail-open policy enforcement in `packages/verify/validators/policy.js:232-336` and `packages/ingest/load-context.js:627-700`, introduced `CorpusIntegrityError` (`INDEX_CORPUS_CORRUPT`) in `packages/ingest/rebuild-indexes.js:58-77`, and added SQLite schema v11 write-ahead `rewind_journal` + `swarm reconcile` + `doctor` check `#9` (`packages/dogfood-swarm/db/schema.js:426-445`, `commands/reconcile.js:1-90`, `commands/doctor.js:809-843`). (via: `dogfood-lab/testing-os` commits `77da81e9` & `7d5ddcfe`, CI run `48672094528`, 2026-12-10/11)
- [verified] [c-5c1e9b73] All seven `@dogfood-lab/*@1.29.0` packages (`schemas`, `verify`, `findings`, `ingest`, `report`, `dogfood-swarm`, `atlas`) published live to npm with OIDC SLSA provenance (`attestations: True`) and matching `dist.shasum` receipts alongside `ghcr.io/dogfood-lab/atlas:1.29.0`, `0` open CodeQL alerts on `main`, and `HTTP 200` GitHub Pages handbook deployment. (via: Release run `48670056497`, live `registry.npmjs.org` queries, and `dogfood-lab.github.io/testing-os/`, 2026-12-11)

## Sources

- [primary] https://github.com/dogfood-lab/testing-os/releases/tag/v1.29.0 — `dogfood-lab/testing-os` `v1.29.0` GitHub Release (Release run `48670056497`, `8ec57647`, verified 2026-12-11).
- [primary] https://github.com/dogfood-lab/testing-os/commit/77da81e9d48912d51f27f26b1b8b72f08afa423d — Fail-closed `required_scenarios`, `404` policy enforcement, strict corpus gate, and schema v11 `rewind_journal` + `swarm reconcile` (`77da81e9`, read 2026-12-11).
- [primary] https://github.com/dogfood-lab/testing-os/commit/7d5ddcfe7b62fdd16d47bcac0e12c9616a0ea11b — Lockfile newline parity fix (`package-lock.json`, CI run `48672094528`, read 2026-12-11).
- [primary] https://api.scorecard.dev/projects/github.com/dogfood-lab/testing-os — Live OpenSSF Scorecard v5 JSON (`7.1/10`, `Signed-Releases: -1`, `CI-Tests: 10`, commit `7d5ddcfe`, checked 2026-12-11).
- [primary] https://dogfood-lab.github.io/testing-os/handbook/ — Live Starlight handbook (`HTTP 200`, pa11y WCAG2AA verified in run `48669990550`, checked 2026-12-11).
