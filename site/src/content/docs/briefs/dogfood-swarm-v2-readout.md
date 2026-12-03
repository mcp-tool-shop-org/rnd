---
title: "Dogfood swarm control plane v2: three end-to-end campaigns across TypeScript, Python, and Rust"
description: "What happened when we retired LLM jury waves, enforced real-entrypoint verification, and made Phase 10 full treatment mandatory across testing-os, escape-the-valley, and merchant-league."
date: 2026-12-03
status: measured
shelf: not yet (operational protocol live in dogfood-lab/testing-os v1.27.0)
---

## The question

Earlier dogfood swarms spent substantial wall time on multi-model Ollama/cloud jury waves and frequently halted at Phase 9 (`test`) before docs, translations, Pages, or release checks ran. After refactoring `dogfood-lab/testing-os` (`v1.27.0`) to a single-swarm `Carbon` / `Hydrogen` / `Neon` protocol with `CLI_CLOUD_JURY_FORBIDDEN`, serial `swarm verify`, and mandatory Phase 10 advancement (`test -> treatment -> complete`), how did the simplified control plane perform across three different language ecosystems?

## What we found

- **Three consecutive campaigns reached terminal `complete` (`366` items fixed, `0` open, `0` ownership violations):**
  - **`dogfood-lab/testing-os` `v1.27.0` (`8659c431`, TypeScript):** `13` waves, `78` items fixed, `502` AST-verified `@pins`, **`256/256` grandfathered pins drained to `0`**, `5,971` tests passing, all `7` `@dogfood-lab/*@1.27.0` npm packages via OIDC + `ghcr.io/dogfood-lab/atlas:1.27.0` + Pages `HTTP 200`.
  - **`mcp-tool-shop-org/escape-the-valley` `v1.3.5` (`4600906d`, Python):** `23` waves, `145` items fixed (`1,194 -> 1,263` tests, 200-seed RNG hash oracle bit-identical), OIDC npm + PyPI + `ubuntu:22.04` `GLIBC <= 2.35` / macOS / Windows PyInstaller binaries + Pages `HTTP 200`.
  - **`mcp-tool-shop-org/merchant-league` `v0.5.0` (`8f01cd8d`, Rust):** `25` waves, `143` items resolved (`998` tests + `17` doc-tests, `>= 92%` line / `90.85%` patch coverage, `0` `vendor/` edits) + Pages `HTTP 200`.
- **Three real release-boundary bugs surfaced and were permanently fixed in workflow discipline:**
  1. Running `npm --prefix site ci --ignore-scripts && npm --prefix site run build` (not bare `npm run build` over stale `node_modules`) prevents lockfile-driven Starlight schema breaks like `escape-the-valley` Pages run `47008210762`.
  2. Touching `README.*.md` mtimes after `git merge --ff-only` avoids 1–2 ms alphabetical-checkout false positives in `publisher check` when translations were already committed fresh.
  3. Running `cargo audit` / `pnpm audit --audit-level=high` immediately before PR creation catches newly published upstream advisories (`pin-project-lite 0.2.17`, `ws GHSA-37g9-w4hg-h9qr`) on the first pass.

## Caveats

- **Observational before/after across three different repos:** there was no paired A/B rerun of the same commit under the retired jury protocol; gains reflect reduced operational failure modes and three clean terminal `complete` releases rather than controlled bug-detection recall deltas.

## Receipts

`mcp-tool-shop-org/rnd`:
- `entries/2026/2026-12-03-dogfood-swarm-v2-three-campaign-empirical-readout.md`

Target releases:
- `dogfood-lab/testing-os` `v1.27.0` (`8659c431`), `mcp-tool-shop-org/escape-the-valley` `v1.3.5` (`4600906d`), `mcp-tool-shop-org/merchant-league` `v0.5.0` (`8f01cd8d`).
