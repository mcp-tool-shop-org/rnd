---
id: 2026-12-20-charter-worlds-7-lanes-gate-b7-c3-and-releases
title: "Charter Worlds 7-Lane Release Wave: Gate B7 RTX 5090 Real-Boundary Catches, Gate C3 Armature Handoff, and facet v0.11.0 / armature v0.8.0"
date: 2026-12-20
kind: finding
relevance: act
fields: [3d-graphics, character-rigging, pbr-rendering, asset-pipelines, animation, scientific-instrumentation]
tags: [facet, armature, charter-worlds, gate-b7, gate-c3, unirig, trellis, pbr, glass-transmissive, preflight, release]
---

## Summary

All seven new Charter Worlds asset lanes (`architecture_kit`, `environment_prop`/`foliage`, `vehicle_ship`, `multi_limb_exotic`, `hero_face_hands`, `wearable_modular`/`transparent_pbr`, and `pbr_lookdev`) were exercised end-to-end on local hardware (`$0.00` cloud spend, RTX 5090, Blender `5.2.6 LTS`, `nvdiffrast` blocked) across Gate B7 (`8/8` `charter_preflight.py --require-uv` passes) and Gate C3 (`armature` `external_rig` + `creature_arc` C1 playback). Six real-boundary defects invisible to unit tests were caught and fixed in `facet#30` (`v0.11.0`), both public releases and Starlight handbooks deployed live (`facet v0.11.0` + Pages, `armature v0.8.0` + Pages), and three geometry/decimation limits were honestly deferred to `v0.11.1`.

### Gate B7: Eight Real RTX 5090 GLBs (`--require-uv` PASS, `$0.00` Cloud Spend)

- **`lane7_architecture_kit`:** `84,000` verts, exact `2.0 x 2.5 x 0.5 m` snap on `0.5 m` grid (`max_ext_err=0.0`, `max_piv_err=0.0`), `0` overlapped UV2 texels (`59,725` covered), `_COL` `228` tris, `LOD0/1/2` `28k / 12.6k / 5.6k` (preflight drift `0.002418 / 0.006331`; raw LOD gen `6.8e-05`), `4096x4096` ORM (`orm_std_g=0.355496`, `orm_std_b=0.237294`) + Sobel normal.
- **`lane8a_environment_prop`:** `91,628` verts, `0.901 x 1.05 x 0.948 m`, default `mesh_clean` PASS (`95.27%` dom preserved iron mooring ring), `_COL` `96` tris, `LOD0/1/2` `80k / 36k / 16k` (preflight drift `0.007431 / 0.013671`; raw LOD gen `0.011134 / 0.016068`).
- **`lane8b_foliage`:** `77,769` verts, `5.077 x 4.540 x 4.658 m`, cleaned with `--max-vert-frac 0.10 --max-area-frac 0.08 --min-dominant-area-frac 0.70` (`4,854` detached needle clusters, `93.81%` dom kept, `923,689` faces), `COLOR_0` wind weights on all `77,769` verts, `LOD0/1/2` `35k / 15.75k / 7k` (preflight drift `0.006012 / 0.007382`; raw LOD gen `0.002909 / 0.006724`).
- **`lane9_vehicle_ship`:** `78,856` verts, `3.944 x 7.104 x 8.021 m`, cleaned with `--max-vert-frac 0.07 --max-area-frac 0.03` (`1,694` interior splinter specks pruned, `95.09%` dom), analytic mast (`6.807 m`, `36` tris) + catenary ropes (`600` tris) + billowing sail (`256` tris) with `4` UV-bearing primitives, `6/6` `socket_*` nodes, and `5` `_COL` hulls (`74` tris).
- **`lane10_multi_limb_exotic`:** `748,897` verts, `39` joints (`arachnid`, `5` spine/tail, `12` leg chains). Default `mesh_clean` halted (`removed_vert_frac=0.511996`, `removed_area_frac=0.446299`, `needles_pruned=421`, `needle_faces=474,892`, `dom=99.94%`); relaxed clean pruned ~85% of the vertical stalactite curtain with all 8 legs intact, but UniRig re-rigged the cleaned mesh to `50` joints with `27` joints grouped inside the `bone_4` subtree (`26` descendants, `6` direct children), so Gate B7 kept the `39`-joint / `12`-chain raw rig for preflight and Gate C3.
- **`lane11_hero_face_hands`:** `701,713` verts, `52` joints with all `30` phalanges (`finger_{l,r}_{thumb..pinky}_{0..2}`). Raw UniRig left `finger_l_ring_2` unweighted (`finger_l_ring_0=1310`, `finger_l_ring_1=432`, `finger_l_ring_2=0`); opt-in `hand_face_rig.py --repair-distal-tip-weights` transferred `151` outermost vertices (`finger_l_ring_1 -> finger_l_ring_2`) to reach `30/30` weighted phalanges while keeping default gates strict, alongside `jaw`, `socket_eye_l`, `socket_eye_r`, and `6` localized morph targets (`blink_l 0.010154`, `blink_r 0.011337`, `jaw_open 0.026883`, `smile 0.01733`, `frown 0.014731`, `brow_up 0.013925`).
- **`lane12a_transparent_pbr`:** Full-resolution (`--target-tris 0`) open-frame chapel lantern at `828,191` verts (`0.161 x 0.36 x 0.141 m`, `prop` sidecar `0.36 m`), cleaned with `--min-dominant-area-frac 0.80` (separate inner brass burner yielded `dom=87.33%`), `2` UV primitives, `opaque` + `glass_transmissive` cylinder enclosing **`95,450` interior vertices**, real `4096x4096` ORM (`orm_std_g=0.197689`, `orm_std_b=0.329693`) + Sobel normal.
- **`lane12b_wearable_modular`:** Full-resolution (`--target-tris 0`) hollow T-face barbute helmet at `696,608` verts (`0.232 x 0.28 x 0.272 m`), default `mesh_clean` PASS (`99.54%` dom), stamped `wearable_bind_mode: "rigid_socket"`, `target_bone: "head"`, `clearance_envelope: [0.085, 0.105, 0.095]`, `cavity_intrusion: 0.0`.

### Six Real-Boundary Fixes Landed in `facet v0.11.0` (`#30`, `da6e941`)

1. `tools/kit_prepare.py`: updated stale `_blender_lod.py` invocation flags (`--glb`, `--out-lod1`, `--out-lod2`).
2. `tools/charter_preflight.py`: widened `LEG_CHAIN_RE` / `ARM_CHAIN_RE` to accept `rig_anatomy.py`'s `leg_<idx>_<l|r>_<seg>` and `arm_<idx|upper|lower>_<l|r>_<seg>` names.
3. `tools/pbr_material_pack.py`: emitted `[0,1]` `TEXCOORD_0` on synthetic `quad` / `cylinder` transmissive glass primitives.
4. `tools/ship_rig.py`: emitted `[0,1]` `TEXCOORD_0` on `ship_mast`, `ship_rigging_ropes`, and `ship_sail` (excluding `_COL` hulls).
5. `tools/verify/lookdev_sheet.py`: hid `*_COL` / `*_COL_*` collision hulls during neutral-HDRI PBR rendering.
6. `tools/hand_face_rig.py`: normalized integer `WEIGHTS_0` in `_head_vertex_mask` and added opt-in `--repair-distal-tip-weights`.

### Gate C3: `facet v0.11.0` -> `armature v0.8.0` (`#46`, `841b68c`, Blender `5.2.6 LTS`)

- `lane9_vehicle_ship`: `socket_asset`, `6/6` `socket_*` nodes (`has_charter_socket_flag: true`), `ship_gentle_roll` symmetric C1 wave (`f0=0`, `f6=+0.0305385z`, `f12=0`, `f18=-0.0305385z`, `f24=0`).
- `lane10_multi_limb_exotic`: `creature_multi_limb`, `arachnid`, `39j` (`5` spine + `33` legs), `BIN` SHA-256 identical (`0f9e92520344eae8dbe59b328431c80ce163d939751803b99fb679ecf8d602e9`), `json_pad_only_0x20: true`; Blender `5.2.6 LTS` `arachnid_skitter` smoke `PASS` (`38` matched bones, `25` frames, `0` NaN, `max_mid_angle_deg: 15.9912`, `max_endpoint_angle_deg: 0.0`).
- `lane11_hero_face_hands`: `armature_sitelist`, `52j`, `30/30` phalanges (`facet`), `jaw` + `socket_eye_{l,r}`, `6` morph targets, `BIN` SHA-256 identical (`0951000e98f7d6fa33f304bff8da909eb6e0709379761698ac15e87aba7ccdd9`), `json_pad_only_0x20: true`; Blender `5.2.6 LTS` `idle_breathe` smoke `PASS` (`5` matched bones, `25` frames, `0` NaN, `max_mid_angle_deg: 3.85`, `max_endpoint_angle_deg: 0.0`).
- `lane12b_wearable_modular`: `socket_asset`, `0j`.

### Public Releases & Starlight Handbooks Deployed

- **`facet v0.11.0`:** PR `#30` (`da6e941`), release run `50573664490` (PyPI `facet-mcp==0.11.0`, npm `@mcptoolshop/facet@0.11.0`, Official MCP Registry OIDC, immutable GitHub Release `v0.11.0` with `10` assets); site/handbook PR `#31` (`3ad3fb3`), GitHub Pages run `50576978786`.
- **`armature v0.8.0`:** PR `#47` (`2dbca16`; Python `3.13` Linux CI `8,615 passed, 132 skipped`, `83.23%` line coverage; `-O` `1,117 passed, 8 skipped`), release run `50576304372` (`verify` `49m7s`, npm `@mcptoolshop/armature-studio@0.8.0` with provenance, PyPI `armature-studio==0.8.0` with digital attestations); site/handbook PR `#48` (`645c0c9`), GitHub Pages run `50579335627`.

## Key points

- **Real-asset Gate B7 caught six bugs unit tests missed:** Stale LOD CLI flags, anatomy regex mismatch, missing `TEXCOORD_0` on synthetic glass/ship primitives, visible `*_COL` hulls in lookdev sheets, integer `WEIGHTS_0` normalization, and unweighted neural distal phalange tips (`finger_l_ring_2=0`).
- **Keep default gates strict and repair opt-in:** `--repair-distal-tip-weights` recovered `151` vertices cleanly to achieve `30/30` weighted phalanges without weakening default `hand_face_rig.py` checks.
- **Full-resolution PBR avoids UV-delimited decimation seams:** On `lane12a` (`828,191` verts) and `lane12b` (`696,608` verts), skipping decimation (`--target-tris 0`) eliminated close-up UV-delimited micro-seams seen on dense decimated kits/props.
- **Preserve raw `BIN` bytes across `facet -> armature`:** Gate C3 verified identical `BIN` SHA-256 digests, `0x20`-only 4-byte JSON padding, and zero non-finite bone matrices in Blender `5.2.6 LTS` across both `arachnid_skitter` and `idle_breathe`.
- **Three honest limits deferred to `v0.11.1`:** TRELLIS.2 vertical stalactite curtains under thin splayed arachnid limbs (and `50j` `bone_4` hub grouping after relaxed cleanup), strict `--require-same-shape` vertex-equality rejections on ~0.1–1.0% UV/normal seam splits, and UV-delimited decimation micro-seams on dense kits/props.

## Studio relevance

`act`: Use `facet v0.11.0` (`da6e941`) and `armature v0.8.0` (`2dbca16`) as the active Charter Worlds 7-lane production baseline, keeping `--require-uv`, full-res `--target-tris 0` for hero/PBR/wearable assets, opt-in `--repair-distal-tip-weights` when neural leaf tips drop out, and `bin_sha256` immutability enforced. Queue `v0.11.1` solely for arachnid stalactite cleanup, seam-tolerant shape checks, and kit decimation micro-seams, plus a Director zoom ruling on a textured posed hero holding a mounted prop.

## Claims

- [verified] [c-cw7l01] Gate B7 produced `8/8` `charter_preflight.py --require-uv` passing GLBs at `$0.00` cloud spend on an RTX 5090 with Blender `5.2.6 LTS` and `nvdiffrast` blocked (`lane7` `84,000` verts exact `2.0x2.5x0.5 m` `0.5 m` snap and `0/59,725` UV2 overlap, `lane8a` `91,628` verts `1.05 m` `LOD0/1/2 80k/36k/16k`, `lane8b` `77,769` verts `4.54 m` `COLOR_0` wind weights, `lane9` `78,856` verts `8.02 m` `6/6` sockets `5` `_COL` hulls, `lane10` `748,897` verts `39j` arachnid `12` leg chains, `lane11` `701,713` verts `52j` `30/30` phalanges `6` morphs, `lane12a` `828,191` verts `95,450` `glass_interior_verts`, `lane12b` `696,608` verts `rigid_socket -> head` `cavity_intrusion=0.0`). (via: facet#30 and Gate B7 receipts, 2026-12-20)
- [verified] [c-cw7l02] Exercising real RTX 5090 assets caught six integration defects fixed in `facet#30` (`da6e941`): stale `_blender_lod.py` CLI flags in `tools/kit_prepare.py`, `LEG_CHAIN_RE`/`ARM_CHAIN_RE` mismatch in `tools/charter_preflight.py`, missing `TEXCOORD_0` on synthetic glass primitives (`tools/pbr_material_pack.py`) and ship rigging (`tools/ship_rig.py`), visible `*_COL` hulls in `tools/verify/lookdev_sheet.py`, and integer `WEIGHTS_0` handling plus opt-in `--repair-distal-tip-weights` in `tools/hand_face_rig.py` (transferring `151` vertices from `finger_l_ring_1` to unweighted `finger_l_ring_2`). (via: facet#30 and lane11_handface.json, 2026-12-20)
- [verified] [c-cw7l03] Gate C3 (`armature#46`, `841b68c`) verified `BIN` SHA-256 identity, `0x20`-only JSON chunk padding, and Blender `5.2.6 LTS` C1 playback with `0` non-finite matrix entries on `lane9` (`ship_gentle_roll` `±0.0305385z`), `lane10` (`arachnid_skitter`, `38` matched bones, `max_mid_angle_deg: 15.9912`, `BIN` `0f9e9252...602e9`), and `lane11` (`idle_breathe`, `5` matched bones, `max_mid_angle_deg: 3.85`, `BIN` `0951000e...ccdd9`). (via: armature#46 and gate_c3_receipt.json, 2026-12-20)
- [verified] [c-cw7l04] Public releases and Starlight handbooks deployed live via OIDC and GitHub Pages: `facet v0.11.0` (`#30` `da6e941`, release run `50573664490`, site `#31` `3ad3fb3`, Pages `50576978786`) and `armature v0.8.0` (`#47` `2dbca16`, `8,615 passed / 132 skipped`, `83.23%` line coverage, release run `50576304372`, site `#48` `645c0c9`, Pages `50579335627`). (via: GitHub Actions runs 50573664490, 50576978786, 50576304372, 50579335627, 2026-12-20)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/facet/pull/30 — `facet v0.11.0` release PR (`da6e941`, 6 real-boundary fixes + `T115`–`T120`).
- [primary] https://github.com/mcp-tool-shop-org/facet/releases/tag/v0.11.0 — Immutable GitHub Release (`50573664490`, PyPI `facet-mcp==0.11.0`, npm `@mcptoolshop/facet@0.11.0`, MCP Registry OIDC).
- [primary] https://github.com/mcp-tool-shop-org/facet/pull/31 — `facet v0.11.0` landing page and Starlight handbook update (`3ad3fb3`, Pages `50576978786`).
- [primary] https://github.com/mcp-tool-shop-org/armature/pull/46 — Wave 3 `C1`+`C2` exotic rig, hero hand/face/morph, socket-asset, and `bin_sha256` immutability PR (`841b68c`).
- [primary] https://github.com/mcp-tool-shop-org/armature/pull/47 — `armature v0.8.0` release PR (`2dbca16`, Python `3.13` Linux CI `8,615 passed, 132 skipped`, `83.23%` line coverage).
- [primary] https://github.com/mcp-tool-shop-org/armature/releases/tag/v0.8.0 — GitHub Release (`50576304372`, npm `@mcptoolshop/armature-studio@0.8.0`, PyPI `armature-studio==0.8.0`).
- [primary] https://github.com/mcp-tool-shop-org/armature/pull/48 — `armature v0.8.0` landing page and Starlight handbook update (`645c0c9`, Pages `50579335627`).
