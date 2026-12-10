---
title: "A 19 kB zero-React 3DGS web player and immutable OpenSSF 8.2 releases"
description: "What actually broke—and what paid off—turning Charter Worlds into a standalone static player with non-destructive 3DGS alignment, zero-dep PKZIP export, and GitHub Immutable Releases at $0.00 compute."
date: 2026-12-10
status: confirmed
shelf: shipped in charter-worlds v0.4.0
---

## The question

After proving we could stream open-weight world models and render 4M-splat `.spz` rooms locally on one RTX 5090 ([earlier brief](../charter-worlds-local-world-models-and-3dgs/)) and closing six static-badge-invisible runtime bugs ([security brief](../openssf-and-runtime-sandbox-hardening/)), we asked a harder shipping question at `$0.00` GPU spend:

Can a creator author multi-room neural spaces locally and hand someone a **self-contained static web player** (for itch.io or a GitHub Pages subpath) that runs at 60 FPS with strict CSP, zero runtime frameworks, and verifiable **Immutable Release** supply-chain provenance—without adding a single new runtime npm dependency?

## What we found

### 1. GitHub Immutable Releases lift OpenSSF `Signed-Releases` without `slsa-github-generator`

In OpenSSF Scorecard v5 (`checks/evaluation/signed_releases.go`), **GitHub Immutable Releases** (`releasesAreImmutable`) earn the same `10/10` per-release credit as `.intoto.jsonl` SLSA provenance—without pulling in `slsa-framework/slsa-github-generator` (unmaintained past `v2.1.0`, and incompatible with SHA-pinned `Pinned-Dependencies: 10/10`).

The practical catch is release ordering: once a release is published under Immutable Releases, you can no longer upload assets to it. Switching `.github/workflows/release.yml` (`lines 119–130`) to an **atomic draft-publish flow** solved both immutability and retry safety:

1. Create a `--draft` release for `v0.4.0`.
2. Upload all four attested assets (`charter-worlds-0.4.0.tgz`, `charter-worlds-0.4.0.sbom.cdx.json`, `charter-worlds-0.4.0.sigstore.json`, `SHA256SUMS`) with `--clobber`.
3. Flip `--draft=false` in a single atomic seal (`isImmutable: true`).

On live Scorecard run `48544198022` (`1f3632d`), **`Signed-Releases` jumped from `8` to `9 / 10`** (averaging pre-immutable `v0.3.0` and immutable `v0.4.0`) and the aggregate score reached **`8.2 / 10` (Grade B)** while holding `Pinned-Dependencies`, `Fuzzing`, `Vulnerabilities`, `SAST`, and `CI-Tests` at `10/10`.

One real-world npm quirk worth budgeting for: npm's async provenance/malware indexing returned `E404` for **~4 minutes** after `npm publish --provenance` succeeded (`12:16:47Z -> 12:20:58Z`), and early probes got negatively cached at the CDN edge. Once indexed, the live npm tarball (`1,013,422` B, `128` files, `0` test leaks) matched the immutable GitHub Release SHA-256 (`0bbfa44f…666735c`) **bit-for-bit**, with both `gh attestation verify` checks exiting `0`.

### 2. Stabilizing WebGL2 3DGS transforms and `FLAG_ANTIALIASED` in 4 lines of GLSL

Raw neural reconstructions arrive in mixed coordinate conventions (`opengl-y-up`, `opencv-y-down`, `z-up`), floating off the floor, and at wildly different scales. Rather than mutating `.spz` or `.ply` files on disk, `v0.4.0` attaches a non-destructive `SplatTransform` to each room:

- **Separate scalar scale from `SO(3)` rotation (`src/client/splat-renderer.ts:57-146`):** Folding user scale directly into a `3×3` model-view rotation matrix risks float32 mantissa underflow on `0.001×` scans and drifts from the Canvas2D fallback. Passing `uModelScale` as a scalar `float` alongside an orthonormal `uModelRotView` (`det = +1`) kept Jacobian covariance projection numerically stable across `0.001×–1000×`.
- **Niantic SPZ `FLAG_ANTIALIASED` (Mip-Splatting):** Respecting the header's anti-aliasing flag took four lines of GLSL—guarding `detRaw = max(0.0, aRaw * cRaw - b * b)` against `-0.0` `NaN`s before dividing by the `0.30 px²` low-pass dilated determinant and attenuating `col.a`.
- **Floater-resistant floor alignment (`src/shared/splat-math.ts:619`):** `[Auto-Center & Floor]` derives XZ center from `p10/p90` quantiles and floor height from `p5` Y (ignoring stray sky/ground floaters), then co-transforms the room's spawn pose and 3D doorway portals (`PortalTriggerGuard` spatial + movement hysteresis) through one rigid `ΔM` using vector-derived yaw.

### 3. A `19.10 kB` gz standalone Player and zero-dependency PKZIP

Because `splat-renderer.ts`, `portal-overlay.ts` (CSSOM-only), `splat-lru-cache.ts`, `splat-decode.worker.ts`, `foley-synth.ts`, and `splat-math.ts` carry **zero React imports**, building the standalone Player (`src/player/main.ts`, `import type` only so Zod never enters the bundle) compiled down to:

| Built asset (`dist/player/`) | Raw bytes | Gzipped bytes |
| :--- | ---: | ---: |
| `assets/index-*.js` (WebGL2 + portals + HUD) | `53,772` B | `19,036` B (`19.10 kB` Vite) |
| `assets/splat-decode.worker-*.js` (`.spz`/`.ply`) | `12,061` B | `4,724` B |
| `assets/index-*.css` | `5,395` B | `1,663` B |
| `index.html` (`base: './'`, strict `<meta>` CSP) | `4,235` B | `1,300` B |

For `charter-worlds export player --zip` (itch.io bundles), we wrote a deterministic write-only PKZIP encoder (`src/server/zip-writer.ts:8-149`) on Node 22+ native `zlib.crc32` and `deflateRawSync`—adding **zero** npm dependencies and verifying archive integrity against Python's independent `zipfile.ZipFile.testzip()`.

### 4. Four real catches from CodeQL and live Chromium audits (zero caught by unit tests)

1. **Five CodeQL `js/path-injection` alerts in `startPlayerServer()` (`PR #16`):** Even behind `path-guard.ts`, calling `readFileSync` on request-derived paths flagged CodeQL's taint tracker. Preloading `dist/player/` into a startup `staticDistAssets` `Map` (`src/server/player-exporter.ts:261-380`) and matching local room anchors strictly against paths declared in `project.charter.json` (`findDeclaredAnchorFilename`, `:233`) eliminated every request-time filesystem sink (`0` CodeQL alerts).
2. **Zod v4's hidden `new Function("")` under strict CSP (`PR #13`):** Zod v4 compiles schema fast-paths via `new Function()`, which Chromium blocks under `script-src 'self'`. Calling `z.config({ jitless: true })` in `src/shared/schema.ts` cleared CSP errors to `0`.
3. **Invalid `frame-ancestors` in HTML `<meta>` CSP:** Per W3C spec, `frame-ancestors` is ignored inside `<meta http-equiv="Content-Security-Policy">`, logs a browser console error, and conflicts with itch.io iframe embeds. Static HTML exports omit it; local HTTP servers enforce frame policy via headers.
4. **Two live WCAG 2.1 AA bugs (`@axe-core/playwright`, 14 audits across Studio + non-root `/demo-town/index.html` Player):** Live axe scans caught SC 2.5.3 `label-content-name-mismatch` on 3D doorway plaques (fixed by removing redundant `aria-label` and hiding decorative glyphs with `aria-hidden="true"`) and a `3.37 < 4.5:1` mid-fade contrast dip caused by transitioning `background` on primary buttons.

## Caveats

- **Scorecard `Signed-Releases` averages across prior releases:** Because `v0.3.0` shipped before Immutable Releases were enabled, `Signed-Releases` stands at `9/10` today and reaches `10/10` automatically as immutable releases fill the lookback window.
- **No GPU inference in the static player:** Exported player `.zip` bundles walk baked `.spz`/`.ply` clouds and static room anchors cleanly offline at `$0.00`; live world-model streaming (`Zing-0.5` / `Iris-5B`) remains inside the local Studio server.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-charter-worlds-v040-spatial-player-and-immutable-releases.md`.
- `charter-worlds/charter-worlds`: [`v0.4.0`](https://github.com/charter-worlds/charter-worlds/releases/tag/v0.4.0) (`1f3632d`, `isImmutable: true`, PRs `#14–#17`, `118/118` tests, `93.72%` stmts / `82.81%` branches, `REPRODUCIBLE_BUILD_OK`, `14` Playwright WCAG 2.1 AA audits).
- npm OIDC & Sigstore: [`charter-worlds@0.4.0`](https://registry.npmjs.org/-/npm/v1/attestations/charter-worlds@0.4.0) (npm Rekor `logIndex=4331695637`, GitHub Build Provenance Rekor `logIndex=4331695396`).
- OpenSSF Scorecard & Best Practices: [`api.scorecard.dev` (`8.2/10`, `Signed-Releases: 9`)](https://api.scorecard.dev/projects/github.com/charter-worlds/charter-worlds) · [`bestpractices.dev` (`#17933`, `191%`: `100%` Passing / `91%` Silver / `74%` Gold)](https://www.bestpractices.dev/projects/17933).
