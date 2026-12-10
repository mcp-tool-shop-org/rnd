---
title: "What 115 OpenSSF badges teach—and the six runtime bugs badges miss"
description: "Field notes from pushing 115 public repos through OpenSSF Best Practices and Scorecard, then auditing a live v0.2.0 local-server tool for M8ven and Gold readiness."
date: 2026-12-10
status: confirmed
shelf: active across Phase 4A-1 / 4A-2
---

## The question

If an open-source tool already passes CI, CodeQL, `npm audit`, OIDC Trusted Publishing with SLSA provenance, and OpenSSF Best Practices Passing, what real security and trust gaps are still hiding in the workflows and running code?

## What we found

Across 29 hardening waves (`115` repos at OpenSSF Best Practices Passing, `82` at Scorecard Grade B `>= 8.0`) and a line-by-line audit of `charter-worlds@0.2.0` (`Scorecard 6.9`, BP `#17933` `115%`), the gaps split cleanly into two buckets:

### 1. Supply-chain & Scorecard mechanics that quietly dock points
- **Unpinned `npm@latest` in OIDC workflows (`Pinned-Dependencies: 8/10`):** Moving the release job to Node 24 unlocks native `npm >= 11.5` OIDC publishing and built-in `npm sbom --sbom-format cyclonedx --omit dev --package-lock-only`—removing both `npm@latest` and unpinned `npx` SBOM installs.
- **`fast-check` directly satisfies Scorecard `Fuzzing` (`0 -> 10`) for TypeScript:** Scorecard v5 scans `.ts`/`.js` files for direct `import fc from 'fast-check'` imports (`fuzzedWithPropertyBasedTesting`), avoiding native N-API fragility and Dockerfile maintenance from `.clusterfuzzlite/` on pure TS repos.
- **`slsa-github-generator` vs. `actions/attest-build-provenance`:** `slsa-framework/slsa-github-generator` ended maintenance after `v2.1.0` and requires tag refs that conflict with `Pinned-Dependencies`. Using SHA-pinned `actions/attest-build-provenance@<SHA>` emits verifiable Sigstore bundles (`*.sigstore.json`) attachable directly to GitHub Releases alongside `.tgz`, `.sbom.cdx.json`, and `SHA256SUMS`.
- **Docs-site lockfiles affect root `Vulnerabilities` (`7/10`):** Three moderate transitive `css-what <8.1.0` alerts inside `site/` (`astro -> svgo -> css-select`) dropped `Vulnerabilities` to `7/10` even while root `package-lock.json` had `0` alerts. A targeted `"overrides": { "css-what": "^8.1.0" }` cleared both trees to `0` vulnerabilities without downgrading Astro.

### 2. Six runtime-sandbox gaps static badges never caught (fixed in `charter-worlds#10`)
1. **Ambient secret leak to subprocess (`sidecar-bridge.ts:840-859`):** `spawn()` omitted `env`, passing `GEMINI_API_KEY` and `GOOGLE_API_KEY` straight into the external `@ai-rpg-engine` child process. Fixed via strict `buildSafeSubprocessEnv()` allowlist.
2. **Sibling-prefix traversal & symlink escape (`studio-server.ts:708`, `project-store.ts:86-106`):** `startsWith(staticDir)` lacked a path separator check (`client-evil/` bypass) and reads lacked `lstatSync` + `realpathSync` symlink/NTFS-junction containment. Fixed via `src/server/path-guard.ts`.
3. **Prototype pollution & unbounded LSP buffer (`sidecar-bridge.ts:68-140`):** `applyStatePatches()` did not reject `__proto__`/`constructor`/`prototype`, and `LspFrameReader` lacked `8 KiB` header / `16 MiB` frame OOM ceilings.
4. **Non-timing-safe CSRF & missing CSP headers:** Replaced `!==` with SHA-256 + `crypto.timingSafeEqual` and added strict `Content-Security-Policy` (`default-src 'self'; script-src 'self'; worker-src 'self'; style-src 'self'`), `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cross-Origin-Resource-Policy: same-origin`.
5. **Unbounded `.ply` browser OOM (`splat-codec.ts:300`):** Wired the same `O(N)` `256`-bin opacity decimation into `decodePlySplat()` that `.spz` already used.
6. **Exploit-shaped boundary tests (`test/security-and-leaks.test.ts`):** Verified all six defenses against real spawned children, real NTFS junctions/symlinks, and a live `127.0.0.1` server (`54/54` tests passing, zero non-loopback sockets in offline mode).

## Caveats

- **Honest Gold boundaries:** Engineering controls (`90%` statement / `80%` branch coverage without fake mocks, fuzzing, SPDX headers, 2-path reproducible builds, SBOM + attested releases) are achievable immediately; human/time-gated Gold criteria (`bus factor >= 2`, `>= 2` unassociated contributors, two-person code review, `< 90d` repo age) are tracked openly rather than gamed.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-openssf-and-runtime-sandbox-hardening-at-org-scale.md`.
- `charter-worlds/charter-worlds`: [PR `#10`](https://github.com/charter-worlds/charter-worlds/pull/10) (merged `9d1beff`, `54/54` Vitest tests, `0` root + `0` `site/` audit vulnerabilities).
- OpenSSF Best Practices: [`#17933`](https://www.bestpractices.dev/projects/17933) · OpenSSF Scorecard: [`charter-worlds`](https://api.scorecard.dev/projects/github.com/charter-worlds/charter-worlds).
