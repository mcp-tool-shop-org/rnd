---
id: 2026-12-03-dogfood-swarm-v2-three-campaign-empirical-readout
title: "Dogfood swarm control plane v2: empirical readout across three shipped campaigns"
date: 2026-12-03
kind: finding
relevance: act
fields: [testing, tooling, architecture]
tags: [dogfood-swarm, testing-os, escape-the-valley, merchant-league, full-treatment, release-engineering]
---

## Summary

Between `2026-12-02` and `2026-12-03`, the studio refactored `dogfood-lab/testing-os` (`v1.27.0`) to a single-swarm
`Carbon` / `Hydrogen` / `Neon` protocol — permanently retiring local/cloud Ollama jury waves, enforcing real-entrypoint
`swarm verify`, and promoting every swarm through mandatory **Phase 10 Full Treatment + Release** (`test -> treatment ->
complete`). Three consecutive end-to-end campaigns across TypeScript, Python, and Rust repositories (`testing-os`
`v1.27.0`, `escape-the-valley` `v1.3.5`, and `merchant-league` `v0.5.0`) closed cleanly at `Status: complete` with `366`
total findings/features resolved, `0` open findings, `0` ownership violations, and `100%` passing `publisher check` and
re-fetched tarball leak scans — producing the first three terminal `complete` runs in `control-plane.db` history.

## Key points

- **Control-plane v2 changes (`dogfood-lab/testing-os` PRs `#204`–`#206`, `v1.27.0` `8659c431`).**
  - Added hard native SQLite ABI check in `doctor.js`, permanent `CLI_CLOUD_JURY_FORBIDDEN` refusal for `:cloud` /
    `*-cloud` / `ollama.com` jury paths, isolated `SWARM_WORKTREE_ROOT` + workspace `dist/` provisioning, domain-scoped
    `priorContext`, and fixed `lib/advance.js` so `test -> treatment -> complete` advances cleanly over `runs.status`
    without requiring a dummy dispatch wave.
  - Separated concerns cleanly via an atomic cursor-backed file bus (`swarm-bus`) between the Studio Orchestrator and a
    dedicated Swarm Coordinator running one active swarm at a time.
- **Three shipped campaigns compared (`[rig]`).**
  - **Campaign #1 — `dogfood-lab/testing-os` `v1.27.0` (`8659c431`, `swarm-1796212026-e27c` `complete`):** `13` waves,
    `78` findings/features fixed, `502` AST-verified `@pins`, **`256/256` grandfathered pins drained to `0`**, `5,971`
    tests passing, all `7` `@dogfood-lab/*@1.27.0` npm packages via OIDC + `ghcr.io/dogfood-lab/atlas:1.27.0` + Pages
    `HTTP 200`.
  - **Campaign #2 — `mcp-tool-shop-org/escape-the-valley` `v1.3.5` (`4600906d`, `swarm-1796242214-c864` `complete`):**
    `23` waves, `145` findings fixed (`1,194 -> 1,263` tests, 200-seed RNG hash oracle bit-identical), OIDC npm + PyPI +
    3-platform PyInstaller binaries (`ubuntu:22.04` `GLIBC <= 2.35` smoke-tested on `22.04` and `24.04` + `darwin-arm64`
    + `win-x64.exe`) + Pages `HTTP 200`.
  - **Campaign #3 — `mcp-tool-shop-org/merchant-league` `v0.5.0` (`8f01cd8d`, `swarm-1796265982-25c2` `complete`):**
    `25` waves, `143` items resolved (`134` Stages A–D + `9` features, `998` workspace tests + `17` doc-tests, `>= 92%`
    line / `90.85%` patch coverage, `0` `vendor/` edits), Pages `HTTP 200`, source-only `v0.5.0` release.
- **Recurring release-boundary lessons baked into studio procedure.**
  1. **Stale local `site/node_modules` masks Starlight lockfile breaks:** `escape-the-valley` PR `#109` passed local
     `npm run build` against stale `site/node_modules`, then failed GitHub Pages (`47008210762`) on Starlight `v0.39`'s
     `autogenerate` sidebar schema (fixed in PR `#110`). Coordinator verification now always runs
     `npm --prefix site ci --ignore-scripts && npm --prefix site run build`.
  2. **Alphabetical fast-forward `README.*.md` mtime drift:** `git merge --ff-only` writes `README.es..ja.md` 1–2 ms
     before `README.md`, tripping `publisher check`'s `TRANSLATIONS_STALE` check even when committed together; touching
     `README.*.md` after a clean fast-forward resolves the false positive once translations were verified fresh in PR.
  3. **Live upstream advisories catch stale lockfiles mid-release:** CI caught yanked `pin-project-lite 0.2.17` on
     `merchant-league#147` and `ws GHSA-37g9-w4hg-h9qr` on `mcp-arcade-cabinets#21`, reinforcing running `cargo audit`
     and `pnpm audit --audit-level=high` before opening release PRs.

## Studio relevance

`act`: sets the studio baseline for Campaign #4 (`mcp-tool-shop-org/mcp-arcade-cabinets` `v0.14.0`, now in flight) and
every subsequent repository swarm.

## Claims

- [verified] [c-be3a6250] Three consecutive `Carbon`/`Hydrogen`/`Neon` dogfood swarm + Phase 10 Full Treatment campaigns
  (`testing-os` `v1.27.0`, `escape-the-valley` `v1.3.5`, `merchant-league` `v0.5.0`) resolved `366` total items
  (`78 + 145 + 143`) with `0` open findings, `0` ownership violations, `0` local/cloud LLM jury waves, `READY 0 blocks`
  on `publisher check`, clean re-fetched tag tarballs, and terminal `complete` status in `control-plane.db`. (via:
  `testing-os` `8659c431`, `escape-the-valley` `4600906d`, `merchant-league` `8f01cd8d`, and `Publisher` treatment
  receipts, 2026-12-02 to 2026-12-03)
- [verified] [c-dbe4598a] Running `npm --prefix site ci --ignore-scripts && npm --prefix site run build` locally catches Starlight
  lockfile schema drifts (such as `v0.39` `autogenerate` sidebar groups that failed `escape-the-valley` Pages run
  `47008210762`) before merge. (via: `mcp-tool-shop-org/escape-the-valley` PR `#110` `4600906d` and `merchant-league`
  PR `#147` `8f01cd8d`, 2026-12-02 to 2026-12-03)

## Sources

- [rig] https://github.com/dogfood-lab/testing-os/releases/tag/v1.27.0 — Control plane v2, `256/256` grandfathered pins drained, and Phase 10 advancement law (`8659c431`, 2026-12-02).
- [rig] https://github.com/mcp-tool-shop-org/escape-the-valley/releases/tag/v1.3.5 — 23-wave swarm, `1,263` tests, 3-platform binaries, and Starlight `v0.39` sidebar fix (`4600906d`, 2026-12-02).
- [rig] https://github.com/mcp-tool-shop-org/merchant-league/releases/tag/v0.5.0 — 25-wave swarm, `998` tests, `90.85%` patch coverage (`8f01cd8d`, 2026-12-03).
