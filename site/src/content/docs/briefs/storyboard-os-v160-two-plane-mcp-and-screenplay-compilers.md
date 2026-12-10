---
title: "Zero-egress browser apps meet stdio MCP: contrastive patches and O(N) screenplay compilers"
description: "How Storyboard OS v1.6.0 added AI agent MCP collaboration without relaxing connect-src 'none', handled hybrid cycle graphs with Tarjan SCC, and built ReDoS-safe Fountain/.fdx compilers across 10 npm packages."
date: 2026-12-10
status: confirmed
shelf: shipped in storyboard-os v1.6.0
---

## The question

Most browser authoring tools that add AI agent collaboration spin up a localhost HTTP/WebSocket bridge—immediately punching holes in `connect-src 'none'` and introducing CORS, CSRF, and origin-spoofing surfaces.

In `storyboard-os v1.6.0` (`eae58b6`, 11 PRs `#80–#90`, `$0.00` cloud spend), we tested a stricter design: can a `4`-vertical browser studio (`107` built Astro 7 pages, `33` strict `connect-src 'none'` `.astro` templates) collaborate with an official MCP server (`io.github.mcp-tool-shop-org/storyboard-os@1.6.0`) while keeping the browser **100% offline** and giving the MCP server **zero pack-mutating tools**?

## What we found

### 1. Two-plane zero-egress collaboration + Contrastive Patch Proposals

Instead of connecting the browser directly to an agent server, `v1.6.0` splits work cleanly across two planes:

- **Local filesystem plane (`@storyboard-os/sidecar` + stdio-only `@storyboard-os/mcp`):** Confined by `WorkspaceSandbox` (`fs.realpath` blocking path traversal, symlinks, `.git/`, `.env*`, `node_modules/`, and files `> 10 MiB`), with `openWorldHint: false` and **zero `apply_patch` or pack-mutating tool in code**. Agents inspect projects and emit `.storyboard-patch.json` **Contrastive Patch Proposals** (`2..4` distinct variants with explicit rationales and trade-offs).
- **Zero-egress browser plane (`@storyboard-os/storage` + `PatchReviewDrawer`):** Rejects direct patch imports as Project Packs (`PATCH_PROPOSAL_REQUIRES_REVIEW`), dry-runs proposals with `basePackDigest` staleness detection (plus Cinematic `targetStoryboardId` checks), shows Variant A/B/C/D side-by-side, and commits the chosen variant in **one `useProjectHistory` step** so a single `Ctrl+Z` reverts cleanly.

Wiring the progressive Chromium File System Access API (`showOpenFilePicker` / `showSaveFilePicker`) exposed two browser-spec traps worth noting for any local-file web app (`PR #89`, `fsaBridge.ts`):

1. **Multi-dot `accept` suffixes throw `TypeError` in Chromium:** Passing `.storyboard.json` or `.storyboard-patch.json` in `types[].accept` fails; callers must normalize `accept` to single-dot `.json` while preserving the multi-dot name in `suggestedName`.
2. **Cancel vs. unsupported discrimination:** User dismissal throws `AbortError`. Catching all errors generically caused pressing Cancel in the native picker to immediately pop a fallback `<input type="file">` dialog until `AbortError` was handled separately.

### 2. Pre-Launch Forward Projection + Tarjan SCC for hybrid cycle graphs

Marketing campaign boards have an awkward graph property: **post-launch `measurement -> follow_up` loops are intentional**, whereas **pre-launch dependency cycles are deadlocks**. Filtering edges through a Pre-Launch Forward Projection before running `O(V+E)` Tarjan Strongly Connected Components (`findStronglyConnectedComponents`, `MARKETING_DEPENDENCY_CYCLE`) cleanly rejects broken launch cycles while preserving closed post-launch feedback loops—verified under `fast-check` fuzzing (`criticalPath.fuzz.test.ts`).

### 3. Post-C4 compiler seawalls: `O(N)` Fountain 1.1 & XML 1.0 `.fdx`

Adding a fourth vertical (`@storyboard-os/screenplay-domain` + `apps/screenplay-storyboard`, `38` built pages, isolated IndexedDB `screenplay-sb`) introduced two real-world export targets behind a strict `gateScreenplayHandoff` boundary (rejecting Project Packs and patch proposals with `COMPILE_WRONG_ARTIFACT_KIND`):

- **Fountain 1.1 (`compileScreenplayToFountain`):** Escaping delimiters (`/*`, `*/`, `[[`, `]]`) across adversarial consecutive runs (`[[[`, `/*/*/`) required a single-pass `O(N)` character scanner rather than backtracking regexes, staying CodeQL ReDoS-clean.
- **Final Draft XML v5 (`compileScreenplayToFdx`):** Strips XML 1.0 illegal control characters and unpaired UTF-16 surrogates and emits zero `<!DOCTYPE>` declarations.

### 4. End-to-end 10-package OIDC + Official MCP Registry + `polyglot-mcp` parser catches

- **Automated topological publish (`publish.yml` run `48557457430`):** Published all `10/10` `@storyboard-os/*@1.6.0` packages via npm OIDC + SLSA v1 provenance, polled npm propagation before publishing `io.github.mcp-tool-shop-org/storyboard-os@1.6.0` via SHA256-pinned `mcp-publisher v1.8.23`, and sealed an **Immutable GitHub Release** (`isImmutable: true`) with CycloneDX SBOM (`storyboard-os.cdx.json`, `4,077` B). Independent `homepath-check.py` scans across the three newly published npm tarballs returned `HOMEPATH CLEAN`.
- **Three `polyglot-mcp` Markdown-splitter traps observed during 7-language README sync (`translategemma:27b-16k`):**
  1. Escaped pipes `\|` inside inline backticks in Markdown table rows split on `|` *before* code-span protection (`lost-span` failure in `ja`/`zh`).
  2. Inline `<meta http-equiv="Content-Security-Policy" ... connect-src 'none'; ...>` tags had their outer HTML stripped and the inner CSP directives flagged as untranslated English across `es`/`fr`/`it`/`pt`.
  3. Packing `4` inline code spans inside a single short table cell triggered placeholder drops in `ja`/`zh`. Rewriting those six lines cleared all 7 locales cleanly and gives us exact regression test cases for `polyglot-mcp`.

## Caveats

- **Scorecard lag:** `api.scorecard.dev` still reflects the last scheduled scan (`8.1` Grade B at `6bc6a33`, `Signed-Releases: 0` on `v1.3.0`); the new `v1.6.0` Immutable Release + CycloneDX SBOM will score on the next Scorecard run.
- **Zero-egress boundary tradeoff:** Because the browser never opens a localhost socket, users round-trip `.storyboard.json` and `.storyboard-patch.json` files through the native file picker (progressive FSA on Chromium, standard download/upload fallback elsewhere).

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-storyboard-os-v160-two-plane-mcp-and-screenplay-compilers.md`.
- `mcp-tool-shop-org/storyboard-os`: [`v1.6.0` Immutable Release](https://github.com/mcp-tool-shop-org/storyboard-os/releases/tag/v1.6.0) (`eae58b6`, PRs `#80–#90`, `1,580` tests across `95` files, `15/15` coverage-enforced workspaces, `20` Atlas boundaries, `0` CodeQL alerts).
- Official MCP Registry & Handbook: [`io.github.mcp-tool-shop-org/storyboard-os@1.6.0`](https://registry.modelcontextprotocol.io/v0/servers?search=storyboard-os) · [`/handbook/sidecar-and-mcp/`](https://mcp-tool-shop-org.github.io/storyboard-os/handbook/sidecar-and-mcp/) · [`/handbook/screenplay-storyboard/`](https://mcp-tool-shop-org.github.io/storyboard-os/handbook/screenplay-storyboard/).
- OpenSSF: Best Practices [`#17826` (`278%` Silver)](https://www.bestpractices.dev/projects/17826) · Scorecard [`8.1` Grade B](https://api.scorecard.dev/projects/github.com/mcp-tool-shop-org/storyboard-os).
