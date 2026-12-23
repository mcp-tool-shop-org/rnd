---
id: 2026-12-22-closed-loop-omni-3d-lift-and-procedural-pmbank
title: "Closed-Loop Video-to-3D-to-Math Locomotion: Gemini Omni 1.2 Flash Polish, Local RTX 5090 NVlabs/GEM-X SOMA77 Lift, 10-Finger Sword Lock, and 1,584-Byte .pmbank Distillation"
date: 2026-12-22
kind: finding
relevance: act
fields: [animation, 3d-graphics, character-rigging, motion-capture, biomechanics, procedural-generation]
tags: [armature, facet, charter-worlds, gem-x, soma-x, gemini-omni, mocap, pmbank, troje-fourier, grasp, swordplay, locomotion]
---

## Summary

Following Sprint 86 procedural graduation (`8/8` real-asset certification for Heavy Plate Knight and 8-leg Arachnid, plus closed-form 5-finger cylindrical grasp math in `tools/armature_core/grasp.py`), Sprint 87 established a license-clean hybrid locomotion pipeline for humanoid characters and proved a complete closed-loop **Video Polish -> Local 3D Skeleton Lift -> Rig Retarget + 10-Finger Lock -> `1,584 B` Procedural Math Database** flow at `$0.00` GPU/cloud spend on a single Windows 11 RTX 5090 (`sm_120`).

### 1. Sprint 86 Round-3 Closeout & Why Humanoid Walks Pivoted to Hybrid Mocap

- **Retained Procedural Wins (`sprint86_graduation/`):** `colossus_plate_sprint86_multiclip.glb` (`2.15 m` heavy armored march with Froude landmark scaling and curved gauntlets) and `arachnid_8leg_sprint86_multiclip.glb` (`1.05 m/s` predatory 8-leg stalk at `0.00022 mm` claw slip) passed Director visual review and remain the production standard for armored colossi and non-humanoid creatures.
- **Humanoid Walk & Sword Lesson:** Pure hand-authored sine/polynomial biped walks consistently read as rigid ("carefully walking on slippery ground", lacking organic heel-roll flow), and uncollided right-hip procedural sword targets caused `upper_arm_l`/`forearm_l` to clip the ribcage. Humanoid locomotion therefore pivoted to **real human motion (optical mocap or video-lifted polish) for the 90% organic flow + closed-form kinematics (`grasp.py` + `mocap_glb_retarget.py`) for the 10% exact hardware/mesh constraints** (`0 mm` floor lock, rigid leather boot sole, coaxial medial palms, 3D torso/pouch clearance, and `0.000 mm` 10-finger weapon lock).

### 2. Sprint 87 Hybrid License-Clean 3D Mocap Discovery

- **Bit-Identical 65-Bone UE5/Quaternius Skeleton Across 3 Clean Libraries:** Inspection of `KinemIQ` (`CC0 1.0`, Quaternius UAL, 35 GLB clips), `100STYLE` (`CC BY 4.0`, `Neutral_FW.glb`, `Proud_FW.glb`), and `CMU Mocap` (`NSF EIA-0196217`, `02_07-swordplay.glb`, `02_08-swordplay.glb`) measured `0.0000 m` bind position difference and `0.000003` bind rotation difference across all 65 bones — unlocking 3,600+ real human clips through a single pure-MIT retargeter (`tools/armature_core/mocap_glb_retarget.py`).
- **Four Real-Boundary Fixes Caught by Director Visual Review:**
  1. `100STYLE` back-of-hand-forward T-pose artifact fixed via `G.solve_medial_palm_alignment` coaxial forearm roll (`0.000 deg` wrist hook, thumbs forward).
  2. `100STYLE` sideways right-heel whip at toe-off eliminated via anatomical Fick turnout clamp (`2.5–8.5 deg` outward relative to pelvis heading on walks; `±65 deg` unlocked on combat).
  3. `KinemIQ` floppy empty-boot toes and hunched spine eliminated via semi-rigid leather boot MTP (`0 deg` rigid in air/heel-strike, single-sided `<= 22 deg` ball flex on push-off, shod `[-30, +15] deg` pitch saturation) plus `-8 deg` upright spine extension.
  4. `CMU 02_07` narrow-footed pickaxe chop replaced by wide-stance martial footwork + closed-form 5-finger (`mode="sword_1h"`, knuckle-aligned edge) and 10-finger (`mode="sword_2h"`, coaxial forearm handshake) cylindrical grip locks.

### 3. Closed-Loop Proof: Gemini Omni 1.2 Flash -> Local `NVlabs/GEM-X` -> Live 3D Rig + `1,584 B` `.pmbank` Math

- **Native Windows 11 Blackwell Stack (`$0.00`):** Installed `NVlabs/GEM-X` (`Apache-2.0`, `2026-10-21` release — zero SMPL/SMPL-X, zero SAM-3D-Body, zero Detectron2, zero WSL) + `py-soma-x==0.3.3` + ungated `nvidia/GEM-X` & `nvidia/SOMA-X` weights + OpenMMLab `yolox_humanart.onnx` in isolated `E:/AI-Models/gemx-env` (`torch 2.11.0+cu128`, `Warp 1.20.1`, RTX 5090 `sm_120`).
- **SOMA77 Direct Skeleton Alignment:** `SOMA77` rest bind pose uses the exact same canonical coordinate convention as glTF/UE5 (`+X` Left, `+Y` Up, `+Z` Forward, palms `-Y` Down) and maps 1-to-1 across all 30 body/hand/foot bones consumed by `mocap_glb_retarget.py`.
- **Measured 4-Clip Lift (`gem-infer motion-video --task body --camera-mode static --postprocess`, `4m 06s` total on RTX 5090):**
  - SOMA Contact/CCD-IK reduced mean contact foot speed from `0.314 m/s` raw to `0.051 m/s` (`0.034 m/s` median) and recovered linear walking translation (`1.530–1.938 m`) from dolly-tracked clips; `load_gemx_soma_npz` levels static-camera ground pitch (`~4.1 deg`), aligns heading to `+Z`, and resamples `30 Hz -> 60 Hz` with cubic splines + hemisphere SLERP + Savitzky-Golay smoothing.
  - **2H HEMA Swordplay (`omni_sword_2h_1035.mp4`, `5.43 s`, `327` frames @ `60 Hz`):** Wide shoulder-width stance (`0.42–0.52 m` foot width), continuous hand-to-hand blade vector (`min dot = 0.9574`, `0` flips across low guard -> overhead Zornhau/Vom Tag -> high Ox/Pflug -> low Alber guard), **`654/654` (`100%`) exact closed-form 10-finger grip frames**, **`0.0000 mm` solver / `0.0005 mm` Blender pommel lock**, `sole_min_y` in `[-0.21, +0.28] mm`, and `+7.0 / +21.8 mm` arm-to-trunk margin. Director verdict: **"fantastic"**.
  - **Reverse-Engineered Procedural Math Bank (`warden_omni_walk_v86.pmbank`):** `distill_walk_clip_to_pmbank_v86` auto-detected a clean `1.2833 s` (`93.5 spm`) full stride cycle from `omni_walk_kinemiq_lifted`, encoded 40 Froude-normalized task-space & `SO(3)` Lie-algebra channels into **`40 x 17` Troje `K = 8` FP16 Discrete Fourier Harmonics**, and packed a CRC32-verified (`0xd6cd5b4f`) **`1,584 B`** SIMD-aligned `v0x0086` `.pmbank`.
  - **Pure-Math Reconstruction Fidelity (`synthesize_walk_from_pmbank_v86`, zero neural net / zero source clip at runtime):** **`0.13 deg` joint-rotation RMSE**, **`2.02 mm` ankle task-space RMSE**, **`17.45 mm` 15-joint full-body 3D RMSE**, `+61.6 mm` hip-pouch clearance, and `C^inf` seamless looping.

### 4. Honest Limit & Next-Phase Direction

- **Garbage-In Fidelity on Walks:** Because `GEM-X` tracks the Omni video so faithfully, polishing a faulty base walk with a generic "polish" prompt preserved underlying walk flaws in the lifted skeleton.
- **Next-Phase Workflow (Post `facet v0.12.0` / `armature v0.9.0` Release):** Author targeted biomechanical Gemini Omni 1.2 Flash prompts (explicit stride length, heel-to-toe roll, arm swing clearance, static camera, banner-free single-move clips via Paid AI Studio API for commercial rights) to generate clean libraries of walks, runs, 1H/2H swordplay, and emotes, lifting each locally on RTX 5090 into Froude-transferable `1,584 B` `.pmbank` movement canons.
- **Licensing Boundary:** `NVlabs/GEM-X` weights (`NVIDIA Open Model License`) stay strictly local on the workstation and are never bundled into MIT `armature-studio` packages; `armature_core.mocap_glb_retarget` ships pure MIT Python (`numpy`, `scipy`, `pygltflib`) consuming `.npz` world-transform arrays.

## Key points

- **Video-model motion polish + local 3D lift + closed-form hand/boot constraints solves humanoid performance:** Video diffusion supplies natural martial footwork, torso coil, and guard flow; `NVlabs/GEM-X` lifts it to 3D `SOMA77` locally at `$0.00`; `armature_core.grasp` + `mocap_glb_retarget` lock all 10 fingers (`0.0005 mm`) and boot soles (`< 1 mm`) with zero ribcage clipping.
- **40-channel Troje `K = 8` Fourier distillation compresses a lifted walk into `1,584 B` at `0.13 deg` / `2.02 mm` RMSE:** Runtime games execute pure deterministic Froude-scalable procedural math with zero neural network overhead.
- **Input prompt quality is now the sole walk bottleneck:** Explicit biomechanical Omni prompting on clean static-camera single-move renders replaces generic "polish" prompts for the upcoming walk/run/combat/emote catalog pass.

## Studio relevance

`act`: Solidify `facet v0.12.0` (`character_backends`, `pbr_calibrate`, `albedo_delight`, `rigid_armor_weights`, `cumesh_preflight`) and `armature v0.9.0` (`rig_audit`, `pose_check`, closed-form `grasp`/`grasp_gltf`, Sprint 86 `so3_flow_and_inertializer`/`gltf_multiclip_baker`/`sprint86_pose_compiler`, and `mocap_glb_retarget` `SOMA77` loader + `1,584 B` `.pmbank` distiller/synthesizer), ship full treatments + README translations, and then begin the multi-style walk, run, swordplay, and emote `.pmbank` production sprint.

## Claims

- [verified] [c-omni01] `KinemIQ` (`CC0 1.0`), `100STYLE` (`CC BY 4.0`), and `CMU Mocap` (`NSF EIA-0196217`) share a bit-identical 65-bone UE5/Quaternius T-pose skeleton (`0.0000 m` bind position diff, `0.000003` rotation diff), and `SOMA77` (`py-soma-x==0.3.3`) uses the identical canonical glTF `+X` Left / `+Y` Up / `+Z` Forward convention across all 30 body/hand/foot retarget joints. (via: `mocap_glb_retarget.py` and `omni_*_soma77.npz` inspection, 2026-12-22)
- [verified] [c-omni02] Local RTX 5090 `NVlabs/GEM-X` (`gem-infer motion-video --task body --camera-mode static --postprocess`) lifted a `5.43 s` Gemini Omni 1.2 Flash 2H HEMA swordplay clip into `warden_hero_omni_lifted.glb` with continuous blade axis (`min dot = 0.9574`), `654/654` (`100%`) exact closed-form 10-finger cylindrical grip frames, `0.0000 mm` solver / `0.0005 mm` Blender pommel error, `[-0.21, +0.28] mm` boot-sole floor range, and `+7.0 / +21.8 mm` arm-to-trunk clearance. (via: `warden_omni_lift_report.json` and `warden_omni_to_rig_and_math_proof.mp4`, 2026-12-22)
- [verified] [c-omni03] `distill_walk_clip_to_pmbank_v86` compressed a `1.2833 s` (`93.5 spm`) lifted Omni walk into a CRC32-verified (`0xd6cd5b4f`) `1,584 B` `v0x0086` `.pmbank` (`40 x 17` Troje `K = 8` FP16 harmonics) whose pure-math `synthesize_walk_from_pmbank_v86` reconstruction matched the lifted skeleton at `0.13 deg` joint-rotation RMSE, `2.02 mm` ankle task-space RMSE, `17.45 mm` 15-joint full-body 3D RMSE, and `+61.6 mm` hip-pouch clearance with zero neural network or source clip at runtime. (via: `warden_omni_walk_v86.pmbank` and `warden_omni_lift_report.json`, 2026-12-22)

## Sources

- [primary] https://github.com/NVlabs/GEM-X — NVIDIA GEM-X (`Apache-2.0` code; `2026-10-21` release supporting native body motion video lift to `SOMA77` with Contact/CCD-IK postprocessing).
- [primary] https://huggingface.co/nvidia/SOMA-X — NVIDIA SOMA-X v0.3.3 parametric body/skeleton runtime assets (local-only workstation lift; never bundled in MIT repos).
- [primary] https://github.com/mcp-tool-shop-org/armature — `armature` repository (`tools/armature_core/grasp.py`, `so3_flow_and_inertializer.py`, `mocap_glb_retarget.py`).
- [primary] https://github.com/mcp-tool-shop-org/facet — `facet` repository (`v0.12.0` character backend registry, PBR calibration, albedo delighting, rigid armor weighting, and Blackwell `sm_120` CuMesh preflight).
