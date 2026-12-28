---
id: 2026-12-26-world-forge-v540-dogfood-swarm-and-seven-package-release
title: "World Forge v5.4.0 Release: 16-Wave Dogfood Swarm (168 Findings), Zero-Dep Wire Envelopes, 4-Tier Semantic Mapping & Conformance, Opt-In Workspace MCP, and 65.9% Editor Chunk Reduction"
date: 2026-12-26
kind: finding
relevance: act
fields: [game-engines, architecture, determinism, security, packaging, accessibility, studio-tooling]
tags: [world-forge, ai-rpg-engine, charter-worlds, mcp, zod, vite, dogfood-swarm, releases]
---

## Summary

`mcp-tool-shop-org/world-forge` shipped **`v5.4.0`** (`PR #112`, merge commit `dd5152ed73cd92056a723b2d668ecb0734dfeed0`, merged `2026-12-26T02:35:53Z`, GitHub Release `v5.4.0` published `2026-12-26T03:03:04Z`, OIDC Release `run 51885516603` green), closing a 10-phase `dogfood-swarm` (`swarm-1798239279-eb2e`, `Promotion ID: 461`, `16` waves, `168` findings resolved) and publishing all `7` `@world-forge/*` packages to npm `@latest` (`5.4.0`) with attached Sigstore provenance (`world-forge-5.4.0.sigstore.json`) and `7` `.tgz` tarballs (`1.13 MB` combined, `identity-scan.py` `RESULT CLEAN`).

This release executes the Waves 1B–4 consultation strategy established in [[2026-12-25-world-forge-fleet-audit-and-charter-worlds-v100-rc2]] across every workspace package:

1. **Zero-Dependency Shared Wire Contracts & Revisioned Operations (`@world-forge/schema@5.4.0`):**
   - Extracted `ProjectBundle` v1 (`.wfproject.json`) and `KitBundleCore` v1 (`.wfkit.json`) wire envelopes (`classifyWorldForgeEnvelope`, `unwrapWorldProjectEnvelope`, `hasWorldProjectEvidence`) out of `@world-forge/editor` with zero UI-store dependencies.
   - Added browser-safe synchronous pure-TypeScript UTF-8 SHA-256 `computeWorldRevision(project)` (`'sha256:<64-hex>'`, zero `node:*` imports), semantic `diffWorldProjects(before, after)`, transactional `applyWorldOperations(project, ops, { expectedRevision, validate })`, and cursor-paginated `getWorldSlice(project, query)`.
2. **Scoped 4-Tier `SemanticMappingPolicy`, Thin Node Conformance Verifier, & Clean `ExportResult.debug` (`@world-forge/export-ai-rpg@5.4.0`):**
   - Implemented 4-tier `SemanticMappingPolicy` (`legacy` default and `strict` fail-closed preset across `7` `SEMANTIC_MAPPING_IDS`, CLI `--semantic-policy`, `--allow-approximation`, `--drop-approximation`).
   - Added `@world-forge/export-ai-rpg/conformance` (`checkContentPackConformance`, CLI `--conformance`) validating against `@ai-rpg-engine/content-schema` (`validateGameContent`, `loadContent`, `computeContentHash` parity, `ALLOWED_PACK_KEYS` cleanliness) without building a duplicate standalone engine host.
   - Moved `profile: 'debug'` metadata off `ContentPack` onto `ExportResult.debug` / `debug.json` and reconciled `docs/c0-alignment/export-table.{md,json}`, documenting downstream `ai-rpg-engine v4.2.0` `@ai-rpg-engine/modules/host` `bootContentPack` and `hazardBlocksEntry` alignment.
3. **Opt-In `--workspace` In-Memory Session MCP & Zod v4 `outputSchema` (`@world-forge/mcp@5.4.0`):**
   - Kept the default `7` stateless read-only tools untouched while adding opt-in `world-forge-mcp --workspace` (`6` bounded in-memory session tools: `open_world`, `get_world_slice`, `apply_world_operations`, `diff_workspace`, `export_workspace`, `close_workspace`; max `16` LRU workspaces, zero disk/subprocess/network I/O).
   - Added Zod v4 `outputSchema` and typed `structuredContent` across all `13` tools, truthful static MCP `annotations`, `maxToolInputElements` input bounds, and `export_world` `responseMode` (`full | files | pack | summary`) + `semanticPolicy`.
4. **`-65.9%` Editor Vite Entry Chunk, Keyboard Authoring, & Multi-Tab Persistence Contract (`@world-forge/editor@5.4.0`):**
   - Lazy-loaded `ModalLayer.tsx` and exporters to cut the main Vite entry chunk by **`65.9%`** (`1,333.79 kB -> 454.87 kB`, `117.52 kB` gzip; all chunks `< 500 kB`, zero Vite chunk warnings).
   - Shipped HTML5 `AssetPanel -> Canvas` drag-and-drop (`application/x-wf-asset`, `Ctrl+Z` undoable), live `ScenePreview` thumbnails, inline `MissingAssetNotice` repair prompts, pointer-free keyboard authoring (`+ New Zone`, `+ New Spawn`, numeric `X`/`Y`/`W`/`H` grid inputs, `@media (prefers-reduced-motion: reduce)`, `Town` `LayerChip`), mounted `LAYOUT_TEMPLATES` / `DIALOGUE_TEMPLATES` / `batchPlaceEntities`, and hardened persistence (`docs/adr/0001-browser-persistence-and-recovery-contract.md`, 3-slot recovery history, cross-tab `wf-autosave` collision detection & takeover, raw-rescue download, `resetWorkspaceForProjectSwitch`).
5. **Cross-Exporter & 2D Renderer Hardening (`@world-forge/export-godot`, `@world-forge/export-unreal`, `@world-forge/renderer-2d` `5.4.0`):**
   - Added automatic `.wfproject.json` `ProjectBundle` CLI unwrapping, `.tres`/`.cfg` control-character escaping, `O_NOFOLLOW`/`lstat` symlink and TOCTOU containment, strict on-disk `Signature.files` verification, expanded v1.2–v1.4 `diffPacks()` coverage, and finite positive coordinate/dimension guards across all `renderer-2d` layers.
6. **Full Verification & Treatment Evidence:**
   - `4,330` Vitest unit tests + `tsc --build --force` + `typecheck:dogfood`, `50/50` Playwright Chromium E2E specs (`1280x720`), `5/5` real-engine `dogfood` smoke suites (`multi-target`, `multi-mode`, `unreal-smoke`, `ai-rpg-smoke` including `Engine.deserialize()`, `godot-smoke`), `shipcheck audit` (`28/28`, `100%`), `atlas@1.29.0` (`17` boundaries, `0` unassigned/overlaps), `14` static Astro/Starlight + Pagefind routes, 8-language READMEs, and `repo-knowledge` sync (`status=active`, `stage=v5.4.0`, `9` docs, `15` notes, `309` facts).

## Key points

- **Shared zero-dep wire contracts eliminate the editor/consumer bundle boundary trap:** Moving `ProjectBundle` v1, `KitBundleCore` v1, pure-TS SHA-256 `computeWorldRevision`, and transactional `applyWorldOperations` into `@world-forge/schema@5.4.0` lets browser editors, stateless/workspace MCP servers, and downstream CLIs (`charter-worlds`, `facet`, `export-godot`, `export-unreal`) share one wire contract without dragging Zustand UI stores or `node:*` imports.
- **Scoped 4-tier `SemanticMappingPolicy` + thin conformance checking protects `ai-rpg-engine` separation of concerns:** `@world-forge/export-ai-rpg@5.4.0` enforces fail-closed `strict` policy and `@ai-rpg-engine/content-schema` conformance (`--conformance`) while cleanly deferring canonical standalone runtime boot (`bootContentPack`) and `hazardBlocksEntry` enforcement to `ai-rpg-engine v4.2.0`.
- **Lazy modal/exporter splitting and bounded in-memory `--workspace` MCP hit production budgets with zero new runtime risk:** The editor entry chunk dropped `65.9%` to `454.87 kB` (`< 500 kB`), all `13` MCP tools carry Zod v4 `outputSchema` and truthful static `annotations`, and `4,330` unit + `50` E2E + `5` real-engine dogfood suites passed ahead of OIDC publication.

## Studio relevance

`act`: Pin downstream World Forge producers and consumers (`charter-worlds`, `facet`, and the upcoming `ai-rpg-engine v4.2.0` dogfood swarm) against `@world-forge/schema@5.4.0` and `@world-forge/export-ai-rpg@5.4.0` (`--semantic-policy strict --conformance`).

## Claims

- [verified] [c-dd5152ea] `mcp-tool-shop-org/world-forge` `v5.4.0` (`PR #112`, commit `dd5152ed73cd92056a723b2d668ecb0734dfeed0`, merged `2026-12-26T02:35:53Z`) closed `168` findings across `16` dogfood-swarm waves (`swarm-1798239279-eb2e`, `Promotion ID: 461`) and published all `7` `@world-forge/*` packages at `5.4.0` (`@latest`) via OIDC Release `run 51885516603` alongside GitHub Release `v5.4.0` (`world-forge-5.4.0.sigstore.json` + `7` `.tgz` tarballs, `1.13 MB` combined). (via: GitHub PR #112, Release v5.4.0, OIDC Release run 51885516603, and live npm registry queries for all 7 @world-forge/* packages, 2026-12-26)
- [verified] [c-45487b0c] `@world-forge/editor@5.4.0` (`dd5152e`) reduced its main Vite entry chunk by `65.9%` (`1,333.79 kB -> 454.87 kB`, `117.52 kB` gzip, all chunks `< 500 kB`), passing `4,330` Vitest tests, `50/50` Playwright Chromium E2E specs, `5/5` real-engine `dogfood` suites, `shipcheck audit` (`28/28`), and `atlas@1.29.0` (`17` boundaries, `0` unassigned/overlaps). (via: GitHub PR #112 verification receipt on mcp-tool-shop-org/world-forge at dd5152ed73cd92056a723b2d668ecb0734dfeed0, 2026-12-26)
- [verified] [c-540mcp13] `@world-forge/schema@5.4.0` ships zero-dependency `ProjectBundle` v1 / `KitBundleCore` v1 envelopes, pure-TypeScript UTF-8 SHA-256 `computeWorldRevision`, `diffWorldProjects`, `applyWorldOperations`, and `getWorldSlice`; `@world-forge/export-ai-rpg@5.4.0` ships 4-tier `SemanticMappingPolicy`, `@world-forge/export-ai-rpg/conformance`, and `ExportResult.debug`; and `@world-forge/mcp@5.4.0` ships `7` stateless tools plus `6` opt-in `--workspace` in-memory LRU session tools (`13` total) with Zod v4 `outputSchema` and `structuredContent`. (via: GitHub PR #112 and published npm tarballs for @world-forge/{schema,export-ai-rpg,mcp}@5.4.0, 2026-12-26)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/world-forge/releases/tag/v5.4.0 — `mcp-tool-shop-org/world-forge` `v5.4.0` GitHub Release (`dd5152ed73cd92056a723b2d668ecb0734dfeed0`, OIDC Release `run 51885516603`, Sigstore bundle + 7 `.tgz` tarballs).
- [primary] https://github.com/mcp-tool-shop-org/world-forge/pull/112 — `mcp-tool-shop-org/world-forge` `PR #112` (10-phase `dogfood-swarm` `swarm-1798239279-eb2e`, `16` waves, `168` findings, `4,330` Vitest + `50/50` Playwright + `5/5` real-engine dogfood verification).
- [primary] https://www.npmjs.com/package/@world-forge/schema — `@world-forge/schema@5.4.0` (`@latest`, `shasum: dac8ee8d5e606dd8cfc9f7618286e4f3d6c907c9`), published alongside `export-ai-rpg`, `export-unreal`, `export-godot`, `mcp`, `renderer-2d`, and `editor` at `5.4.0`.
- [[2026-12-25-world-forge-fleet-audit-and-charter-worlds-v100-rc2]] — Preceding Waves 0–5 World Forge fleet audit and consultation rulings executed in `v5.4.0`.
- [[2026-12-25-ai-rpg-engine-v420-deep-research-and-kimi-consult-rulings]] — Downstream `ai-rpg-engine v4.2.0` `@ai-rpg-engine/modules/host` `bootContentPack` and `hazardBlocksEntry` target aligned with `export-ai-rpg@5.4.0`.
