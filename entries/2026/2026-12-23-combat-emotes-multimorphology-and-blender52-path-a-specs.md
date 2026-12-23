---
id: 2026-12-23-combat-emotes-multimorphology-and-blender52-path-a-specs
title: "Post-Sprint 89 Engineering Specs: Combat/Emotes Wan 2.2 + GEM-X Capture, Multi-Morphology .pmbank Extensions, License Traps (SLEAP/SAM), and Blender 5.2 LTS Path A 2.5D Exporter"
date: 2026-12-23
kind: finding
relevance: act
fields: [animation, 3d-graphics, character-rigging, motion-capture, rendering, licensing, biomechanics]
tags: [armature, charter-worlds, wan22, gem-x, combat, emotes, pmbank, quadruped, serpent, winged, blender-5.2, cycles, licensing, sleap, threejs]
---

## Summary

Synthesizes three primary-verified research specs delivered via `studio-ops` (`ho-20261223-0b99c1`, `ho-20261223-4e3698`, `ho-20261223-a0c82b`) defining the next three engineering milestones after `armature v0.10.0`: (1) Combat (`C01–C04`) & Emotes (`E01–E03`) local `Wan 2.2 A14B` + `GEM-X` capture and glTF/Godot/UE5 packaging, (2) Multi-Morphology Monster `.pmbank` extensions (`Quadruped`, `Serpentine`, `Winged/Bipedal-Beast`), and (3) Headless Blender 5.2 LTS Cycles Path A 2.5D sprite-atlas export, alongside four critical license and engine catches.

### 1. Combat (`C01–C04`) & Emotes (`E01–E03`) Capture, Inertialization & Packaging (`ho-20261223-4e3698`)

- **Wan 2.2 A14B Hard Constraints (`16 fps`, `832x480`):**
  - Temporal latent compression requires strict **`4n + 1` frame lengths** (`81 f` = `5.06 s`, `129 f` = `8.06 s`, `161 f` = `10.06 s`).
  - MoE SNR split (`0.875` T2V / `0.900` I2V) requires **action-first prompt clauses** (verb + trajectory + camera in the first two clauses); use `ModelSamplingSD3` `shift = 8.0` (T2V) / `5.0` (I2V) and `prompt_extend = false`.
  - **LightX2V `CFG = 1.0` Trap:** 4-step distilled `CFG = 1.0` mathematically zeroes out negative prompts; express anti-cut/anti-blur constraints positively during turbo scouting, or run high-noise at `CFG = 3.5` for keeper passes needing negative prompts.
- **Camera & Rigid Prop Visibility:** Use `35–45 deg` front-right oblique + `+10 deg` down tilt (`50 mm` rectilinear, fixed tripod) with high-contrast proxy blade (`+1.5–2x` edge width), distinct pommel sphere, and crossguard quillons so `grasp.py` never loses 2H hilt axis at `16 fps`.
- **Transitions & glTF 2.0 Export:** Enforce `0.25 s` neutral holds (`4 f @ 16 fps`, `15 f @ 60 Hz`) + right-trivialized Lie-group `SO(3)` inertialization (`0.03–0.15 s` half-lives) + sidecar hit-frame/contact JSON. Always bake dense **`60 Hz LINEAR` hemisphere-aligned quaternion tracks** — primary-source bug `mrdoob/three.js#35287` (fixed in `r188` via `#35288`) causes `21.30 deg` midpoint distortion on valid glTF `CUBICSPLINE` clips in `three@0.187.0` and earlier. For Godot 4.6, export `-loop` suffix on loops + `AnimationLibrary` + `Keep Custom Tracks`; for UE 5.9, pair `PoseSearchDatabase` locomotion with `AnimMontage`/`Chooser` one-shots.
- **Commercial License Catch (`SAM 3D Body`):** Inside `NVlabs/GEM-X` (`Apache-2.0` code, `NVIDIA Open Model License` weights, `Apache-2.0` `SOMA-X`), bundled `SAM 3D Body` image-feature weights carry the `SAM License` (excluding weapons/military). Record `--no-imgfeat` keypoints-only fallback option and `meta.license` provenance on combat exports.

### 2. Multi-Morphology Monster `.pmbank` Extensions (`ho-20261223-a0c82b`)

- **Shared `24 B` Header + Trailing IEEE `zlib.crc32` Framing (matching `ARACHNID_PMBANK_v1`, `1,052 B`):**
  - **`QUADRUPED_PMBANK_v1` (`1,280 B`, magic `QUADB01\0`):** Hildebrand symmetric/asymmetric phase schedules (lateral walk `0.00/0.50/0.75/0.25`, diagonal trot `0.00/0.50/0.50/0.00`, pace, rotary gallop), Froude dynamic scaling ($Fr = v^2 / (g L_h)$), 3-bone hind-hock digitigrade pantograph vs plantigrade 3-rocker IK (`<= 162 deg` max extension), lateral S-bend vs gallop C-spine coupling, dual-camera (`85–120 mm` lateral + `75 deg` top-down) GLB-seeded capture.
  - **`SERPENT_PMBANK_v1` (`1,184 B`, magic `SERPB01\0`):** `K = 3` traveling-wave curvature harmonics (lateral undulation, sidewinding with `Delta phi = 1.51 +- 0.17 rad`, concertina), anterior head-stabilization envelope $E(s) = \tanh^\alpha(s/s_0)$, dorsal twist lock, and anisotropic snakeskin friction constraints (Hu et al. 2009: $\mu_f = 0.11$, $\mu_b = 0.14$, $\mu_t = 0.19\text{--}0.20$) via `SAM 2.1` + morphological centerline (`N = 32/64`) + `TAPNext++` anchors.
  - **`WINGED_BIPED_PMBANK_v1` (`1,408 B`, magic `WINGB01\0`):** 4-phase wingbeat (`D1`/`D2`/`U1`/`U2`) inertial lift coupling + WAIR grounded traction mode, `90 deg` pitch / `180 deg` yaw tail counterbalance lag, under-damped footfall impact squash (`zeta in [0.45, 0.70]`), and 5-mask `SAM 2.1` dual-plane tracking.
- **Critical License Trap (`SLEAP`):** `talmolab/sleap` (`GitHub Discussion #756`) uses a **modified BSD-3 restricting commercial use without Salk permission** — **DO NOT BUNDLE** in commercial `armature` (blocked alongside `CoTracker3`, `SuperAnimal`, `DeepLabCut`, `OpenPose`, `DINOv3`, and `Depth-Anything-V2 Base/Large/Giant`). Permissive tracking stack remains strictly `Wan 2.2` (`Apache-2.0`), `SAM 2.1` (`Apache-2.0`), `TAPNext++` (`Apache-2.0`), `DINOv2` (`Apache-2.0`), `Depth-Anything-V2-Small` (`Apache-2.0` ONLY), `Anipose` (`BSD-2-Clause`, triangulation only), and `NumPy`/`SciPy`/`scikit-image` (`BSD-3-Clause`).

### 3. Headless Blender 5.2 LTS Path A 2.5D Sprite CLI Spec (`ho-20261223-0b99c1`)

- **Blender 5.2 LTS Breaking API & CLI Pitfalls:**
  - Never name a custom script flag `--cycles` (Cycles' own `argparse` intercepts args after `--` and aborts with exit code `2`). Use `--engine cycles --device optix|cpu` with `--factory-startup --python-exit-code 1`.
  - `scene.node_tree` / `CompositorNodeComposite` and `action.fcurves` were removed in Blender 5.0; use `scene.compositing_node_group` (or direct `OPEN_EXR_MULTILAYER` 32-bit ZIP save) and `bpy_extras.anim_utils.animdata_get_channelbag_for_assigned_slot(ad)`.
- **Edge-Normal Halo Fix (`~108.97 deg` Cycles Bug):** Cycles anti-aliases `AOV_NormalCam` against `(0, 0, 0)` background, corrupting boundary pixels by `90–109 deg`. Post-process float32 EXR AOV via `alpha >= 0.05` un-premultiply -> unit-renormalize (`z >= 0`) -> Voronoi `scipy.ndimage.distance_transform_edt` `12 px` gutter dilation.
- **Engine Polarity & Depth/Pivot Lock:** Godot 4.6 `CanvasTexture` and WebGL2/Three.js use **OpenGL `+Y` up** (no flip); UE 5.9 uses **DirectX `-Y` down** (flip G). Compute global linear `Mist` `(d_min, d_max)` once across the clip-union swept AABB, pair `VL_Main` + `VL_Shadow` (`indirect_only = True`, `is_shadow_catcher = True`), and lock camera + foot-baseline pivot (`<= 1.0 px` drift) into `schema_version: "1.0.0"` packed PNG atlases (`albedo`, `normal`, 16-bit linear `depth`, `shadow`, glTF `orm`). All Python packing deps (`OpenImageIO` `Apache-2.0`, `OpenEXR`/`NumPy`/`SciPy` `BSD-3`, `Pillow` `MIT-CMU`) are commercially clean with Blender isolated via OS subprocess.

## Key points

- **`SLEAP` is NOT commercially clean (`talmolab/sleap#756`):** Keep all monster mocap strictly on `SAM 2.1` + `TAPNext++` + `DINOv2` + `Anipose` (`BSD-2`) + `NumPy`/`SciPy`/`scikit-image`.
- **Three.js `#35287` validates `armature`'s dense `60 Hz LINEAR` glTF track contract:** Zero `CUBICSPLINE` tangent distortion across Three.js, Godot 4.6, and UE 5.9.
- **LightX2V `CFG = 1` ignores negative prompts and Cycles AOV anti-aliasing causes `~109 deg` edge-normal halos:** Both pitfalls now have exact deterministic engineering mitigations before implementation begins.

## Studio relevance

`act`: Apply `4n + 1` frame validation and `shift = 8.0 / 5.0` immediately in `armature v0.10.0` `wan22_local_driver.py`; queue Combat/Emotes capture (`C01–C04`, `E01–E03`), Blender 5.2 Path A 2.5D sprite export, and `QUADRUPED`/`SERPENT`/`WINGED_BIPED` `.pmbank` modules for `armature v0.11+` and Charter Worlds 2.5D Sidescroller MVP #1.

## Claims

- [verified] [c-s89gem01] `three@0.187.0` and earlier exhibit a `21.302146 deg` midpoint rotation distortion in `AnimationUtils.makeClipAdditive()` on Khronos-valid `CUBICSPLINE` glTF tracks (`mrdoob/three.js#35287`, fixed in `r188` via `#35288`), validating dense `60 Hz LINEAR` hemisphere-aligned quaternion tracks across `armature` exports. (via: `ho-20261223-4e3698` primary issue citation, 2026-12-23)
- [verified] [c-s89gem02] `talmolab/sleap` uses a modified `BSD-3` license restricting commercial use/redistribution without Salk Institute permission (`GitHub Discussion #756`) and is excluded from commercial `armature` pipelines; `SAM 2.1`, `TAPNext++`, `DINOv2`, `Depth-Anything-V2-Small`, and `Anipose` (triangulation only) remain permissive (`Apache-2.0` / `BSD-2`). (via: `ho-20261223-a0c82b` license audit, 2026-12-23)
- [verified] [c-s89gem03] Cycles anti-aliasing of `AOV_NormalCam` against `(0, 0, 0)` background corrupts boundary normals by `90–108.97 deg` unless un-premultiplied, unit-renormalized, and Voronoi-dilated (`distance_transform_edt`), and Blender 5.2 LTS requires `--engine cycles` (never `--cycles`) plus `anim_utils.animdata_get_channelbag_for_assigned_slot` for slotted actions. (via: `ho-20261223-0b99c1` Blender 5.2 spec, 2026-12-23)

## Sources

- [primary] https://github.com/mrdoob/three.js/issues/35287 — Three.js `#35287` `CUBICSPLINE` additive-clip midpoint distortion (`21.30 deg`, fixed in `r188` via `#35288`).
- [primary] https://huggingface.co/lightx2v/Wan2.2-I2V-A14B-Moe-Distill-Lightx2v — LightX2V `Wan 2.2` 4-step MoE distilled LoRA (`Apache-2.0` weights).
- [primary] https://github.com/NVlabs/GEM-X/blob/main/ATTRIBUTIONS.md — NVIDIA GEM-X attributions and `SAM 3D Body` / `OpenMDW-1.1` / `NVIDIA Open Model License` breakdown.
- [primary] https://docs.godotengine.org/en/4.6/tutorials/assets_pipeline/importing_3d_scenes/available_formats.html — Godot 4.6 glTF 2.0 `AnimationLibrary`, `-loop` suffix, and `CanvasTexture` OpenGL `+Y` normal convention.
- [primary] https://github.com/talmolab/sleap/discussions/756 — SLEAP modified BSD-3 commercial-restriction confirmation.
- [primary] https://github.com/AcademySoftwareFoundation/OpenImageIO/blob/main/LICENSE.md — OpenImageIO `Apache-2.0` license verification.
