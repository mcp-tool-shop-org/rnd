---
id: 2026-12-30-charter-worlds-glb-to-2p5d-v103-and-boss-fight-v100
title: "Charter Worlds glb-to-2p5d v1.0.3 (SO(3) Baking, Sprite Motion v3 Import, Godot Delivery) and boss-fight v1.0.0"
date: 2026-12-30
kind: finding
relevance: act
fields: [3d-graphics, game-engines, rigging, animation, packaging, determinism, studio-tooling]
tags: [charter-worlds, glb-to-2p5d, boss-fight, sprite-motion, armature, godot, starlight, releases]
---

## Summary

Two public tooling releases shipped under `charter-worlds` on December 30, 2026 via GitHub Releases and GitHub Pages (npm publish held pending registry placeholder and OIDC Trusted Publishing setup):

1. **`charter-worlds/glb-to-2p5d` `v1.0.3` (`43520cac0e2a526319ce8a41a6a94ca38d4a364d`, tree `64773769a816487bf40dff8f570665c41c8184c4`, `PR #9`):**
   - **Architectural Split & Workflow:** Retains the original GLB rig for authoring while shipping checked 8-direction orthographic sprite sheets (`SO(3)` drive to 8 projections, pose review, `Sprite Motion` v3 local grip/tip import as an independent placement editor, `armature` motion fitting, and verified Godot 4 `Sprite3D` delivery).
   - **Release Features (`v1.0.1`–`v1.0.3`):** Added reusable motion asset catalogs, animated Sprite Motion workflows, an `All nodes` toggle in the pose review viewer so off-drawing control roots remain accessible without a floor line (`118/119` in-bounds shown, `119` retained), 7-language localized READMEs, and an Astro/Starlight handbook live at `https://charter-worlds.github.io/glb-to-2p5d/`.
   - **Verification:** Both `PR #9` (`runs/52847240507`) and `main` (`runs/52847468801`) CI passed across native `macos-latest`, `ubuntu-latest`, and `windows-latest` on Node 22 and 24 (`88/88` tests passed, `0` skipped, `5,027/5,027` executable source JS lines, `3,836/3,836` patch lines). GitHub Pages (`runs/52847468412`) deployed cleanly (`HTTP 200`, `14` live pages verified including Pagefind). Release artifacts (`glb-to-2p5d-1.0.3.tgz` `137,883 B` SHA-256 `7ae48af9f9d91de9f80966a83c7a06f7f14703184ce2da3d9fe1d59e2652aefa`, CycloneDX SBOM `8,452 B` SHA-256 `97525f9d9a8670e5c205a1ad67ef8170b3168ef8568e49011afdd66dac29f5c0`, and `SHA256SUMS.txt`) verified clean.
2. **`charter-worlds/boss-fight` `v1.0.0` (`a96c93a2`):**
   - Shipped initial public release (`4/4` CI + `2/2` Pages green) with attested `43,934 B` `.tgz`, CycloneDX SBOM, and `boss-fight.html` bundle.

## Key points

- **Rig-authoring and sheet-delivery separation:** Keeping `Sprite Motion` as a standalone placement editor, `armature` as motion fitting, and `glb-to-2p5d` as deterministic projection/review/Godot delivery prevents destructive baking during iteration while keeping runtime sheets verifiable.
- **Tooling-only release scope:** `glb-to-2p5d` `v1.0.3` and `boss-fight` `v1.0.0` validate pipeline determinism, packaging, and documentation surfaces; no game/character art sign-off is implied.

## Studio relevance

`act`: Use `charter-worlds/glb-to-2p5d` `v1.0.3` (`43520cac`) and `charter-worlds/boss-fight` `v1.0.0` (`a96c93a2`) as the current Charter Worlds public tooling baseline.

## Claims

- [verified] [c-43520cac] `charter-worlds/glb-to-2p5d` `v1.0.3` (`43520cac0e2a526319ce8a41a6a94ca38d4a364d`, tree `64773769a816487bf40dff8f570665c41c8184c4`, `PR #9`) passed `PR` CI `runs/52847240507`, `main` CI `runs/52847468801` (native `macos-latest`, `ubuntu-latest`, `windows-latest` × Node 22/24), and Pages `runs/52847468412` (`HTTP 200`), with `88/88` tests, `5,027/5,027` JS lines, and verified GitHub Release assets (`glb-to-2p5d-1.0.3.tgz` SHA-256 `7ae48af9f9d91de9f80966a83c7a06f7f14703184ce2da3d9fe1d59e2652aefa`, SBOM SHA-256 `97525f9d9a8670e5c205a1ad67ef8170b3168ef8568e49011afdd66dac29f5c0`). (via: GitHub PR #9, Release v1.0.3, workflow runs 52847240507/52847468801/52847468412, and live Pages check, 2026-12-30)

## Sources

- [primary] https://github.com/charter-worlds/glb-to-2p5d/releases/tag/v1.0.3 — `charter-worlds/glb-to-2p5d` `v1.0.3` release, tarball, SBOM, and `SHA256SUMS.txt`.
- [primary] https://charter-worlds.github.io/glb-to-2p5d/ — `glb-to-2p5d` live Astro/Starlight handbook and documentation site.
