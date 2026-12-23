---
id: 2026-12-23-charter-worlds-25d-mvp-and-blender52-headless-pipeline
title: "Charter Worlds Genre MVP Roadmap (Sidescroller 2.5D First), License-Clean World Model Matrix, and Blender 5.2 LTS Cycles 3D-to-2.5D Multi-Pass Pipeline"
date: 2026-12-23
kind: finding
relevance: act
fields: [3d-graphics, rendering, world-models, game-engineering, blender, 2.5d-sprites]
tags: [charter-worlds, armature, blender-5.2, cycles, optix, sidescroller, 2.5d, world-models, matrix-game, worldgen, trellis2, licensing]
---

## Summary

Synthesizes two studio research handoffs (`ho-20261223-a203bc` and `ho-20261223-de5290`) establishing the multi-genre MVP sequence for `charter-worlds` (keeping `charter-worlds/charter-worlds` `main` untouched during its `v1.0.0-rc.1` soak hold) and the concrete headless **Blender 5.2 LTS Cycles** pipeline that turns our rigged `facet -> armature` `.glb` + `.pmbank` characters and monsters directly into volume-preserving, dynamically relightable 2.5D game sprites and parallax plates.

### 1. Multi-Repo Genre MVP Sequence & MVP #1 (2.5D Action-Platformer)

- **Multi-Repo Plan:** Stand up dedicated genre repositories under the `charter-worlds` org one at a time, starting with **MVP #1: Offline-First Sidescroller / 2.5D Action-Platformer**, followed by FPS (`Matrix-Game 4.0` WebRTC proxy-skin bridge), Open-World 3rd-Person ARPG (hybrid `WorldGen` `.spz` chunks + glTF heroes), Isometric Tactics (`TRELLIS.2` modular kits + `WorldGen` dioramas), and Racing/Flight (`Matrix-Game 4.0`).
- **MVP #1 Layered Depth Stack (`Z-0` to `Z-4`):**
  - `Z-0` (`0.05–0.15x`): `PAN 2` (`Apache-2.0`) offline looping `24 FPS` atmospheric sky/horizon plates.
  - `Z-1` (`0.30–0.50x`): `WorldGen` (`Apache-2.0`, `~10 GB` `low_vram`, `ml-sharp` backend disabled) `.ply -> .spz` background strips.
  - `Z-2` (`0.75–0.90x`): `TRELLIS.2` (`MIT`, v2 only, `4B` O-Voxel PBR up to `1536^3`) modular props baked via Blender 5.2 LTS Path A.
  - `Z-3` (`1.00x`): Deterministic `60–120 Hz` TypeScript/WebGL2 collision with coyote time (`80–120 ms`), jump buffering (`100 ms`), and hitstop (`3–6` frames).
  - `Z-3.5`: Rigged glTF 2.0 hero & creature characters (`facet -> armature`, `64`-joint budget, `60 Hz` `LINEAR` tracks, Sprint 88/89 `.pmbank` canons).
  - `Z-4` (`1.15–1.35x`): Foreground silhouette cards.
- **Camera & Art Direction:** Low-FOV perspective (`18–25 deg` / `80–110 mm`, `8–12 deg` downward tilt) so platform tops show solid thickness; modern 90s arcade aesthetic (bold hand-painted cel/gouache, crisp dark ink silhouettes, muted cool background vs warm-amber / electric-cyan foreground action).

### 2. Commercially Clean World Model License Matrix (`MIT` / `Apache-2.0` ONLY)

- **Approved Local Streaming (RTX 5090):** `SkyworkAI/Matrix-Game` v4.0 (`Apache-2.0`, `18.2 GiB` VRAM, `60 FPS` gameplay / `83 FPS` steady-state, `112 ms` latency), `amap-cvlab/ABot-World` 0.5 Iris (`Apache-2.0`, `21 FPS`, Prompt Switch; skip hosted-only `Halo-30B`), `stdstu12/YUME` (`Apache-2.0`), `Robbyant/lingbot-world` **v1 only** (`Apache-2.0`).
- **Approved Offline Generation:** `ZiYang-xie/WorldGen` (`Apache-2.0`, disable NC `ml-sharp` backend), `microsoft/TRELLIS.2` (`MIT`, v2 only), `ifm-ai/PAN2` (`Apache-2.0`, `29B` FP8+offload).
- **Rejected / Blocked:** Tencent `HY-World 2.0` / `HunyuanWorld-1.0` (EU/UK/KR geo-exclusion), `lingbot-world-v2` (`CC BY-NC-SA 4.0`), `apple/ml-sharp` weights (NC), `xizaoqu/WorldMem` (hold pending license audit), `solaris` (`48 GB` VRAM floor).

### 3. Headless 3D-to-2.5D Blender 5.2 LTS Cycles Pipeline (Immediate Relevance to `armature`)

- **Engine & Driver Pinning:** Pin headless rendering to **Blender 5.2 LTS** (Python 3.13 / `cp313`, slotted Actions, supported through July 2028; note Blender 5.3 defaults to Vulkan and raises the NVIDIA driver floor to `580+` vs `535+` on 5.0–5.2). Rendered outputs (PNG/EXR/normal/depth sheets) remain unencumbered by Blender's GPL.
- **Why Cycles OptiX Over Headless EEVEE on Windows:** EEVEE lacks a CPU mode and has unsupported headless Windows behavior; **Cycles (`CYCLES`, OptiX on RTX 5090)** gives deterministic cross-platform parity via `blender -b asset.blend -E CYCLES --python-exit-code 1 --python render_pipeline.py -- ...`.
- **Multi-Pass Decomposition (`OPEN_EXR_MULTILAYER`, `view_transform='Raw'` for data passes):**
  - Unlit `Diffuse Color` (albedo), custom Shader AOV camera-space `Normal` (`World -> Camera`, remapped `0..1`, verifying Y-polarity for Godot 4.6 `CanvasTexture` vs WebGL2), globally normalized `Mist`/depth (since Cycles does not anti-alias raw `Depth`), `Cryptomatte` Object/Asset mattes, custom AOV packed ORM (`Specular`/`Roughness`/`AO`), and a dedicated `Shadow Catcher` View Layer.
  - Lock one **global ortho/low-FOV scale, canvas size, and foot-baseline pivot** across every clip (`2:1` dimetric `45 deg` yaw / `30 deg` tilt, true isometric `35.264 deg`, or low-FOV telephoto `10–20 deg`).
- **Vetted Open-Source Add-ons:** Built-in Grease Pencil v3 + Line Art, `bnpr/Malt` (`MIT`), `bnpr/Abnormal` (`MIT`, vertex-normal editing), `allthemalware/voxelsplat` (`GPL-3.0`, Rust CPU sprite/normal/depth renderer), `Kyonru/sprite-sheet-helper`, `azagaya/laigter` (`GPL-3.0`), `ugulay/hardflow` (`GPL-3.0`), `dillongoostudios/goo-engine` (`GPL-3.0`). Skip archived `bnpr/BEER` and legacy `sudo-bcli/isometric-cameras`.

## Key points

- **Immediate `armature` synergy:** Locking a shared foot-baseline pivot and outputting Cycles OptiX Path A passes (albedo + camera-space normal + normalized depth + separate shadow catcher) directly converts our locked Sprint 88 Hero and Sprint 89 Spider `.glb`/`.pmbank` assets into relightable 2.5D sprites.
- **Strict license boundary protects commercial shipping:** Excluding `lingbot-world-v2`, `ml-sharp`, and Tencent geo-excluded world models keeps the entire 2.5D and live-world stack `MIT` / `Apache-2.0` clean.
- **`charter-worlds` soak untouched:** All MVP #1 planning stays strictly in research/design until the `v1.0.0-rc.1` soak hold clears.

## Studio relevance

`act`: Use the Blender 5.2 LTS Cycles multi-pass spec as the foundation for `armature`'s upcoming 2.5D sprite-atlas export mode (after `v0.10.0` lands), and keep the MVP #1 Sidescroller stack queued as the first dedicated `charter-worlds` genre repo after soak completion.

## Claims

- [verified] [c-cw25d01] Headless Windows parity for multi-pass 3D-to-2.5D rendering (albedo, camera-space normal AOV, anti-aliased normalized `Mist` depth, Cryptomatte, ORM, and separate Shadow Catcher) requires Blender 5.2 LTS Cycles (`-E CYCLES`, `view_transform='Raw'` on data passes) rather than headless EEVEE, while Blender 5.3 raises the NVIDIA driver floor to `580+` for Vulkan default. (via: `ho-20261223-de5290` research synthesis, 2026-12-23)
- [verified] [c-cw25d02] Commercially clean (`MIT`/`Apache-2.0`) world-model candidates for Charter Worlds genre MVPs are `SkyworkAI/Matrix-Game` v4.0, `amap-cvlab/ABot-World` 0.5 Iris, `stdstu12/YUME`, `Robbyant/lingbot-world` v1 only, `ZiYang-xie/WorldGen` (without `ml-sharp`), `microsoft/TRELLIS.2`, and `ifm-ai/PAN2`; `lingbot-world-v2`, `apple/ml-sharp`, and Tencent `HY-World`/`HunyuanWorld` are barred on NC or geo-exclusion grounds. (via: `ho-20261223-a203bc` research synthesis, 2026-12-23)

## Sources

- [primary] https://github.com/SkyworkAI/Matrix-Game — SkyworkAI Matrix-Game v4.0 (`Apache-2.0` live streaming world model).
- [primary] https://github.com/amap-cvlab/ABot-World — ABot-World 0.5 Iris (`Apache-2.0` 5B interactive world model).
- [primary] https://github.com/ZiYang-xie/WorldGen — WorldGen (`Apache-2.0` offline 3D scene generator; disable NC `ml-sharp` backend).
- [primary] https://github.com/microsoft/TRELLIS.2 — Microsoft TRELLIS.2 (`MIT` 4B O-Voxel PBR 3D generator).
- [primary] https://github.com/bnpr/Malt — BNPR Malt (`MIT` GLSL NPR render engine for Blender).
- [primary] https://github.com/bnpr/Abnormal — BNPR Abnormal (`MIT` vertex normal editor for stylized 3D-to-2.5D shading).
- [primary] https://github.com/allthemalware/voxelsplat — VoxelSplat (`GPL-3.0` deterministic Rust CPU sprite + normal/depth/ID renderer).
