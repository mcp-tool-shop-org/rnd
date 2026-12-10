---
id: 2026-12-10-openssf-and-runtime-sandbox-hardening-at-org-scale
title: "What 115 OpenSSF Best Practices badges teach—and the six runtime bugs static badges miss"
date: 2026-12-10
kind: finding
relevance: act
fields: [security, supply-chain, openssf, ci-cd, testing]
tags: [openssf, scorecard, best-practices, m8ven, sbom, provenance, fuzzing, charter-worlds]
---

## Summary

Across 29 hardening waves, the studio brought **`115` public repositories** to OpenSSF Best Practices Passing (`110/114` non-fork `mcp-tool-shop-org` repos plus `3/3` `dogfood-lab` and `2/2` personal public repos, with **`82` repositories at OpenSSF Scorecard Grade B `>= 8.0`**) and then audited a freshly shipped public npm CLI/studio (`charter-worlds@0.2.0`, Scorecard `6.9`, BP `#17933` `115%`) against OpenSSF Silver/Gold and M8ven runtime-sandbox criteria. Two clear lessons emerged: (1) several Scorecard v5 checks turn on subtle workflow mechanics that trip up even disciplined OIDC pipelines, and (2) passing every static badge still leaves real runtime-sandbox gaps unless you write exploit-shaped boundary tests against the live server and subprocesses.

## Key points

- **Five non-obvious OpenSSF Scorecard v5 mechanics measured on live workflows:**
  1. **Unpinned `npm@latest` in OIDC release jobs drops `Pinned-Dependencies` from `10/10` to `8/10`.** Switching the release job to Node 24 provides native `npm >= 11.5` OIDC Trusted Publishing and built-in `npm sbom --sbom-format cyclonedx --omit dev --package-lock-only`—eliminating both `npm install npm@latest` and unpinned `npx` SBOM downloads.
  2. **Direct `fast-check` imports flip JS/TS `Fuzzing` from `0/10` to `10/10`.** Scorecard v5's `checks/raw/fuzzing.go` (`languageFuzzSpecs`) recognizes direct `import fc from 'fast-check'` in `.ts`/`.js` test suites via `fuzzedWithPropertyBasedTesting`, avoiding native N-API fragility and extra Dockerfile pinning from `.clusterfuzzlite/` on pure TypeScript repos.
  3. **`slsa-framework/slsa-github-generator` ended maintenance after `v2.1.0`—and its tag-ref requirement collides with `Pinned-Dependencies`.** Using SHA-pinned `actions/attest-build-provenance@<SHA>` emits a verifiable DSSE/Sigstore bundle (`outputs.bundle-path`) that can be attached as `*.sigstore.json` alongside `.tgz`, `.sbom.cdx.json`, and `SHA256SUMS` on GitHub Releases while keeping `Pinned-Dependencies` at `10/10` and supporting `gh attestation verify`.
  4. **Docs-site transitive advisories dock root Scorecard `Vulnerabilities` (`7/10`).** Even with `0` root vulnerabilities in `charter-worlds@0.2.0`, three moderate transitive `css-what <8.1.0` alerts inside `site/` (`@astrojs/starlight -> astro -> svgo -> css-select -> css-what`) dropped `Vulnerabilities` to `7/10`. A targeted `"overrides": { "css-what": "^8.1.0" }` cleared all vulnerabilities in both root and `site/` without downgrading Astro.
  5. **npm OIDC read-propagation lag (~2–3 minutes).** Immediately after `npm publish --provenance` prints `+ pkg@ver` and records the Sigstore transparency entry, `npm view pkg@ver` can return `E404` for ~120–180 seconds; post-release checks should poll with `--prefer-online` before running `shipcheck ci --registry`.

- **Six real runtime-sandbox bugs static badges missed on `charter-worlds@0.2.0` (closed in PR 4A-1):**
  - **Ambient secret forwarding (`src/server/sidecar-bridge.ts:840-859`):** `child_process.spawn()` omitted `env`, forwarding `process.env` (including `GEMINI_API_KEY`, `GOOGLE_API_KEY`, and tokens) into the external `@ai-rpg-engine` child process. Fixed with an explicit allowlisted `buildSafeSubprocessEnv()`.
  - **Sibling-prefix path traversal & symlink escape (`src/server/studio-server.ts:708`, `src/server/project-store.ts:86-106`):** `targetFile.startsWith(staticDir)` lacked a separator check (`client-evil/` prefix bypass) and reads omitted `lstatSync` + `realpathSync` containment against symlinks and Windows NTFS junctions. Fixed with `src/server/path-guard.ts`.
  - **Prototype pollution & unbounded LSP buffer (`src/server/sidecar-bridge.ts:68-140`):** `applyStatePatches()` wrote incoming RPC paths without blocking `__proto__`/`constructor`/`prototype`, and `LspFrameReader` lacked `MAX_LSP_HEADER_BYTES` (`8 KiB`) and `MAX_LSP_FRAME_BYTES` (`16 MiB`) caps.
  - **Non-timing-safe CSRF & missing CSP headers (`studio-server.ts`, `stage-relay.ts`):** Upgraded to SHA-256 + `crypto.timingSafeEqual` and strict `Content-Security-Policy` (`default-src 'self'; script-src 'self'; worker-src 'self'; style-src 'self'`), `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cross-Origin-Resource-Policy: same-origin`.
  - **Unbounded `.ply` browser decode OOM (`src/shared/splat-codec.ts:300`):** `decodePlySplat()` had been left without `DecodeSplatOptions` (`maxSplats`/`minAlpha`) decimation parity with `.spz`, fixed in PR 4A-1.

- **Separating technical OpenSSF Gold readiness from human/time-gated criteria.**
  - Technical Silver/Gold controls (`>= 90%` statement / `>= 80%` branch coverage without fake mocks, per-file SPDX headers, cross-platform 2-temp-dir reproducible build byte-diff checks, `fast-check` fuzzing, SBOM + attested releases, WCAG 2.1 AA, governance/DCO docs) can be verified mechanically in CI. Human/time-gated Gold criteria (`bus factor >= 2`, `>= 2` unassociated contributors, two-person code review, independent security review, `< 90d` repo age) should be disclosed transparently in `GOVERNANCE.md` and `ROADMAP.md` rather than gamed.

## Studio relevance

`act`: Standardize Node 24 native OIDC + `npm sbom` + SHA-pinned `actions/attest-build-provenance` across studio npm release workflows; pair `shipcheck` + OpenSSF Scorecard with exploit-shaped `test/security-and-leaks` suites (`path-guard`, allowlisted child `env`, prototype/buffer caps, CSP, zero non-loopback sockets in offline mode) on every local-server tool.

## Claims

- [verified] [c-82278a58] Across 29 hardening waves, the studio reached `115` OpenSSF Best Practices Passing repositories (`110/114` non-fork `mcp-tool-shop-org`, `3/3` `dogfood-lab`, `2/2` personal) with `82` repositories at Scorecard Grade B `>= 8.0`. (via: `bestpractices.dev` project registrations and `api.scorecard.dev` org-wide audit, 2026-12-09)
- [verified] [c-b120b5ba] On `charter-worlds@0.2.0` (OpenSSF Scorecard `6.9`, BP `#17933` `115%`), a live `path:line` audit uncovered six runtime/supply-chain gaps—ambient `process.env` forwarding into child `spawn()`, sibling-prefix `startsWith` traversal without `realpathSync`, prototype pollution and unbounded `LspFrameReader` frames, non-timing-safe CSRF without CSP headers, un-decimated `.ply` parsing, and three moderate transitive `css-what <8.1.0` alerts in `site/`—all closed and verified by `54/54` Vitest tests (`0` root + `0` site vulnerabilities) in `charter-worlds#10` (`9d1beff`). (via: `charter-worlds/charter-worlds#10` `9d1beff` and live `api.scorecard.dev` JSON, 2026-12-10)

## Sources

- [primary] https://api.scorecard.dev/projects/github.com/charter-worlds/charter-worlds — Live OpenSSF Scorecard v5 check breakdown (`6.9/10`, 2026-12-10).
- [primary] https://www.bestpractices.dev/projects/17933 — Charter Worlds OpenSSF Best Practices badge (`115%` Passing, Silver/Gold criteria checklist, 2026-12-10).
- [primary] https://github.com/charter-worlds/charter-worlds/pull/10 — Phase 4A-1 security hardening PR (`path-guard.ts`, `buildSafeSubprocessEnv`, `LspFrameReader` caps, `test/security-and-leaks.test.ts`, and `site/` `css-what` override, 2026-12-10).
- [primary] https://github.com/ossf/scorecard — OpenSSF Scorecard v5 detector logic (`fast-check` JS fuzzing recognition, `Pinned-Dependencies`, and `Signed-Releases` release-asset checks, read 2026-12-10).
