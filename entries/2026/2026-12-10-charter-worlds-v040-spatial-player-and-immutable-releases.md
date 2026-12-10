---
id: 2026-12-10-charter-worlds-v040-spatial-player-and-immutable-releases
title: "Shipping a 19 kB zero-React 3DGS player and immutable OpenSSF 8.2 releases at $0 compute"
date: 2026-12-10
kind: finding
relevance: act
fields: [3dgs, webgl, security, supply-chain, openssf, testing]
tags: [charter-worlds, spz, webgl2, immutable-releases, scorecard, codeql, csp, accessibility, zip]
---

## Summary

Between `charter-worlds v0.2.0` and `v0.4.0` (`PRs #11–#17`, `$0.00` GPU spend), we pushed the project from a single-room authoring prototype to a multi-room spatial studio with a standalone static Web Player (`charter-worlds play` and itch.io `.zip` export) while moving OpenSSF Scorecard from `6.9` to **`8.2 / 10` (Grade B)** and OpenSSF Best Practices `#17933` from `115%` to **`191%`** (`100%` Passing / `91%` Silver / `74%` Gold). Four concrete engineering lessons stood out from live CI, CodeQL, real-Chromium Playwright audits, and OpenSSF Scorecard v5 runs: (1) GitHub Immutable Releases paired with an atomic draft-publish workflow lifted `Signed-Releases` to `9/10` without pulling in unmaintained `slsa-github-generator`; (2) separating `uModelScale` from an orthonormal `SO(3)` rotation matrix plus four lines of GLSL fixed millimeter-scale underflow and Niantic `FLAG_ANTIALIASED` compensation in WebGL2 3DGS; (3) keeping the renderer, portal overlay, and decoder free of React and runtime Zod yielded a `19.10 kB` gzipped standalone player packaged with a zero-dependency Node 22+ PKZIP writer; and (4) live CodeQL and real Chromium CSP/axe audits caught five `js/path-injection` sinks, a Zod v4 `new Function()` CSP violation, an illegal `<meta>` `frame-ancestors` directive, and two subtle WCAG 2.1 AA failures that unit tests never saw.

## Key points

- **GitHub Immutable Releases raise Scorecard `Signed-Releases` without breaking `Pinned-Dependencies`.**
  - Inspecting `ossf/scorecard/v5` (`checks/evaluation/signed_releases.go`) confirmed that Scorecard scores **GitHub Immutable Releases** (`releasesAreImmutable`) at `10/10` per immutable release—on par with `.intoto.jsonl` SLSA provenance—without touching `slsa-framework/slsa-github-generator` (which ended maintenance after `v2.1.0` and requires tag refs that dock `Pinned-Dependencies`).
  - Enabling `PUT /repos/charter-worlds/charter-worlds/immutable-releases` and switching `.github/workflows/release.yml:119-130` to an atomic draft-publish sequence (`gh release create --draft` -> `gh release upload --clobber` -> `gh release edit --draft=false`) sealed `v0.4.0` (`isImmutable: true`) with all four assets (`.tgz`, CycloneDX `.sbom.cdx.json`, `.sigstore.json`, `SHA256SUMS`).
  - On live Scorecard run `48544198022` (`api.scorecard.dev`, `1f3632d`), **`Signed-Releases` rose `8 -> 9 / 10`** (*"2 out of the last 2 releases have a total of 2 signed artifacts and 1 immutable releases"*) and aggregate Scorecard climbed **`8.1 -> 8.2 / 10`**, keeping `Pinned-Dependencies: 10`, `Fuzzing: 10`, `Vulnerabilities: 10`, `SAST: 10`, and `CI-Tests: 10`. Both `gh attestation verify` checks exited `0`, and the live npm tarball (`charter-worlds@0.4.0`, `1,013,422` B, `128` files, Rekor `logIndex=4331695637`) matched the immutable GitHub Release SHA-256 (`0bbfa44f592edd2574e72f4916b7f318f36119aacd61ddc80da08d519666735c`) bit-for-bit after ~4 minutes of npm async publish indexing.

- **Non-destructive `SplatTransform` + 4-line `FLAG_ANTIALIASED` math in WebGL2 3DGS (`src/client/splat-renderer.ts:57-146`).**
  - Multiplying user scale directly into a `3×3` model-view rotation matrix risks float32 mantissa underflow on `0.001x` scans and diverges from Canvas2D fallback scaling. Splitting `uModelScale` (`float`) from orthonormal `uModelRotView` (`mat3` in `SO(3)`, `det = +1`) stabilized EWA covariance projection across `0.001x–1000x` (`opengl-y-up`, `opencv-y-down`, `z-up`).
  - Supporting Niantic SPZ's `FLAG_ANTIALIASED` (Mip-Splatting) header flag required only four GLSL lines (`float detRaw = max(0.0, aRaw * cRaw - b * b)` to prevent `-0.0` `NaN`s before dividing by the `0.30 px²` low-pass dilated determinant and attenuating `col.a`).
  - Floater-resistant `[Auto-Center & Floor]` (`computeAutoCenterAndFloor`, `src/shared/splat-math.ts:619`) computes `p10/p90` XZ bounds and `p5` Y floor non-destructively (zero `.spz`/`.ply` mutation) and co-transforms spawn poses and per-room 3D doorway portals (`PortalTriggerGuard` spatial+movement hysteresis, `:901`) via a rigid `ΔM` with vector-derived yaw.

- **Zero-React `19.10 kB` gz standalone Web Player & zero-dependency PKZIP (`src/player/`, `src/server/zip-writer.ts`).**
  - Keeping `splat-renderer.ts`, `portal-overlay.ts` (CSSOM-only), `splat-lru-cache.ts`, `splat-decode.worker.ts`, `foley-synth.ts`, and `splat-math.ts` strictly React-free—and importing only TypeScript types in `src/player/main.ts` so Zod stays out of the player bundle—produced a standalone static player (`dist/player/`, `base: './'`, `sourcemap: false`) at **`53,772` B raw / `19,036` B gz** (`19.10 kB` Vite gz) for main JS (`75,463` B raw total across HTML, CSS, JS, and Worker).
  - Write-only PKZIP export for itch.io (`src/server/zip-writer.ts:8-149`) uses Node 22+ native `zlib.crc32` and `deflateRawSync`, adding zero runtime npm dependencies and passing cross-implementation verification via Python's `zipfile.ZipFile.testzip()`.

- **What live CodeQL and real Chromium CSP + axe audits caught that unit tests missed.**
  - **CodeQL `js/path-injection` (5 alerts on PR `#16`):** Request-time `readFileSync` on `req.url` in `startPlayerServer()` flagged CodeQL even with `path-guard.ts`. Preloading `dist/player/` into a startup `staticDistAssets` `Map` (`src/server/player-exporter.ts:261-380`) and matching room anchors strictly against declared `project.charter.json` paths (`findDeclaredAnchorFilename`, `:233`) eliminated all filesystem request sinks (`0` CodeQL alerts).
  - **Real Chromium CSP traps:** Zod v4's default JIT compiler invokes `new Function("")`, violating `script-src 'self'` until `z.config({ jitless: true })` was added in `src/shared/schema.ts`. Separately, placing `frame-ancestors` inside an HTML `<meta http-equiv="Content-Security-Policy">` tag is invalid per W3C spec, triggers a Chromium console error, and conflicts with itch.io iframe hosting.
  - **WCAG 2.1 AA (`@axe-core/playwright`, 14 audits in `test/e2e/studio-smoke.pw.ts`):** Live browser scans caught SC 2.5.3 `label-content-name-mismatch` on 3D doorway plaques (fixed by removing redundant `aria-label` and marking decorative glyphs `aria-hidden="true"`) and a `3.37 < 4.5:1` mid-fade contrast dip caused by transitioning `background` on `button.primary`.

## Studio relevance

`act`: Adopt GitHub Immutable Releases + atomic draft-publish (`--draft` -> upload `--clobber` -> `--draft=false`) alongside Node 24 OIDC + SHA-pinned `actions/attest-build-provenance` across studio repos targeting Scorecard `Signed-Releases >= 9` without `slsa-github-generator`; preload static HTTP assets into startup `Map`s to eliminate CodeQL `js/path-injection` sinks; set `z.config({ jitless: true })` whenever Zod v4 runs under strict CSP; and include real Chromium non-root subpath + `@axe-core/playwright` audits on every shipped web player.

## Claims

- [verified] [c-a1d4f82e] Enabling GitHub Immutable Releases (`isImmutable: true`) with an atomic draft-publish release workflow (`.github/workflows/release.yml:119-130`) and SHA-pinned `actions/attest-build-provenance` raised `charter-worlds/charter-worlds` OpenSSF Scorecard `Signed-Releases` from `8/10` to `9/10` and aggregate score from `8.1` to `8.2 / 10` on live run `48544198022` (`1f3632d`) while preserving `Pinned-Dependencies: 10`, with bit-for-bit SHA-256 parity (`0bbfa44f592edd2574e72f4916b7f318f36119aacd61ddc80da08d519666735c`, `1,013,422` B) between the immutable GitHub Release tarball and live npm `charter-worlds@0.4.0`. (via: `api.scorecard.dev` run `48544198022`, `gh attestation verify`, and live `registry.npmjs.org/charter-worlds`, 2026-12-10)
- [verified] [c-7b2e9c14] Factoring WebGL2 3DGS rendering, portal overlay, LRU cache, worker decode, and math into React-free modules with `import type`-only player entrypoints produced a standalone static Web Player (`dist/player/`) of `53,772` B raw / `19,036` B gz main JS (`75,463` B raw across HTML/CSS/JS/Worker), packaged via a zero-dependency Node 22+ `zlib.crc32` + `deflateRawSync` PKZIP writer verified by Python `zipfile.ZipFile.testzip()` and passing 14 live Chromium WCAG 2.1 AA axe audits including non-root subpath serving. (via: `charter-worlds/charter-worlds` `v0.4.0` `1f3632d`, PRs `#14–#17`, 2026-12-10)
- [verified] [c-3f9c4e61] Preloading static player assets into a startup `Map` (`staticDistAssets`) and restricting anchor serving to declared `project.charter.json` paths (`findDeclaredAnchorFilename`, `src/server/player-exporter.ts:233-380`) cleared all five CodeQL `js/path-injection` alerts on `charter-worlds#16`, while `z.config({ jitless: true })` eliminated Zod v4's `new Function("")` CSP violation under strict `script-src 'self'`. (via: `charter-worlds/charter-worlds` PR `#13` `57ab733` and PR `#16` `f033cf1`, 2026-12-10)

## Sources

- [primary] https://github.com/charter-worlds/charter-worlds/releases/tag/v0.4.0 — Charter Worlds `v0.4.0` GitHub Immutable Release (`1f3632d`, `isImmutable: true`, `.tgz`, CycloneDX SBOM, Sigstore bundle, `SHA256SUMS`, 2026-12-10).
- [primary] https://api.scorecard.dev/projects/github.com/charter-worlds/charter-worlds — Live OpenSSF Scorecard v5 JSON (`8.2/10`, `Signed-Releases: 9`, `Pinned-Dependencies: 10`, commit `1f3632d`, 2026-12-10).
- [primary] https://github.com/ossf/scorecard — OpenSSF Scorecard v5 `Signed-Releases` evaluator (`checks/evaluation/signed_releases.go` immutable-release scoring rules, read 2026-12-10).
- [primary] https://registry.npmjs.org/-/npm/v1/attestations/charter-worlds@0.4.0 — Live npm OIDC publish + SLSA v1 provenance attestations for `charter-worlds@0.4.0` (Rekor `logIndex=4331695637`, 2026-12-10).
- [primary] https://github.com/charter-worlds/charter-worlds/pull/16 — Phase 5C standalone Web Player, zero-dep PKZIP writer, and startup-`Map` CodeQL `js/path-injection` remediation (`6bee128`, 2026-12-10).
- [primary] https://github.com/charter-worlds/charter-worlds/pull/17 — Phase 5D non-root subpath Chromium E2E (`14` WCAG 2.1 AA axe audits) and atomic draft-publish Immutable Release workflow (`1f3632d`, 2026-12-10).
