---
id: 2026-12-25-sprint91-collision-aware-glb-and-s88-s91-zero-clip-lock
title: "Sprint 91 & S88-S91 All-Parts Zero-Clip Lock: Collision-Aware GLB IK, 24-Bone Verlet Coat Drape, Moller-Trumbore Scanner, and 9/9 Director 5/5 PASS ($0.00)"
date: 2026-12-25
kind: finding
relevance: act
fields: [animation, 3d-graphics, character-rigging, geometry-processing, biomechanics, motion-capture]
tags: [armature, facet, charter-worlds, glb, collision-ik, garment-sim, moller-trumbore, zero-clip, hema, review-desk]
---

## Summary

Sprint 91 completed the `$0.00` commercial-clean humanoid swordplay and emotes pass and locked a full-body All-Parts Deformed-Triangle Zero-Clip cleanup across Sprints 88-91, earning **9/9 `5/5 PASS`** verdicts on the Director MP4 Review Desk (`review_ledger.json`, `96` cumulative clip reviews as of `2026-12-25T00:23:16Z`). Auditing all `36` passed, reassigned, and active clips across `17` GLBs with exact deformed-mesh Moller-Trumbore triangle intersection (`tools/armature_core/glb_clip_scanner.py`) caught real leg-through-coat, arm-through-coat, and wing-through-ankle clipping on `7` previously passed clips plus `2` positive controls that single-angle or upper-body-cropped inspections had missed. Repairing all `9` clips, retiring `S91_E03_warden_scan`, and verifying every reloaded GLB against full-body `FRONT / BACK / LEFT / RIGHT` 4-angle proof sheets permanently establishes the **All-Parts Deformed-Triangle Zero-Clip + 4-Angle Full-Body Proof** studio gate.

### 1. Sprints 88-91 Full-Body All-Parts Audit & 9/9 Director `5/5 PASS` Lock

- **Pre-Repair Exact Triangle Audit (`36` clips across `17` GLBs):**
  - **Already Verified Zero-Clip (`0-9` internal seam tris, zero external poke-through):** Sprint 89 Spider `v3` (`4/4` clips: `S89_M01_spider_ambush_v3`, `S89_M02_spider_patrol_v3`, `S89_M03_spider_aggro_v3`, `S89_M04_spider_lumber_v3` — all `0` tris), Sprint 90 Bronze Wyrm `v2` (`3/3`: `S01` `0`, `S02` `3` neck-seam, `S03` `0`), Sprint 90 Jackal & Gargoyle ground clips (`S90_Q01` `5`, `S90_Q02` `17` armpit seam, `S90_WB01` `9`), and Sprint 91 Steady Jog (`S91_R01_warden_jog_v11` `5` seam tris, `5/5 PASS`).
  - **Minor Borderline Seam / Thumb-Tip Grazing (zero leg-through-coat poke-through):** `S91_E01_warden_salute_v5` (`5/5 PASS`, intentional chest-fist salute contact + `2 mm` left thumb graze), `S91_E02_warden_sigh_v4` (`5/5 PASS`, `2 mm` thumb graze), Sprint 88 `v4/v5` Warden walks (`15-37` thumb-tip tris), Knight `W03/R03_v2` (`61-86` inner chainmail hem brush), and `S90_Q03/WB02` (`58-59` tight socket crease fold).
  - **Real External Clipping Caught & Repaired (`9/9` upgraded to `5/5 PASS` on `2026-12-25`):**
    1. `S91_C01_warden_guard_v12`: `171 -> 3` seam tris (`0` poke-through); purified `3,776` buckle/pouch + `36,172` coat-crease vertices and solved 24-bone radial coat drape (`57.6 / 66.2 mm` flare) while leaving `v11` upper body untouched.
    2. `S91_C02_warden_zornhau_v12`: `185 -> 0` tris; purified coat/buckles + 24-bone drape (`53.1 / 61.0 mm` flare), `v7` upper body untouched.
    3. `S91_C03_warden_parry_v12`: `182 -> 0` tris; purified coat/buckles + 24-bone drape (`70.8 / 81.4 mm` flare), `v11` upper body untouched.
    4. `S91_C04_warden_stagger_v12`: `95 -> 0` tris; purified coat/buckles + 3D Verlet drape (`0.0 mm` extra flare needed), `v11` upper body untouched.
    5. `S90_WB03_gargoyle_hover_v4`: `309 -> 0` wing-to-ankle tris across all `593` frames by widening the hover downstroke dihedral outside the hanging talons (`WB01` and `WB02` untouched).
    6. `S88_W05_warden_v6`: `68 -> 0` coat-leg / `0` arm-coat tris; upgraded in-place onto the 24-bone coat grid + purified buckles/crease + post-coat wrist clearance.
    7. `S88_W06_warden_v6`: `152 -> 0` coat-leg / `0` arm-coat tris; upgraded onto the 24-bone coat grid + cleared hunched arms outside front coat flaps.
    8. `S88_R03_warden_v6`: `124 -> 0` coat-leg tris; upgraded onto the 24-bone coat grid + purified buckles/crease (`10.4 / 12.0 mm` flare).
    9. `S88_R02_warden_v6`: `85 -> 0` coat-leg / `0` arm-coat tris; bound rigid shoulder pauldrons to `clavicle_{l,r}` + outward-from-hips back-hem sprint drape (`177.8 / 203.9 mm` flare).
  - **Retired Clip:** `S91_E03_warden_scan` (`v4..v11`) was formally dropped from `warden_sprint91_emotes_and_jog.glb` and the Review Desk catalog, locking the Sprint 91 canon at `7/7` `5/5 PASS` (`C01-C04_v12`, `E01_v5`, `E02_v4`, `R01_v11`).

### 2. Three Collision-Aware GLB Engineering Modules (`armature` `c1abd15`, `30/30` pytest)

- **Coupled Bimanual Self-Collision IK & Rigid Armor Skinning (`tools/armature_core/self_collision_ik.py`, `3,739` lines):**
  - `compile_parallel_arm_twist_bones` (`L147`) and `drive_parallel_arm_twist_leaves` (`L483`) prevent candy-wrapper forearm collapse under steep HEMA sword twists.
  - `solve_single_arm_swivel_dp` (`L741`), `build_outer_shell_clearance_cache` (`L955`), and `solve_c2_upper_envelope_box_qp` (`L1280`) keep elbow/wrist trajectories strictly outside outer torso and armor clearance envelopes with `C2`-smooth swivel continuity.
  - `relocate_wrist_pivots_to_bracer_cuff_mouth` (`L1939`), `purify_bracer_and_pauldron_weights_v11` (`L2027`), `solve_coupled_bimanual_sword_v11` (`L2631`), `apply_scapulohumeral_clavicle_follow_v11` (`L3270`), and `audit_v11_serialized_glb_roundtrip` (`L3495`) eliminate rigid bracer/pauldron shearing, lock 2-handed hilt grip coupling, drive natural scapulohumeral shoulder follow on `R01` steady jog, and verify every serialized GLB round-trip.
- **24-Bone Radial Verlet Coat Drape & Buckle/Crease Weight Purification (`tools/armature_core/garment_sim.py`, `1,458` lines):**
  - `compile_radial_coat_grid` (`L61`) upgrades legacy 12-bone skirts to a 24-bone radial coat grid, `purify_coat_and_buckle_weights` (`L367`) purifies `3,776` buckle/pouch and `36,172` coat-crease vertices so leg weights never drag hem geometry inward, `simulate_verlet_coat_grid` (`L641`) + `apply_targeted_coat_flap_inward_yield` (`L955`) + `enforce_zero_clip_coat_over_legs` (`L1159`) guarantee zero thigh/calf penetration through outer coat panels, and `attach_vrmc_springbone_extension` (`L1081`) emits standards-compliant `VRMC_springBone` metadata for downstream runtimes.
- **Exact All-Parts Deformed-Triangle Clipping Scanner (`tools/armature_core/glb_clip_scanner.py`, `631` lines):**
  - `ClipIntersectionReport` (`L32`), `classify_joint_to_part` (`L54`), `are_parts_anatomically_adjacent` (`L110`), `_moller_trumbore_segments_vs_tris` (`L153`), and `exact_triangle_pairs_intersect` (`L200`) evaluate the actual reloaded GLB linear-blend-skinned triangles across all non-adjacent part pairs (`legs <-> coat`, `arms/hands <-> coat/torso`, `limbs <-> limbs`, `wings <-> legs/tail`, `serpent coils`, and `non-foot floor clearance`) rather than relying on optimistic bone-capsule proxies.

### 3. Permanent Studio Verification Contract

1. **No Clip Ships Without Reloaded-GLB All-Parts Triangle Scanning:** Every exported GLB animation must run through `glb_clip_scanner.py` after reload (catching quantization, weight-normalization, or keyframe round-trip drift) across every non-adjacent body/garment pair.
2. **Mandatory 4-Angle Full-Body Visual Proof (`FRONT / BACK / LEFT / RIGHT`):** Every Director Review Desk submission must pass full-body 4-angle inspection with offending triangles highlighted in high-contrast neon magenta/cyan before review; single-camera previews and upper-body crops are permanently retired because they hid `68-309` triangle-pair poke-throughs behind skirts and wings.

## Key points

- **Exact deformed-triangle scanning (`glb_clip_scanner.py`) catches real visual defects that bone-capsule checks and single-angle previews miss:** Scanning `36` clips across `17` GLBs uncovered `68-309` intersecting triangle pairs on `7` previously passed clips, all now resolved to `0` external poke-through (`9/9` `5/5 PASS`).
- **Buckle/crease weight purification (`3,776 + 36,172` vertices) plus a 24-bone radial Verlet coat grid (`garment_sim.py`) solves rigid-armor and long-coat leg poke-through without disturbing approved upper-body swordplay:** `S91_C01-C04_v12` and `S88_W05/W06/R02/R03_v6` dropped from `68-185` clipping tri-pairs to `0` (`3` internal seam tris on `C01_v12`).
- **Four-angle full-body proof sheets (`FRONT / BACK / LEFT / RIGHT`) + reloaded-GLB scanning are now mandatory before Director Review Desk sign-off:** This contract locks Sprints 88-91 at `$0.00` cloud spend across all humanoid and multi-morphology creature assets.

## Studio relevance

`act`: Keep `glb_clip_scanner.py` and full-body 4-angle proof rendering as non-negotiable release gates across `armature` and `charter-worlds`, archive sanitized Sprint 88-91 audit telemetry in `rnd-data` and `readouts-internal`, and hold `armature v0.11.0` / `facet v0.12.1` public tags until Director release clearance.

## Claims

- [verified] [c-s9101] Running reloaded-GLB All-Parts Moller-Trumbore deformed-triangle scanning (`tools/armature_core/glb_clip_scanner.py`) across `36` Sprint 88-91 clips (`17` GLBs) caught `68-309` non-adjacent intersecting triangle pairs on `7` previously passed clips plus `2` polish controls (`S91_C01_v11: 171`, `S91_C02_v7: 185`, `S91_C03_v11: 182`, `S91_C04_v11: 95`, `S90_WB03_v3: 309`, `S88_W06_v1: 152`, `S88_R03_v1: 124`, `S88_R02_v2: 85`, `S88_W05_v1: 68`) while confirming `0` external poke-through on Sprint 89 Spider `v3` (`4/4` clips), Sprint 90 Bronze Wyrm `v2` (`3/3`), and `S91_R01_warden_jog_v11`. (via: `s88_s91_full_clipping_audit.md` and `glb_clip_scanner.py` reloaded-GLB audit, 2026-12-25)
- [verified] [c-s9102] Upgrading the 9 flagged clips with `3,776` buckle/pouch + `36,172` coat-crease weight purification, 24-bone radial Verlet coat draping (`garment_sim.py`), rigid shoulder pauldron clavicle binding, post-coat wrist clearance, and widened gargoyle hover wing dihedral reduced external poke-through to `0` across all 9 clips (`S91_C01_v12: 3` seam tris; `C02-C04_v12`, `WB03_v4`, `S88_W05/W06/R02/R03_v6`: `0`), verified by `30/30` passing unit tests on `armature` `c1abd15` and `9/9` `5/5 PASS` Director Review Desk sign-off (`review_ledger.json`, `96` reviews, `2026-12-25T00:23:16Z`). (via: `review_ledger.json` and `armature` `c1abd15` pytest + 4-angle proof sheets, 2026-12-25)
- [verified] [c-s9103] Coupling parallel forearm twist leaves, `C2` upper-envelope box-QP swivel clearance, bracer cuff-mouth wrist pivot relocation, and scapulohumeral clavicle follow (`tools/armature_core/self_collision_ik.py`) with `VRMC_springBone` radial garment constraints (`garment_sim.py`) locked `7/7` Sprint 91 humanoid combat/emote/jog clips at `5/5 PASS` (`E03` retired) at `$0.00` cloud spend. (via: `armature` `c1abd15` and Director Review Desk ledger, 2026-12-25)

## Sources

- [primary] https://doi.org/10.1080/10867651.1997.10487468 — Moller & Trumbore (1997), *Fast, Minimum Storage Ray-Triangle Intersection*, Journal of Graphics Tools 2(1):21-28 (exact ray/segment-vs-triangle kernel underlying `glb_clip_scanner.py`).
- [primary] https://github.com/vrm-c/vrm-specification/tree/master/specification/VRMC_springBone-1.0 — VRM Consortium `VRMC_springBone-1.0` glTF 2.0 extension specification (runtime spring-bone metadata emitted by `garment_sim.py`).
- [primary] https://registry.khronos.org/glTF/specs/2.0/glTF-2.0.html — Khronos glTF 2.0 specification (linear-blend skinning and animation channel round-trip invariants verified by `audit_v11_serialized_glb_roundtrip` and `glb_clip_scanner.py`).
- [primary] https://github.com/mcp-tool-shop-org/armature — `mcp-tool-shop-org/armature` repository housing `self_collision_ik.py`, `garment_sim.py`, and `glb_clip_scanner.py` (`feat/collision-aware-glb` `c1abd15`, `v0.11.0` tag held pending Director clearance).
- [primary] https://github.com/mcp-tool-shop-org/rnd-data — `mcp-tool-shop-org/rnd-data` public telemetry archive storing the sanitized Sprint 88-91 review ledger and clipping audit summary run (`charter-worlds--s88-s91-zero-clip-20261225`).
