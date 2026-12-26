---
id: 2026-12-26-google-gnm-v4-body-preview-apache20-rig-and-udim-scout
title: "Google GNM Body (Preview) v4 (Apache-2.0): Linear 88-Joint Parametric Body Rig, OpenXR 383-D Expression Basis, UDIM 1001-1007 Layout, and Preview Caveats"
date: 2026-12-26
kind: finding
relevance: act
fields: [3d-graphics, rigging, game-engines, computer-vision, licensing, studio-tooling]
tags: [gnm, google, parametric-body, apache-2.0, openxr, udim, rigging, facet, armature]
---

## Summary

Primary-source R&D scout (`ho-20261226-1597e8`) of **Google GNM Body (Preview) v4.0** (`https://github.com/google/GNM`, `google-gnm` `3.0.0`, `requires-python = ">=3.12"`, `NumPy` / `JAX` / `PyTorch` / `TensorFlow` backends; Body preview announced `2026-12-21`, weights hosted ungated at `https://huggingface.co/google/gnm-v4`).

1. **Full-Chain `Apache-2.0` Licence & Consented-Scan MIA Provenance Correction:**
   - Both code (`google/GNM`) and weights (`huggingface.co/google/gnm-v4`, `gated: false`, `license: apache-2.0`) carry pure **`Apache-2.0`** terms; the model card states verbatim: *"This project and model weights are licensed under the Apache License, Version 2.0"*. Unlike non-commercial `SMPL-X` and `FLAME` licences, `GNM v4.0` clears the studio permissive licence firewall with zero commercial, derivative, or output restrictions.
   - **Provenance correction (`gnm/shape/README_BODY.md`):** Upstream documents that internal 3D scan captures were collected **with participant consent** and evaluated non-identifying via **Membership Inference Attack (MIA)** evaluations. This corrects loose secondary descriptions claiming "synthetic data": training inputs were consented internal 3D scans, while generated meshes are population-level statistical combinations with zero raw scans, textures, per-subject metadata, or telemetry distributed.
   - **Staged `v4_0` Checkpoint `SHA-256` Digests (`huggingface.co/google/gnm-v4/tree/main/v4_0`):**
     - `v4_0/gnm_body.npz`: `262c7a3ff1a3b28926b3b251324a58c465eace7a8d1950c9da28f41db3556353`
     - `v4_0/gnm_head.npz`: `89bfb586614cf9baf7afbbe552877d6e96ea9d1877117fb8d01ebca0b0a2fc44`
     - `v4_0/gnm_openxr_head.npz`: `92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229`
2. **Exact `GNMVariant.BODY` v4.0 Geometry, 930 Control DoFs, & 88-Joint Swing-Twist Rig:**
   - **Topology:** Unified `37,105`-vertex (`37,000`-quad / `74,000`-triangle, `1.708 m` ground-planted A-pose) purely linear + LBS mesh (**zero neural layers**) with `53` named vertex groups (`17,821`-vertex shared `head` group) and exact L/R `mirror_indices`.
   - **`930` Control DoFs:**
     - **Identity (`352` dims):** Decoupled `[0:61]` `61` per-bone axial length scale deltas (`skel_*` + `61x61` `skeletal_pca_mapping` for correlated proportions; sole driver of all `62` non-eye joint centers) + `291` zero-joint-shift surface/part modes (`100` `body_000..099`, `100` residual `face_000..099`, `80` `teeth_000..079`, `8` `hand_000..007`, `3` `eyes_000..002`).
     - **Expression (`383` dims):** Shared 1:1 with `GNM Head` (`100` L eye + `100` R eye + `150` lower face + `32` tongue + `1` pupil) plus bidirectional `gnm.shape.conversion.openxr` (`XR_ANDROID_face_tracking` <-> `383-D` PCA via LiteRT `pca_to_openxr`, regularized least-squares `openxr_to_pca`, and `EyeLookConverter`).
     - **Pose (`195` DoFs):** `64 x 3` `JointRotationFrame.BONE_ALIGNED` local axis-angle rotations (with `world_aligned_to_bone_aligned_rotations` and `bone_aligned_to_world_aligned_rotations` helpers) + `3` root `hips` translation.
   - **`88`-Joint Swing-Twist Deformation Rig:** `64` control joints (`8` torso/head/eyes + `24`/side arm/hand/4-joint fingers + `4`/side leg/foot/toe) + `24` procedural limb twist helpers (`{left,right}_{arm,elbow,leg,knee}_twist_{1..3}` at `0.25, 0.50, 0.75` fractions; `0.0` proximal self-twist on `arm`/`leg`), collapsible to pure `64`-joint LBS via `gnm.without_helper_joints()`.
3. **Preview Caveats & `facet` / `armature` Integration Requirements:**
   - **Pose-corrective gap (`google/GNM#425`, open `2026-12-25`):** `v4.0` preview releases without trained pose-space corrective blendshapes (`docs/body/index.html` notes a future release will add them without API changes). Issue `#425` reproduces on `v4_0/gnm_body.npz` (`69a73d4`) under bilateral `{left,right}_leg` hip flexion (`[-angle, +-17 deg]`): the central upper-thigh/groin band (`0.69 < y < 0.86`, `|x| < 8 mm`) sits `-0.05 mm` relative to the adjacent band at a `90 deg` squat, but protrudes **`11.70 mm` lower** at a `110 deg` deep squat.
   - **Separate identity basis vs shared expression basis:** `GNM Head`'s `253-D` standalone identity vector cannot plug directly into `GNM Body`'s `100-D` residual `face_*` slice (which is residual to `skel` + `body`), whereas `383-D` expression vectors transfer 1:1.
   - **Mandatory `1001-1007` UDIM packing for single-atlas glTF/KTX2:** `GNM Body` maps 6 components across 7 Mari/OpenUSD UDIM tiles (`1001` skin `31,750` v / `31,748` quads; `1002`/`1004` L/R eye interior `385` v; `1003`/`1005` L/R cornea `386` v; `1006` teeth/gums `2,880` v; `1007` tongue `933` v). Legacy `quad_uvs` / `triangle_uvs` overlap inside `[0, 1]^2` across regions; single-atlas glTF/KTX2 pipelines in `facet` must consume `quad_uvs_udim` / `triangle_uvs_udim` (`1001-1007`).

## Key points

- **Permissive `Apache-2.0` full-body + face + hands + oral parametric model:** Clears the commercial licence barrier that blocks `SMPL-X` and `FLAME` in studio pipelines, with zero neural layers (`37,105` verts / `74,000` tris linear + LBS) and `NumPy`/`JAX`/`PyTorch`/`TensorFlow` support (`>=3.12`).
- **Decoupled skeletal proportions & native swing-twist helpers:** `61` axial scale deltas solely drive all `62` non-eye joint centers (`291` surface/part modes induce zero joint shift), and `24` procedural twist helpers collapse cleanly to `64`-joint LBS via `gnm.without_helper_joints()` for `armature` / `Godot 4.7` export.
- **Three concrete integration guards before adopting in `facet` / `armature`:** (1) account for absent pose-space correctives under deep bilateral hip flexion (`google/GNM#425`, `11.70 mm` protrusion at `110 deg` squat); (2) never feed `GNM Head`'s `253-D` identity vector into `GNM Body`'s `100-D` residual `face_*` slice (while transferring `383-D` expressions 1:1); and (3) consume `quad_uvs_udim` / `triangle_uvs_udim` (`1001-1007`) rather than overlapping legacy `[0, 1]^2` UVs.

## Studio relevance

`act`: Treat `google/gnm-v4` (`Apache-2.0`) as a vetted, commercially permissible parametric humanoid baseline candidate for future `facet` and `armature` rigging/expression interop (especially `OpenXR` `XR_ANDROID_face_tracking` <-> `383-D` PCA conversion and `64`-joint `without_helper_joints()` export), gated on UDIM `1001-1007` repacking and awareness of `google/GNM#425` pending upstream pose-space correctives.

## Claims

- [verified] [c-gnmv4lic] `google/GNM` (`google-gnm` `3.0.0`, `requires-python = ">=3.12"`) and its ungated `v4_0` checkpoints at `huggingface.co/google/gnm-v4` (`gnm_body.npz` `262c7a3ff1a3b28926b3b251324a58c465eace7a8d1950c9da28f41db3556353`, `gnm_head.npz` `89bfb586614cf9baf7afbbe552877d6e96ea9d1877117fb8d01ebca0b0a2fc44`, `gnm_openxr_head.npz` `92b12b276fa9612c529ff58ff68847691ba31ec3551f498f8f7e32a5dc544229`) are licensed under `Apache-2.0` across code and weights, trained on consented internal 3D scans evaluated non-identifying via Membership Inference Attack (MIA) evaluations with zero raw scans, textures, per-subject metadata, or telemetry included. (via: primary-source inspection of google/GNM pyproject.toml, gnm/shape/README_BODY.md, and huggingface.co/google/gnm-v4 model card and v4_0 tree, 2026-12-26)
- [verified] [c-gnmv4rig] `GNMVariant.BODY` v4.0 defines a purely linear + LBS `37,105`-vertex (`37,000`-quad / `74,000`-triangle, `1.708 m` A-pose) mesh with `53` vertex groups (`17,821`-vertex shared `head`), `930` control DoFs (`352` identity = `[0:61]` axial `skel_*` scales + `291` zero-joint-shift surface modes, `383` shared expression dims with `OpenXR` `XR_ANDROID_face_tracking` LiteRT/RLS conversion, `195` pose DoFs = `64 x 3` `BONE_ALIGNED` rotations + `3` root `hips`), an `88`-joint swing-twist rig (`64` control + `24` procedural twist helpers collapsible via `gnm.without_helper_joints()`), `1001-1007` UDIM tile layouts (`quad_uvs_udim`/`triangle_uvs_udim` required over overlapping `[0, 1]^2` `quad_uvs`), and an open preview pose-corrective caveat in `google/GNM#425` (`11.70 mm` lower central thigh/groin band protrusion at `110 deg` bilateral hip flexion vs `-0.05 mm` at `90 deg`). (via: primary-source inspection of google/GNM gnm/shape/README_BODY.md, gnm/shape/conversion/README.md, and google/GNM#425, 2026-12-26)

## Sources

- [primary] https://github.com/google/GNM — `google/GNM` repository (`google-gnm` `3.0.0`, `requires-python = ">=3.12"`, `NumPy`/`JAX`/`PyTorch`/`TensorFlow` backends; Body preview announced `2026-12-21`).
- [primary] https://github.com/google/GNM/blob/main/gnm/shape/README_BODY.md — Authoritative `GNM Body` v4.0 specification (topology, `930` DoF slices, `88`-joint swing-twist rig, `1001-1007` UDIM layout, consented-scan MIA provenance).
- [primary] https://github.com/google/GNM/blob/main/gnm/shape/conversion/README.md — Bidirectional `OpenXR` `XR_ANDROID_face_tracking` <-> `383-D` PCA conversion (`pca_to_openxr` LiteRT, regularized least-squares `openxr_to_pca`, `EyeLookConverter`).
- [primary] https://huggingface.co/google/gnm-v4 — Ungated `Apache-2.0` `v4_0` checkpoint weights and `SHA-256` digests (`gnm_body.npz`, `gnm_head.npz`, `gnm_openxr_head.npz`).
- [primary] https://github.com/google/GNM/issues/425 — Open preview issue (`2026-12-25`) reproducing `11.70 mm` local contour protrusion during `110 deg` deep bilateral hip flexion on `v4_0/gnm_body.npz`.
- [primary] https://arxiv.org/abs/2607.23687 — *GNM Head: A Generative aNthropometric Model of the human head* (Ploumpis et al., 2026).
