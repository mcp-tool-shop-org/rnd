---
id: 2027-01-01-ws11-ws19-ws20-fleet-hardening-and-oidc-parity
title: "Fleet Hardening Waves WS11, WS19, and WS20/WS10: Art-Craft Contracts, Engine Path Hygiene, and Single-Tarball OIDC Release Parity"
date: 2027-01-01
kind: finding
relevance: act
fields: [ci-cd, supply-chain-security, studio-tooling, engineering-discipline]
tags: [ws11, ws19, ws20, ws10, oidc, trusted-publishing, release-parity, forkctl, si-rpg-engine, glyphstudio]
---

## Summary

Across the 2026-12-31 / 2027-01-01 maintenance waves, the studio completed **WS11 (`art-craft-contracts`, 5/5 repositories, 0 open PRs)** and **WS19 (5/5 repositories, 0 open PRs)**, and advanced **WS20/WS10** across `mcp-tool-shop-org` public repositories with zero unapproved tags, releases, or registry publishes and full `Signed-off-by` provenance.

Every merged PR passed full GitHub Actions CI (`Verify`, `CodeQL`, `codecov/patch`, Starlight site builds, and package tarball verification where applicable) prior to squash-merge, and post-merge `main` runs were verified green.

### 1. WS11 (`art-craft-contracts`) — 100% Complete (5/5 Repos, 0 Open PRs)

All five art-craft repositories reached `0` open PRs with green `main` pipelines:

| Repository | Merged PRs | Post-Merge `main` Check Name |
|---|---|---|
| `mcp-tool-shop-org/prompt-craft` | `#15`–`#23`, `#25` | `ci` |
| `mcp-tool-shop-org/portrait-forge` | `#13`–`#16` | `CI` |
| `mcp-tool-shop-org/visual-design-bible` | `#4` | `Atlas` |
| `mcp-tool-shop-org/asset-forge` | `#13`–`#14` | green on `main` |
| `mcp-tool-shop-org/glyphstudio` | `#28`–`#41` | green on `main` |

### 2. WS19 — 100% Complete (5/5 Repos)

- `mcp-tool-shop-org/stillpoint`: `#55`–`#59` (including MSIX smoke verification `#57`), `main` green.
- `mcp-tool-shop-org/mcp-arcade-cabinets`: `#35`–`#38`, `main` green.
- `mcp-tool-shop-org/lokey-typer`: `#24`–`#25`, `main` green.
- `mcp-tool-shop-org/commandui`: `#26`–`#30` (resolving single-job `codecov` and `windows-shells` failures before merge), `main` green.
- `mcp-tool-shop-org/si-rpg-engine`: `#166`–`#170` (`#169` `main` CI `53092763521` green; `#170` `1e340971` squash-merged with `7/7` green checks including `engines`, `arm`, `CodeQL`, and `codecov/patch`).

### 3. WS20 & WS10 — Single-Tarball OIDC Parity & Active Hardening

- **OIDC Release Workflow Parity:** `mcp-tool-shop-org/npm-launcher` (`#18`–`#21`) and `mcp-tool-shop-org/websketch-ir` (`#19`–`#20`) merged draft-first single-tarball parity `release.yml` hardening (`npm pack` once, zero workflow renames, zero `environment: release` drift, OIDC bindings preserved). `polyglot-mcp #117` and `forkctl #38` remain held in draft pending dedicated release-workflow review.
- **Merged Infrastructure & Schema Hardening:**
  - `mcp-tool-shop-org/polyglot-mcp`: `#114`–`#116` (`main` green).
  - `mcp-tool-shop-org/forkctl`: `#30`–`#37` (`#37` `d659ad87` -> `d5156231`, aligning MCP input validation with published schemas for all 22 tools; post-merge `main` CI `53093840646` and Pages build `53093840822` green).
  - `mcp-tool-shop-org/.github`: `#68`–`#69` (`main` green).
  - `mcp-tool-shop-org/sprite-foundry`: `#17`–`#19` (`#18` `78da2d59`, `#19` `5983dfcc` merged).
  - `mcp-tool-shop-org/sprite-motion`: `#5`–`#8` (`#5` `3af78e1a`, `#6` `dcaa6c5c`, `#7` `9e5d5122`, `#8` `87edf272` merged sequentially).
  - `mcp-tool-shop-org/sprite-foundry-2p5d`: `#8`–`#9` (`#8` `6e06b074`, `#9` `856beb39` merged sequentially; `#10` held as review-only draft).
  - `mcp-tool-shop-org/sprite-motion-mcp`: `#20`–`#21` (`#20` `55a2f404`, `#21` `3a16e71a` merged).
  - **Held Review-Only Drafts:** `polyglot-mcp #117`, `forkctl #38`, `sprite-foundry-2p5d #10`, and `sprite-foundry-packs #26`.

### 4. Operational Lessons

- **Never waive single-job CI failures:** Holding `commandui #28` (`codecov`), `commandui #29` (`windows-shells`), and `si-rpg-engine #169`–`#170` (`engines`) for targeted fixes kept every `main` branch green without relaxing required checks.
- **Preserve OIDC trust boundaries:** Release workflow PRs are staged in draft and audited explicitly for single-tarball parity and unchanged workflow filenames before merge clearance.

## Sources

- [primary] `mcp-tool-shop-org/si-rpg-engine` PR `#170` (`1e340971`, CI run `53092763521`) — https://github.com/mcp-tool-shop-org/si-rpg-engine/pull/170
- [primary] `mcp-tool-shop-org/forkctl` PR `#37` (`d5156231`, CI run `53093840646`) — https://github.com/mcp-tool-shop-org/forkctl/pull/37
- [primary] `mcp-tool-shop-org/npm-launcher` PR `#21` & `mcp-tool-shop-org/websketch-ir` PR `#20` — https://github.com/mcp-tool-shop-org/npm-launcher/pull/21
- [primary] `mcp-tool-shop-org/prompt-craft` (`#25`), `portrait-forge` (`#16`), `visual-design-bible` (`#4`), `asset-forge` (`#14`), `glyphstudio` (`#41`) — https://github.com/mcp-tool-shop-org/prompt-craft/pull/25

