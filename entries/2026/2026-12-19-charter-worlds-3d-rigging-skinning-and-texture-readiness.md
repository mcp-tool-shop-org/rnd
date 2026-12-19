---
id: 2026-12-19-charter-worlds-3d-rigging-skinning-and-texture-readiness
title: "Charter Worlds 3D Readiness: Armored/Monster UniRig Same-Shape Rigging, 110-Degree Welded-kNN DQS Skinning, 3D Voxel Face Seam Levelling, and Facet-to-Armature Handoff"
date: 2026-12-19
kind: finding
relevance: act
fields: [3d-graphics, character-rigging, texture-synthesis, computer-vision, animation, scientific-instrumentation]
tags: [facet, armature, charter-worlds, unirig, dqs, skinning, uv-seams, prop-mounting, trellis]
---

## Summary

Five Charter Worlds 3D pre-production readiness tracks completed across `facet` (`v0.9.0` + `#24`) and `armature` (`v0.6.2` + `#44`) establish a local, `$0.00` cloud-spend pipeline from TRELLIS/proxy geometry through same-shape auto-rigging, extreme-pose deformation, seam-free texture projection, held-prop socket mounting, and orthographic/staged turntable verification.

### Track 1: Armored & Monster Auto-Rigging

- Horizontal X-slice clearance across Drell's axilla/pauldron band (`h = 0.65..0.75`) measures `0.0008-0.0014` (fused pauldron-to-breastplate silhouette) on both `_drell_apose_proxy.glb` (`201,360` verts) and `_drell_trueapose_proxy.glb` (`205,645` verts, despite `0.0477-0.0489` hip/wrist clearance at `h = 0.45`).
- Raising arm pose in `_drell_wide_proxy.glb` (`211,579` verts) lifts arms above `h = 0.70` as verified by `tools/base_pose_check.py`.
- Local MIT `VAST-AI/UniRig` (`E:/AI-Models/unirig-env`, with Windows `bpy`-first DLL guard, `flash_attention_2 -> sdpa`, and scoped checkpoint allowlist in `tools/unirig_local.py`) rigged `5/5` meshes at `100.0000%` `--require-same-shape` (`0.000e+00` vertex error, `100%` UV preservation): `drell_apose` (`34` joints), `drell_trueapose` (`28` joints), `drell_wide` (`34` joints), textured `A1` (`717,287` verts / `28` joints), and quadruped `dragon_hero` (`727,268` verts / `27` joints).
- Joint renaming to `mixamo`/`armature` conventions executes via `tools/rig_anatomy.py` without touching GLB `BIN` bytes.

### Track 2: 110-Degree Shoulder Deformation Ceiling

- On the `-110 deg` `drell_wide` benchmark (`599,821` baked verts), `tools/pose_rig.py --dqs --clavicle-split 0.25 --knn-smooth 2 --knn-k 24 --knn-sigma 0.010 --knn-radius 0.018` combines 3D welded-position Gaussian kNN weight smoothing (with pure-NumPy 3D cell-list fallback), preserve-volume dual-quaternion skinning, and a `25%/75%` clavicle split.
- This configuration cut `>4x` stretched spike edges by `84.5%` (`1,888 -> 292`) and reduced `p99.9` stretch from `6.499x` to `3.272x` in `14 s` inside stock Blender `5.2.0 LTS`.

### Track 3: Face-Banding Elimination

- On A1's `E69` head (`3,497` UV islands), 3D-adjacent texels (`<0.003` units) stepped `51.05 dRGB` across view owners on the same island (`49.26 dRGB` across all owner boundaries) compared to `3.00 dRGB` within one owner.
- Running `tools/project_twins.py --harmonize-views --seam-level surface3d --head-front-bias 2.5 --head-blend --blend-power 3.0` cut same-island steps by `66.2%` (`51.05 -> 17.23 dRGB`) and all-boundary steps by `50.9%` (`49.26 -> 24.18 dRGB`) while keeping default invocation SHA-256 byte-identical.

### Track 4: Live `v0.9.0` Fixes & Held-Prop Socket Mount

- Active-frontier 4-neighbor BFS in `tools/texpass_finalize.py --island-bounded` cut `4096x4096` flood runtime to `~21 s` (`max_diff == 0`).
- `texpass_iter.py commit --seam-sigma 16.0` on A1's E72 Stroke 1 cut stroke boundary steps by `36.4%` (`26.93 -> 17.12 dRGB`, `0.000000` delta on `1,425,925` pre-styled texels).
- `tools/prop_mount.py` mounted a `1,150 mm` `prop_scale.py`-calibrated `longsword_hero.glb` into posed Drell's palm socket, passing `tools/verify/prop_contact.py` (`min = 0.00000`, `contact_area = 0.015012 units^2` / `87.3 cm^2`).

### Track 5: `facet -> UniRig -> armature` Handoff

- `armature_core.external_rig` + `armature_core.creature_arc` (`armature#44`), `render_turnaround.py --ortho` (`RENDER_TURNAROUND_OK`), and 9-frame `stage_render.py` (`STAGE_RENDER_OK`) passed on both `a1_fullstack_unirig.glb` (`717,287` verts) and `dragon_unirig.glb` (`727,268` verts) at `$0.00` cloud spend.

## Key points

- **Lift arm clearance before auto-rigging armored silhouettes:** Hip/wrist clearance alone (`h = 0.45`) hides fused pauldron-to-breastplate bands (`0.0008-0.0014` at `h = 0.65..0.75`); gate base poses with `tools/base_pose_check.py` above `h = 0.70`.
- **Keep rigging byte-safe and local:** `tools/unirig_local.py` with `--require-same-shape` guarantees `0.000e+00` vertex error and `100%` UV preservation, and `tools/rig_anatomy.py` remaps joint names without altering GLB `BIN` buffers.
- **Pair DQS with welded-kNN smoothing and clavicle split:** At `-110 deg` shoulder elevation, preserve-volume DQS + `25%/75%` clavicle split + 3D welded-position Gaussian kNN smoothing cuts `>4x` spike edges by `84.5%` inside stock Blender `5.2.0 LTS`.
- **Level texture seams in 3D surface space, not UV space alone:** On fragmented multi-island heads (`3,497` islands), `surface3d` voxel seam levelling plus view harmonization cuts same-island owner steps by `66.2%` without breaking default SHA-256 reproducibility.
- **Verify cross-repo handoff end-to-end:** `armature_core.external_rig` and `armature_core.creature_arc` consume UniRig outputs from `facet` directly for both humanoid (`A1`) and quadruped (`dragon_hero`) assets with zero cloud cost.

## Studio relevance

`act`: Adopt the `facet` (`v0.9.0` + `#24`) and `armature` (`v0.6.2` + `#44`) local pipeline as the Charter Worlds 3D pre-production baseline for armored humanoids, textured characters, held props, and quadruped creatures, keeping `--require-same-shape`, DQS + welded-kNN skinning, `--seam-level surface3d`, and `prop_contact.py` enforced as regression gates.

## Claims

- [verified] [c-cw3d01] Horizontal X-slice clearance across Drell's axilla/pauldron band (`h = 0.65..0.75`) measured `0.0008-0.0014` on `_drell_apose_proxy.glb` (`201,360` verts) and `_drell_trueapose_proxy.glb` (`205,645` verts, despite `0.0477-0.0489` hip/wrist clearance at `h = 0.45`) while `_drell_wide_proxy.glb` (`211,579` verts) lifted arms above `h = 0.70`; local MIT `VAST-AI/UniRig` (`E:/AI-Models/unirig-env`, `tools/unirig_local.py` with Windows `bpy`-first DLL guard, `flash_attention_2 -> sdpa`, and scoped checkpoint allowlist) rigged `5/5` meshes (`drell_apose` `34` joints, `drell_trueapose` `28` joints, `drell_wide` `34` joints, textured `A1` `717,287` verts / `28` joints, quadruped `dragon_hero` `727,268` verts / `27` joints) at `100.0000%` `--require-same-shape` (`0.000e+00` vertex error, `100%` UV preservation) with `mixamo`/`armature` renaming via `tools/rig_anatomy.py` leaving `BIN` bytes untouched. (via: facet#24 and armature#44, 2026-12-19)
- [verified] [c-cw3d02] On the `-110 deg` `drell_wide` benchmark (`599,821` baked verts) inside stock Blender `5.2.0 LTS`, `tools/pose_rig.py --dqs --clavicle-split 0.25 --knn-smooth 2 --knn-k 24 --knn-sigma 0.010 --knn-radius 0.018` (3D welded-position Gaussian kNN weight smoothing with pure-NumPy 3D cell-list fallback, preserve-volume dual-quaternion skinning, and `25%/75%` clavicle split) cut `>4x` stretched spike edges by `84.5%` (`1,888 -> 292`) and reduced `p99.9` stretch from `6.499x` to `3.272x` in `14 s`. (via: facet#24 and armature#44, 2026-12-19)
- [verified] [c-cw3d03] On A1's `E69` head (`3,497` UV islands), 3D-adjacent texels (`<0.003` units) stepped `51.05 dRGB` across view owners on the same island (`49.26 dRGB` across all owner boundaries) vs `3.00 dRGB` within one owner; `tools/project_twins.py --harmonize-views --seam-level surface3d --head-front-bias 2.5 --head-blend --blend-power 3.0` cut same-island steps by `66.2%` (`51.05 -> 17.23 dRGB`) and all-boundary steps by `50.9%` (`49.26 -> 24.18 dRGB`) while keeping default invocation SHA-256 byte-identical. (via: facet#24 and armature#44, 2026-12-19)
- [verified] [c-cw3d04] Active-frontier 4-neighbor BFS in `tools/texpass_finalize.py --island-bounded` cut `4096x4096` flood runtime to `~21 s` (`max_diff == 0`), `texpass_iter.py commit --seam-sigma 16.0` on A1's E72 Stroke 1 cut stroke boundary steps by `36.4%` (`26.93 -> 17.12 dRGB`, `0.000000` delta on `1,425,925` pre-styled texels), and `tools/prop_mount.py` mounted a `1,150 mm` `prop_scale.py`-calibrated `longsword_hero.glb` into posed Drell's palm socket passing `tools/verify/prop_contact.py` (`min = 0.00000`, `contact_area = 0.015012 units^2` / `87.3 cm^2`). (via: facet#24 and armature#44, 2026-12-19)
- [verified] [c-cw3d05] `armature_core.external_rig` + `armature_core.creature_arc` (`armature#44`), `render_turnaround.py --ortho` (`RENDER_TURNAROUND_OK`), and 9-frame `stage_render.py` (`STAGE_RENDER_OK`) passed on both `a1_fullstack_unirig.glb` (`717,287` verts) and `dragon_unirig.glb` (`727,268` verts) at `$0.00` cloud spend. (via: facet#24 and armature#44, 2026-12-19)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/facet/pull/24 — `mcp-tool-shop-org/facet` PR `#24` (`v0.9.0` fixes, `tools/base_pose_check.py`, `tools/unirig_local.py`, `tools/rig_anatomy.py`, `tools/pose_rig.py` DQS + welded-kNN smoothing, `tools/project_twins.py --seam-level surface3d`, `tools/texpass_finalize.py --island-bounded`, `texpass_iter.py commit --seam-sigma 16.0`, and `tools/prop_mount.py`).
- [primary] https://github.com/mcp-tool-shop-org/armature/pull/44 — `mcp-tool-shop-org/armature` PR `#44` (`v0.6.2` handoff: `armature_core.external_rig`, `armature_core.creature_arc`, `render_turnaround.py --ortho`, and 9-frame `stage_render.py` verification on `a1_fullstack_unirig.glb` and `dragon_unirig.glb`).
- [primary] https://github.com/VAST-AI-Research/UniRig — MIT-licensed `VAST-AI/UniRig` local auto-rigging backbone.
