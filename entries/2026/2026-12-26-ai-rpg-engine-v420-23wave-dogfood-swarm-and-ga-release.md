---
id: 2026-12-26-ai-rpg-engine-v420-23wave-dogfood-swarm-and-ga-release
title: "AI RPG Engine v4.2.0 GA Release: 23-Wave Dogfood Swarm (709 Findings, 9,379 Tests), Six Architectural Pillars, -87.4% Browser Bundle Split, and Opt-In C2 Combat"
date: 2026-12-26
kind: finding
relevance: act
fields: [game-engines, determinism, simulation, architecture, security, packaging, studio-tooling]
tags: [ai-rpg-engine, world-forge, charter-worlds, godot, combat, hysteresis, dogfood-swarm, releases]
---

## Summary

`mcp-tool-shop-org/ai-rpg-engine` completed its 23-wave, 7-domain `dogfood-swarm` (`swarm-1798242907-3316`) and shipped **`v4.2.0`** (`PR #63`, merged to `main` as `da48e515155feab4c34bef1201823f9ab37f6fea` at `2026-12-26T06:05:27Z`; GitHub Release `v4.2.0` published `2026-12-26T06:07:44Z`; GitHub Pages deploy `run 51906857895` green with `HTTP 200` across `/`, `/handbook/`, `/handbook/67-hue-and-cry/`, and `/pagefind/pagefind.js`; Publisher preflight `READY 0 block(s)`), implementing all nine pre-swarm architectural rulings from [[2026-12-25-ai-rpg-engine-v420-deep-research-and-kimi-consult-rulings]].

**Measured Verification Floor (`swarm-1798242907-3316`):**
- **`709` findings closed** across 23 waves and 7 domains (`0` open CRITICAL, `0` open HIGH).
- **`9,379 / 9,379` Vitest tests passing** across `442` test files (`+130` net new tests over Stage D `9,249`).
- **`95/95` docs-integrity checks** (`69` handbook chapters incl. Ch. 67 *Hue and Cry* + `4` appendices), **`24/24` `shipcheck audit` (`100%`)**, **`32/32` isolated packed-tarball consumer proofs**, **`0` root & `site/` npm audit advisories**, **`0` CodeQL alerts** (`11` regex/prototype-guard alerts remediated), **`0` identity/homepath scan hits**, and headless Godot `4.7` cross-language canonical digest parity **`DIGEST_VECTORS_OK count=31`**.
- **OIDC Registry Status at Archival:** GitHub Release `v4.2.0` is live and OIDC workflow `Release` `run 51907095766` (`Publish npm packages (OIDC)`) was triggered on tag `v4.2.0` (verified `in_progress` at `2026-12-26T06:10Z` with public npm `@ai-rpg-engine/*` at `4.1.1` pending job completion).

**Six Landed Architectural Pillars (`v4.2.0`):**
1. **One-Call JSON ContentPack Runtime Host (`@ai-rpg-engine/modules/host`, `@ai-rpg-engine/content-schema`, `@ai-rpg-engine/cli`):** `bootContentPack(pack, options)` with pre-hydration `manifest.contentHash` verification, `ModuleBootContext` factories & prebuilt escape hatches, `BUILTIN_INTENT_PROFILES` merge, `playerTemplate`/`spawnPoints` session lifting (`extractSessionContent`, `consumedKeys`), disposable per-`Engine` registries (`dispose()`), 4-tier `KeyLedgerEntry[]` + `playable: boolean`, non-deprecated `applyContentPack()`, and unified CLI/sidecar intake (`content-boot.ts`).
2. **Directed Per-Door Movement Gates & Dynamic World Spawns (`@ai-rpg-engine/modules/movement-gate`, `@ai-rpg-engine/modules/world-spawns`, `@ai-rpg-engine/core`, `@ai-rpg-engine/content-schema`):** Hydrates `ZoneState.edgeGates` from `zones[].exits[].condition` and `connections[].condition`, adds `checkEdgeGateSelfLocks`, routes `traversal-core`, `combat-core` (`disengageHandler`), `npc-agency`/`world-tick`, and `followerProfile` through shared `checkZoneEntry`/`getTraversableExits`/`applyZoneMove`, and delivers mid-run conditional entity/item activation (`world.entity.spawned`, `world.item.revealed`, `worldSpawnsChannel`).
3. **Fixed-Point v2 District Dynamics (`@ai-rpg-engine/modules/district-core`):** Opt-in `districtDynamicsVersion: 2` (`q1e6` integer `pressureQ`, `wearQ`, and Schmitt-trigger `dwellRounds` inside `world.modules['district-core']`) closing the `seed 58` 1-point integer drift and mood dead-zone cliff across `zone-state`, `world-tick`, `economy-core`, and `trade-value`/`trade-core`.
4. **Zero Value-Import SCCs, Named Subpaths, Scoped RNG, & Bounded Browser Retention (`@ai-rpg-engine/modules`, `@ai-rpg-engine/core`, `@ai-rpg-engine/pack-registry`):** Eliminated all `packages/modules` value-import strongly connected components (`2 -> 0`), cutting the 4-module Rollup browser bundle by **`-87.4%`** (`1,759.5 KB -> 222.4 KB`), exposing `18` named ESM subpath exports (`@ai-rpg-engine/modules/<subpath>`), adding `WorldStore.rngFor(domain)` and `BROWSER_HOST_RETENTION` (`3,037 B <= 64 KiB` gzipped / `37,794 B <= 512 KiB` raw JSON over `320` rounds), and shipping `@ai-rpg-engine/pack-registry/browser`.
5. **Pure Zero-I/O Headless Simulation & Balance Engine (`@ai-rpg-engine/modules/simulation`, `@ai-rpg-engine/cli`, `@ai-rpg-engine/ollama`):** Deterministic batch simulation, parameter sweeps, balance analysis, and baseline-vs-candidate regression comparison exposed via `ai-rpg-engine simulate|analyze|compare` and wired into `@ai-rpg-engine/ollama` with explicit simulation vs. synthetic provenance tagging — keeping the 32-package OIDC publishing boundary intact.
6. **Single-Slice Opt-In `C2` Combat Timeline, Telegraph Interrupts, & Shield/Break (`@ai-rpg-engine/modules/combat-timeline`, `terminal-ui`, `soundpack-core`, `presentation`, `audio-director`, `sidecar`):** Opt-in `CombatStackConfig.c2` (`q1e6` `previewCombatTimeline`, `TelegraphedIntent` countdown + tag-lock interrupts, `shield`/`Break` stun & recovery; `5` new `combat.*` events bringing `ENGINE_EVENT_TYPES` to `173`) projected across `terminal-ui` HUD chips, `soundpack-core` (`26` core entries), `presentation`, `audio-director` (`mergeTimingZeroDuck`), and `sidecar` (`capabilities.combatTimeline` + GDScript `sidecar_client.gd`).

## Key points

- **Breaking the `packages/modules` SCCs delivered real browser tree-shaking (`-87.4%`):** Dropping value-import SCCs from `2 -> 0` and exposing `18` named ESM subpaths reduced the 4-module Rollup browser bundle from `1,759.5 KB` to `222.4 KB`, paired with `BROWSER_HOST_RETENTION` (`3,037 B` gzipped / `37,794 B` raw over 320 rounds, well inside `charter-worlds`'s `64 KiB` / `512 KiB` snapshot ceilings).
- **Engine-owned `bootContentPack` + shared `movement-gate.ts` close the World Forge -> Engine -> Charter Worlds contract gap:** Downstream producers (`world-forge@5.4.0` `--semantic-policy strict --conformance`) and browser players (`charter-worlds@1.0.0`) now converge on one canonical runtime host, directed per-door `edgeGates`, dynamic `world-spawns`, and `31`-vector Godot `4.7` canonical digest parity.
- **Scale verification held across all 32 workspace packages with zero ceremony bloat:** `709` swarm findings closed with `9,379/9,379` Vitest tests, `32/32` isolated packed-tarball proofs, `0` npm/CodeQL advisories, and pure zero-I/O `simulate|analyze|compare` CLI commands without expanding the OIDC package count.

## Studio relevance

`act`: Align `charter-worlds` (`1.x` lazy RPG chunk) and `world-forge` (`@world-forge/export-ai-rpg`) onto `ai-rpg-engine@4.2.0` (`@ai-rpg-engine/modules/host`, `@ai-rpg-engine/modules/movement-gate`, and named subpaths) once OIDC `Release` `run 51907095766` completes publication across the 32 `@ai-rpg-engine/*` npm packages.

## Claims

- [verified] [c-da48e51a] `mcp-tool-shop-org/ai-rpg-engine` `v4.2.0` (`PR #63`, merge commit `da48e515155feab4c34bef1201823f9ab37f6fea`, GitHub Release `v4.2.0` published `2026-12-26T06:07:44Z`, Pages deploy `run 51906857895` green) closed `709` findings across `23` dogfood-swarm waves (`swarm-1798242907-3316`), passing `9,379/9,379` Vitest tests across `442` files, `95/95` docs-integrity checks (`69` chapters + `4` appendices), `24/24` `shipcheck audit`, `32/32` isolated packed-tarball consumer proofs, `0` root & `site/` npm audit advisories, `0` CodeQL alerts, and headless Godot `4.7` `DIGEST_VECTORS_OK count=31`. (via: GitHub PR #63, Release v4.2.0, Pages run 51906857895, and swarm-1798242907-3316 receipt on mcp-tool-shop-org/ai-rpg-engine, 2026-12-26)
- [verified] [c-da48e51b] In `ai-rpg-engine` `v4.2.0` (`da48e51`), eliminating `packages/modules` value-import SCCs (`2 -> 0`) and exposing `18` named ESM subpaths reduced the 4-module Rollup browser bundle by `-87.4%` (`1,759.5 KB -> 222.4 KB`), `BROWSER_HOST_RETENTION` held 320-round snapshots at `3,037 B` gzipped (`<= 64 KiB`) and `37,794 B` raw JSON (`<= 512 KiB`), and opt-in `CombatStackConfig.c2` added `5` `combat.*` events (`173` total `ENGINE_EVENT_TYPES`). (via: GitHub PR #63 release receipt on mcp-tool-shop-org/ai-rpg-engine at da48e515155feab4c34bef1201823f9ab37f6fea, 2026-12-26)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/ai-rpg-engine/releases/tag/v4.2.0 — `mcp-tool-shop-org/ai-rpg-engine` `v4.2.0` GA GitHub Release (`da48e515155feab4c34bef1201823f9ab37f6fea`, published `2026-12-26T06:07:44Z`).
- [primary] https://github.com/mcp-tool-shop-org/ai-rpg-engine/pull/63 — `mcp-tool-shop-org/ai-rpg-engine` `PR #63` (23-wave dogfood swarm `swarm-1798242907-3316`, `709` closed findings, `9,379/9,379` Vitest, 6 architectural pillars).
- [primary] https://github.com/mcp-tool-shop-org/ai-rpg-engine/actions/runs/51906857895 — GitHub Pages deploy for `v4.2.0` (`69` chapters + `4` appendices + Pagefind).
- [[2026-12-25-ai-rpg-engine-v420-deep-research-and-kimi-consult-rulings]] — Pre-swarm 122-finding source audit and nine consultation rulings fulfilled in `v4.2.0`.
- [[2026-12-26-world-forge-v540-dogfood-swarm-and-seven-package-release]] — Upstream `world-forge@5.4.0` `@world-forge/export-ai-rpg` conformance & `SemanticMappingPolicy` producer aligned with `v4.2.0`.
