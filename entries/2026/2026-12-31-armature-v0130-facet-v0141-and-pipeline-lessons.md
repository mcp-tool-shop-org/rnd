---
id: 2026-12-31-armature-v0130-facet-v0141-and-pipeline-lessons
title: "Armature v0.13.0 and Facet v0.14.1 Sequential Releases (Fixed-Camera 192px Showcase) and General Rig/Packaging Lessons"
date: 2026-12-31
kind: finding
relevance: act
fields: [3d-graphics, rigging, animation, packaging, determinism, localization, studio-tooling]
tags: [armature, facet, releases, oidc, pypi, npm, sigstore, starlight, localization, interpolation]
---

## Summary

Two sequential public OIDC releases shipped on December 31, 2026, paired with a license-clean fixed-camera `192 px` walk-to-sprint landing-page showcase (`crossing.mp4` / `crossing.png`) and general engineering lessons extracted from the pre-release audits:

1. **`mcp-tool-shop-org/armature` `v0.13.0` (`81c70dcc21cb0920d323da6a7e89e9477185d516`, `PR #61`):**
   - Adds offline `mocap_take` validation (`tools/armature_core/mocap_take.py`, `docs/mocap-takes.md`), repaired independent prop-contact and roundtrip checks (`grasp.py`, `grasp_gltf.py`, `production_round2.py`, `self_collision_ik.py`), updated 7-language READMEs, rebuilt `docs/index/armature.db` certificate, and the Astro/Starlight `192 px` fixed-camera showcase (`site/public/crossing.mp4`, `site/src/components/Crossing.astro`).
   - Rehearsal `workflow_dispatch` (`runs/52907335615`) passed `verify` in `19m8s` (publish jobs skipped). Live OIDC release (`runs/52909700112`) passed `verify` (`25m19s`), `npm` (`14s`), and `pypi` (`20s`).
   - Verified live artifacts (`0` identity/secret scan hits):
     - PyPI `armature-studio==0.13.0`: wheel `1,002,403 B` (`sha256: b625af25305997211ae4cf624c21ec2365c14bf23a0fd439a03f14f1d40f7762`), sdist `985,964 B` (`sha256: 6ccc17a11f425128c3487eb28abb881aa1cb9a8e6bb1d444aab9139492d8c422`).
     - npm `@mcptoolshop/armature-studio@0.13.0`: tarball `16,741 B` (`sha1: bf7d098536179f61b2a6871d739a41604456cc4d`, `sha256: f157171a6b435bcff1fc60566a0326582e35053cf38d3260974cd7b80d1ec719`, Sigstore provenance transparency log index `4663388759`).
     - GitHub Pages `https://mcp-tool-shop-org.github.io/armature/` and `/crossing.mp4` both returned `HTTP 200`.

2. **`mcp-tool-shop-org/facet` `v0.14.1` (`367ae5bc8fbfc68a6c5126351316a205ab8982c3`, `PR #51`):**
   - Ships docs/release parity with the matching `192 px` fixed-camera showcase, synced front-door test counts (`1,641 / 1,584`), rebuilt `docs/index/facet.db.cert.json`, `js-yaml 4.3.2 -> 4.3.3` site lockfile patch, and 7-language READMEs.
   - Release workflow (`runs/52913649452`) and GitHub Pages (`runs/52913619190`) passed all jobs (`Build linux-x64`, `Build win-x64`, `Publish PyPI + npm`, `Official MCP Registry`, keyless Cosign signing, provenance attestations, and immutable GitHub Release).
   - Verified live artifacts (`0` identity/secret scan hits):
     - PyPI `facet-mcp==0.14.1`: wheel `900,686 B` (`sha256: cb1483423791aa344ab4d14ac48ee68dd91ba59e5f7b42305ba2edf57d20cc4c`), sdist `1,284,530 B` (`sha256: caa58f4a4a8066e282d981204e8a043988cd165a7184d6da35bca0f3ab5f19eb`).
     - npm `@mcptoolshop/facet@0.14.1`: tarball `181,301 B` (`sha1: 87d20b8acaac2d872f7aa18b58a291529ccee114`, `sha256: 7a794e402b4f68ae32f5fe02a43311673c7f3871c3b66ef91b05f6b86b2bc2b3`).
     - GitHub Pages `https://mcp-tool-shop-org.github.io/facet/` and `/crossing.mp4` both returned `HTTP 200`.

## Key points

- **Derived documentation index checks catch stale wheels before release:** Smoke-testing the built `facet` wheel from an isolated directory caught `SERVING_STALE` on tracked `docs/index/facet.db.cert.json` after documentation edits even though the CLI exited `0`; rebuilding certificates via `record_build` must be part of release prep after any docs or README change.
- **Sample between animation keys, not only at keys:** Checking rigid two-hand socket targets only at source keys misses interpolation drift inside intervals; evaluate midpoints alongside keys, and derive secondary mount targets from the rigid prop transform rather than feeding measured sockets back as their own targets.
- **Pin the rolling sole contact point, not the ankle:** In steady locomotion, pinning the active point of the rolling sole cut horizontal stance slip from up to `68 mm` to `< 0.01 mm` at `60 Hz` export keys.
- **Bound local translation model context explicitly on shared GPUs:** Default `131,072` context on local `translategemma:27b` spiked total rig VRAM to `31,568 MiB` (exceeding a `31,200 MiB` watchdog ceiling), while `translategemma:27b-16k` (`16,384` context) completed the same 7-language pass for both repos at `22,056 MiB` total VRAM.
- **Avoid auto-normalized depth byte thresholds across shape variants:** Changing hair height alone shifts auto-normalized depth ranges and can recolor unrelated regions (coat, boots); use a common reference or shared physical depth range when comparing geometry variants.

## Studio relevance

`act`: Treat `armature` `v0.13.0` (`81c70dcc`) and `facet` `v0.14.1` (`367ae5bc`) as the current public release baseline, and apply the rolling-sole, midpoint-interpolation, `record_build`, and bounded-context translation checks on future releases.

## Claims

- [verified] [c-81c70dcc] `mcp-tool-shop-org/armature` `v0.13.0` (`81c70dcc21cb0920d323da6a7e89e9477185d516`, `PR #61`) passed rehearsal `runs/52907335615` (`19m8s`) and live OIDC `runs/52909700112` (`verify` `25m19s`, `npm` `14s`, `pypi` `20s`), publishing `armature-studio==0.13.0` on PyPI (wheel `sha256: b625af25305997211ae4cf624c21ec2365c14bf23a0fd439a03f14f1d40f7762`) and `@mcptoolshop/armature-studio@0.13.0` on npm (`sha1: bf7d098536179f61b2a6871d739a41604456cc4d`, Sigstore log index `4663388759`), with `HTTP 200` on Pages and `/crossing.mp4` and `0` identity/secret scan hits. (via: GitHub PR #61, Release v0.13.0, workflow runs 52907335615/52909700112, live PyPI/npm artifact verification, 2026-12-31)
- [verified] [c-367ae5bc] `mcp-tool-shop-org/facet` `v0.14.1` (`367ae5bc8fbfc68a6c5126351316a205ab8982c3`, `PR #51`) passed Release `runs/52913649452` and Pages `runs/52913619190`, publishing `facet-mcp==0.14.1` on PyPI (wheel `sha256: cb1483423791aa344ab4d14ac48ee68dd91ba59e5f7b42305ba2edf57d20cc4c`), `@mcptoolshop/facet@0.14.1` on npm (`sha1: 87d20b8acaac2d872f7aa18b58a291529ccee114`), Official MCP Registry entry, and immutable GitHub Release, with `HTTP 200` on Pages and `/crossing.mp4` and `0` identity/secret scan hits. (via: GitHub PR #51, Release v0.14.1, workflow runs 52913649452/52913619190, live PyPI/npm artifact verification, 2026-12-31)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/armature/releases/tag/v0.13.0 — `armature` `v0.13.0` release and `runs/52909700112` OIDC publish.
- [primary] https://github.com/mcp-tool-shop-org/facet/releases/tag/v0.14.1 — `facet` `v0.14.1` immutable release and `runs/52913649452` publish.
- [primary] https://mcp-tool-shop-org.github.io/armature/ — `armature` live Starlight docs and `192 px` fixed-camera showcase.
- [primary] https://mcp-tool-shop-org.github.io/facet/ — `facet` live Starlight docs and `192 px` fixed-camera showcase.
