---
id: 2026-12-10-storyboard-os-v160-two-plane-mcp-and-screenplay-compilers
title: "Zero-egress browser apps meet stdio MCP: contrastive patch proposals, hybrid cycle graphs, and O(N) screenplay compilers"
date: 2026-12-10
kind: finding
relevance: act
fields: [mcp, security, compilers, graphs, testing, i18n]
tags: [storyboard-os, mcp-registry, csp, file-system-access, tarjan-scc, fountain, fdx, polyglot-mcp, openssf]
---

## Summary

In `mcp-tool-shop-org/storyboard-os` `v1.6.0` (`eae58b6`, 11 PRs `#80–#90`, `$0.00` cloud spend), the studio scaled the monorepo from `7` to **`10` OIDC-published npm packages** (`+3`: `@storyboard-os/screenplay-domain`, `@storyboard-os/sidecar`, `@storyboard-os/mcp`), from `3` to **`4` Astro 7 vertical apps** (`107` built HTML pages, `33` strict `connect-src 'none'` `.astro` templates), **`1,580` tests across `95` files** (`15/15` workspaces passing enforced `>= 90%` statement / `>= 80%` branch V8 gates), `20` `@dogfood-lab/atlas` boundaries, an **Immutable GitHub Release** with CycloneDX SBOM (`storyboard-os.cdx.json`), and a live Official MCP Registry listing (`io.github.mcp-tool-shop-org/storyboard-os@1.6.0`). Four concrete architectural findings carry directly across other local-first browser + agent tools: a two-plane zero-egress collaboration seam with zero pack-mutating MCP tools, two real Chromium File System Access API pitfalls, Forward-Projection + Tarjan SCC hybrid cycle checking, `O(N)` Fountain/Final Draft compiler seawalls, plus three repeatable `polyglot-mcp` Markdown-splitter edge cases.

## Key points

- **Two-plane zero-egress collaboration without a localhost bridge (`PRs #87–#89`).**
  - Every browser app in `storyboard-os` retains `<meta http-equiv="Content-Security-Policy" ... connect-src 'none'>` across all `33` `.astro` templates—eliminating localhost bridge servers, CORS/CSRF surfaces, and browser telemetry entirely.
  - AI agents work on the local filesystem plane via zero-dep `@storyboard-os/sidecar` (`WorkspaceSandbox` using `fs.realpath` confinement blocking traversal, symlinks, `.git/`, `.env*`, `node_modules/`, and `> 10 MiB` files) and stdio-only `@storyboard-os/mcp` (`@modelcontextprotocol/server@2.5.0`, `openWorldHint: false`). Crucially, **`@storyboard-os/mcp` ships zero pack-mutating tools in code**: instead, agents emit `.storyboard-patch.json` **Contrastive Patch Proposals** (`2..4` distinct variants with rationales and trade-offs), which the browser's `PatchReviewDrawer` dry-runs with `basePackDigest` staleness checks and commits in a single `Ctrl+Z`-reversible `useProjectHistory` step.
  - **Two Chromium File System Access API catches fixed in PR `#89` (`fsaBridge.ts`):**
    1. Chromium's `showOpenFilePicker` / `showSaveFilePicker` throws `TypeError` on multi-dot `accept` extensions (`.storyboard.json`, `.storyboard-patch.json`); callers must normalize `accept` to single-dot `.json` while keeping the multi-dot suffix in `suggestedName`.
    2. User cancellation (`AbortError`) must be explicitly discriminated from FSA-unsupported so pressing Cancel in the native OS picker never immediately triggers a fallback `<input type="file">` dialog.

- **Pre-Launch Forward Projection + `O(V+E)` Tarjan SCC for hybrid cycle graphs (`PRs #80`, `#82`).**
  - Marketing campaign boards legitimately include closed post-launch `measurement -> follow_up` feedback loops while forbidding pre-launch dependency deadlocks. Running a Forward Projection filter over pre-launch edges before `findStronglyConnectedComponents` (Tarjan SCC, `MARKETING_DEPENDENCY_CYCLE`) cleanly rejects broken launch deadlocks without breaking valid closed post-launch loops, verified via `fast-check` fuzzing (`criticalPath.fuzz.test.ts`).

- **Post-C4 screenplay compiler seawalls: `O(N)` Fountain 1.1 & XML 1.0 `.fdx` (`PRs #84–#86`).**
  - Both compilers sit behind `gateScreenplayHandoff`, rejecting `.storyboard.json` Project Packs and `.storyboard-patch.json` proposals with `COMPILE_WRONG_ARTIFACT_KIND`.
  - Escaping Fountain 1.1 delimiters (`/*`, `*/`, `[[`, `]]`) on adversarial consecutive runs (`[[[`, `/*/*/`) without polynomial regex backtracking required a single-pass `O(N)` scanner (CodeQL ReDoS-clean); Final Draft v5 `.fdx` strips XML 1.0 illegal control characters and unpaired UTF-16 surrogates and emits zero `<!DOCTYPE>`.

- **10-package OIDC + Official MCP Registry + Immutable Release automation (`PR #90`).**
  - `.github/workflows/publish.yml` (run `48557457430`) published all `10/10` `@storyboard-os/*@1.6.0` packages in topological order via npm OIDC + SLSA v1 provenance, polled npm propagation until `@storyboard-os/mcp@1.6.0` was live, published `io.github.mcp-tool-shop-org/storyboard-os@1.6.0` (`status: active`, `isLatest: true`) via SHA256-pinned `mcp-publisher v1.8.23`, and sealed an Immutable GitHub Release (`isImmutable: true`) with `storyboard-os.cdx.json` (`sha256:c0646216…`). Independent `homepath-check.py` across the three newly published npm tarballs returned `HOMEPATH CLEAN`.

- **Operational `polyglot-mcp` Markdown-splitter findings (for `polyglot-mcp` backlog).**
  - Syncing 7 README translations via local `translategemma:27b-16k` hit three reproducible parser traps: (a) escaped pipes `\|` inside backticks in Markdown table cells split on `|` before code-span protection (`lost-span` in `ja`/`zh`); (b) inline `<meta http-equiv="Content-Security-Policy" ...>` tags had their outer tag stripped and inner CSP directives flagged as untranslated English across `es`/`fr`/`it`/`pt`; and (c) packing `4` inline code spans into one short table cell dropped placeholders in `ja`/`zh`. Rewriting those six lines cleared all 7 locales cleanly.

## Studio relevance

`act`: Reuse the two-plane zero-egress + Contrastive Patch Proposal pattern whenever browser authoring apps must stay `connect-src 'none'` while collaborating with MCP agents; normalize Chromium FSA `accept` lists to single-dot extensions and separate `AbortError` from unsupported; prefer single-pass `O(N)` scanners over backtracking regexes in format compilers; and track the `polyglot-mcp` table-pipe / `<meta>` CSP parser edge cases for the next `polyglot-mcp` maintenance pass.

## Claims

- [verified] [c-9d4e2a17] `mcp-tool-shop-org/storyboard-os` `v1.6.0` (`eae58b6`, PRs `#80–#90`) shipped `10/10` `@storyboard-os/*@1.6.0` npm packages via OIDC + SLSA v1 provenance, an Immutable GitHub Release (`isImmutable: true`) with CycloneDX SBOM (`storyboard-os.cdx.json`, `4,077` B, `sha256:c0646216bf7754ac0afb28a197bd9c8ad28cf4b036a5279534f26d0e14d21817`), Official MCP Registry entry `io.github.mcp-tool-shop-org/storyboard-os@1.6.0` (`status: active`, `isLatest: true`), `1,580` tests across `95` files (`15/15` workspaces), `107` built Astro 7 app pages (`33` strict `connect-src 'none'` templates), `20` Atlas boundaries, OpenSSF Best Practices `#17826` Silver (`278%`), and `HOMEPATH CLEAN` across the three newly published npm tarballs. (via: live GitHub Release `v1.6.0`, `registry.modelcontextprotocol.io`, `registry.npmjs.org`, `bestpractices.dev/projects/17826.json`, and `homepath-check.py`, 2026-12-10)
- [verified] [c-5c1b8f42] Enforcing zero pack-mutating tools in `@storyboard-os/mcp` (emitting `.storyboard-patch.json` Contrastive Patch Proposals reviewed in-browser with `basePackDigest` staleness checks and single-step `Ctrl+Z` commit) preserves strict `connect-src 'none'` CSP across all `4` Astro 7 vertical apps while avoiding localhost bridge CORS/CSRF surfaces; Chromium File System Access API pickers required single-dot `.json` `accept` filters and explicit `AbortError` cancel discrimination (`PR #89`). (via: `mcp-tool-shop-org/storyboard-os` PRs `#87–#89` and live GitHub Pages `/handbook/sidecar-and-mcp/`, 2026-12-10)
- [verified] [c-2e7a6b90] Filtering pre-launch edges via Forward Projection prior to `O(V+E)` Tarjan SCC cleanly distinguishes illegal pre-launch deadlocks (`MARKETING_DEPENDENCY_CYCLE`) from valid closed post-launch measurement feedback loops, while a single-pass `O(N)` Fountain 1.1 delimiter escaper and XML 1.0 `.fdx` sanitizer avoid polynomial ReDoS and `<!DOCTYPE>` risks behind `gateScreenplayHandoff`. (via: `mcp-tool-shop-org/storyboard-os` PRs `#80`, `#82`, `#85` and `CodeQL` run `#93`, 2026-12-10)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/storyboard-os/releases/tag/v1.6.0 — Storyboard OS `v1.6.0` Immutable GitHub Release (`eae58b6`, `isImmutable: true`, CycloneDX SBOM `storyboard-os.cdx.json`, 2026-12-10).
- [primary] https://github.com/mcp-tool-shop-org/storyboard-os/compare/v1.5.0...v1.6.0 — Full 11-PR (`#80–#90`) commit diff across Waves 1–4 (`afb5bd44` -> `eae58b67`, 2026-12-10).
- [primary] https://registry.modelcontextprotocol.io/v0/servers?search=storyboard-os — Official MCP Registry live entry `io.github.mcp-tool-shop-org/storyboard-os@1.6.0` (`status: active`, `isLatest: true`, 2026-12-10).
- [primary] https://mcp-tool-shop-org.github.io/storyboard-os/handbook/sidecar-and-mcp/ — Live Starlight handbook documenting the two-plane zero-egress CLI/MCP & Contrastive Patch Proposal architecture (`HTTP 200`, 2026-12-10).
- [primary] https://www.bestpractices.dev/projects/17826.json — OpenSSF Best Practices `#17826` (`278%` Silver: `100%` Passing / `100%` Silver / `78%` Gold, 2026-12-10).
- [primary] https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/storyboard-os — OpenSSF Scorecard (`8.1` Grade B, `Vulnerabilities`/`Pinned-Deps`/`Fuzzing`/`Token-Permissions`/`Packaging`/`Security-Policy`: `10/10`, 2026-12-10).
