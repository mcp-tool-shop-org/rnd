---
title: "Closing the 360° 3DGS sharpness gap: MapAnything-Apache + optional pycolmap BA cuts pose drift 11×–18×"
description: "Why neither feed-forward neural SfM nor standalone incremental COLMAP solved both 360° architectural rooms alone—and how 12.8 seconds of pose-initialized global bundle adjustment dropped camera error from 27.6–30.6 cm to 1.74–2.56 cm on one RTX 5090."
date: 2026-12-11
status: measured
shelf: shipped in charter-worlds v0.8.0
---

## The question

After shipping our [full-chain Apache-2.0 3DGS benchmark](../apache-3dgs-reconstruction-and-multi-engine-interchange/) and `charter-worlds v0.7.0`, our live browser `/demo/` still looked painfully blurry on a 1440p monitor: it was rendering a `2.5k`-Gaussian procedural placeholder stretched from a hardcoded `1280×720` `<canvas>`.

When we replaced that placeholder with two real 360° architectural rooms rendered in Blender 5.3.0 (`cloister-courtyard` and `chapel-nave`, `36` matte views each at `1600×900`, `22 mm` lens, ground-truth `fx = 977.78 px`, `HFOV = 78.58°`) and baked them locally through `charter-worlds bake` on an RTX 5090 at `$0.00` cloud spend, a far more interesting engineering puzzle surfaced:

**Even when `facebook/map-anything-apache` showed zero opposite-side collapse (`collapseRatio` `0.97–0.98`), the far side of both 360° rooms still smeared in `Brush v0.3.0`.** Why—and what is the cleanest, commercially safe way to get razor-sharp 360° loop closure without breaking on visually repetitive rooms where classical SfM falls over?

## What we found

### 1. Neither pure feed-forward neural poses nor standalone incremental SfM solved both rooms

We evaluated three pose pipelines head-to-head against exact Blender ground-truth extrinsics and intrinsics (`Sim(3)` Umeyama alignment over all `36` cameras, GT `fx = 977.78 px`, `HFOV = 78.58°`, matte materials `roughness 0.58–0.92`):

| Pose Pipeline (`36` views @ `1600×900`) | Room | Registered | Sim(3) ATE RMSE | Max Pos Err | Median Rot Err | Max Rot Err | Recovered Focal (`GT 977.78 px`) | Sparse Pts | Wall Time |
| :--- | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Raw `MapAnything-Apache`** (`Apache-2.0`, blind) | `cloister-courtyard` | `36/36` | `27.61 cm` | `63.11 cm` | `10.07°` | `12.14°` | `853.35 px` *(IQR `3.1%`)* | `250,000` | `~6 s` |
| **Raw `MapAnything-Apache`** (`Apache-2.0`, blind) | `chapel-nave` | `36/36` | `30.64 cm` | `68.96 cm` | `9.97°` | `11.75°` | `863.76 px` *(IQR `4.0%`)* | `250,000` | `~6 s` |
| **Standalone `pycolmap 4.2.1`** (`BSD-3`, incremental) | `cloister-courtyard` | `36/36` | **`120.38 cm`** *(broke)* | `203.50 cm` | `13.82°` | `56.41°` | `[934.04, 1063.56] px` | `2,469` | `22.7 s` |
| **Standalone `pycolmap 4.2.1`** (`BSD-3`, incremental) | `chapel-nave` | `36/36` | **`0.55 cm`** | `1.13 cm` | `0.088°` | `0.147°` | `[978.07, 977.76] px` | `7,044` | `12.2 s` |
| **`MapAnything` init + `pycolmap` Global BA** | **`cloister-courtyard`** | **`36/36`** | **`2.56 cm` (`10.8×`)** | **`8.28 cm`** | **`0.185°` (`54×`)** | **`0.681°`** | **`976.73 px` (`0.11%` err)** | **`5,822`** | **`12.8 s`** |
| **`MapAnything` init + `pycolmap` Global BA** | **`chapel-nave`** | **`36/36`** | **`1.74 cm` (`17.7×`)** | **`3.91 cm`** | **`0.128°` (`78×`)** | **`0.269°`** | **`977.83 px` (`0.005%` err)** | **`7,703`** | **`12.8 s`** |

*(Recovered focal values in the bottom two rows reflect the final production `bake-*-maba-stdout.json` runs; the initial ablation `test_ma_plus_ba.py` measured `976.43 px` and `977.62 px` with `focalIqrRatio = 0.000` across all 36 frames.)*

Look at the two opposite failure modes sitting right next to each other in that table:

- **Why raw `MapAnything-Apache` smeared the far walls:** It never collapsed (`collapseRatio` `0.9677` / `0.9788`), so the overall room shape looked right at a glance. Under the hood, though, feed-forward inference underestimated focal length by `11.7%–12.7%` (`853–864 px` vs `977.78 px`), let per-frame focal length drift `3.1%–4.0%` around the ring (`HFOV 82.7°–88.6°`), and accumulated `27.6–30.6 cm` of position drift and `~10°` of yaw/pitch error across `360°`. When `Brush` tries to fit sharp stone masonry across conflicting rays `30 cm` apart, the optimizer's only way to lower photometric loss is to turn crisp bricks into soft overlapping fog.
- **Why standalone incremental `pycolmap` wasn't a drop-in replacement:** On the enclosed `chapel-nave`, classical incremental SIFT SfM was surgical (`0.55 cm` ATE). On the open-sky `cloister-courtyard`, repeating stone arcade bays plus a dark dusk sky fooled incremental registration into folding the opposite wall by **`56.4°`** (`120.38 cm` ATE, skewed `fx/fy` `[934, 1064]`).

**Combining them eliminated both failure modes simultaneously.** Instead of asking `pycolmap` to *discover* camera topology incrementally from scratch, `src/server/bake-runner.ts:165-218` seeds a single shared `SIMPLE_PINHOLE` `pycolmap.Reconstruction` directly with `MapAnything-Apache`'s `36` metric `c2w -> w2c` poses and median focal length, runs CPU SIFT extraction + exhaustive matching, triangulates tracks (`re_max_angle_error = 6.0`, `refine_intrinsics = True`), and executes **two alternating passes of retriangulation + global Ceres Bundle Adjustment** (`refine_focal_length = True`).

The Ceres solver itself ran in **`0.237 s`** (`11` iterations over `70,980` residuals), driving reprojection cost from **`0.649 px` down to `0.352 px`**. Neural initialization kept the courtyard out of incremental SfM's local minimum (`47.1×` sharper than standalone `pycolmap`), while Ceres global BA locked both rooms' loop closure and shared focal length to **`0.005%–0.11%`** of ground truth—all in **`12.8 s`** per room on CPU, with automatic graceful fallback to raw `MapAnything-Apache` poses if `pycolmap` is not installed or fewer than `500` tracks survive.

### 2. Why camera-trajectory tweaks alone hit a `~20 cm` ceiling (and one disproved hypothesis)

Before wiring `pycolmap` BA, we tested whether smarter camera trajectories alone could push blind `MapAnything-Apache` below `5 cm`:

- **Dropping the 6 high-pitch (`y = 2.0 m`, `+12°`) ceiling/sky views (`30` views vs `36`):** Reduced blind ATE by `17%–28%` (`cloister-courtyard` `27.61 cm -> 20.01 cm`, `max 44.44 cm`; `chapel-nave` `30.64 cm -> 25.37 cm`, `max 44.66 cm`), while `24` eye-level-only views landed at `21.93 cm` / `27.26 cm`. Useful hygiene—yet `~20 cm` position error and `~10.5°` rotation drift still smeared the stone well and rose medallion.
- **Disproved hypothesis—narrower `26 mm` lens + radial inner-ring step:** We hypothesized that tighter framing plus a closer inner camera ring would sharpen architectural masonry for blind `MapAnything-Apache`. It backfired completely: blind ATE jumped to **`61.32 cm`** (`max 146.74 cm`, median rotation **`46.88°`**). Wide **`22 mm`** perimeter views with generous cross-room overlap beat narrow inner shots decisively for feed-forward pose models.

### 3. Clean BA seed tracks supercharged `Brush v0.3.0` on one RTX 5090

Switching from raw `MapAnything-Apache` dense depth clouds (`250,000` unrefined points) to `pycolmap` BA's triangulated SIFT tracks (`5,822` courtyard / `7,703` nave points) had an immediate second-order payoff inside `Brush v0.3.0` (`balanced-10k`, SH0, `--max-splats 150000`):

- Without BA, `250,000` raw neural points exceeded the `150k` splat budget and had to be subsampled down to `90,000` noisy seeds (`seedSubsample.subsampled: true`), burning early MCMC steps cleaning up misplaced floaters.
- With BA, `5,822–7,703` sub-pixel tracks started cleanly below the `90,000` seed cap (`seedSubsample.subsampled: false`), letting Brush MCMC densify straight along masonry mortar lines, stained glass mullions, lanterns, and roof tie-beams.

Both production rooms baked end-to-end on one local RTX 5090 under Watchdog (`-AllowKill`, `rc=0`) + `2.0 s` `vitals_monitor.py` telemetry at **`$0.00` cloud spend**:

| Room (`balanced-10k`, SH0, `150k` cap) | Total Wall | Peak VRAM | Peak Temp | Peak Host RAM | Baked / Cropped Gaussians | SH0 `.ply` -> `.spz` v3 | `WalkGrid` (`0` warnings) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| **`cloister-courtyard`** | `113.02 s` | `14,231 MiB` | `50.98 °C` | `47.39%` | `140,564` (`113.0k`) | `7.51 MiB ->` **`2.22 MiB`** (`3.38×`) | `110×115` (`75.46 m²`, well/bench/pedestal blocked) |
| **`chapel-nave`** | `119.38 s` | `14,202 MiB` | `57.14 °C` | `55.12%` | `149,996` (`128.4k`) | `8.01 MiB ->` **`2.40 MiB`** (`3.34×`) | `103×120` (`59.87 m²`, pews/altar/stoup blocked) |

*(Post-run idle verified at `2,310–2,313 MiB` VRAM, `42.5–46.9 °C`, `38.7–40.1 W`. Both MIT `.spz` v3 rooms are hosted immutably on Hugging Face at [`charter-worlds/demo-showcase`](https://huggingface.co/datasets/charter-worlds/demo-showcase) @ `f2b1fdbc1e20c139fda9cffbcafbc240dba92f5e` and overlaid into GitHub Pages `/demo/` at build time via fail-closed SHA-256 verification—adding `0 B` to git or the npm tarball.)*

### 4. Four real-boundary catches from wiring the baker and WebGL2 player for real

Running the shipped `charter-worlds bake` CLI and inspecting the exported Web Player at `2560×1262` HiDPI caught four bugs synthetic tests never triggered:

1. **Windows `pycolmap` wheel ABI & COLMAP 4 `Rig`/`Frame` API (`src/server/bake-runner.ts:187-198`):** `pycolmap==3.10.0` crashed on Windows Python `3.12.15` with `ImportError: DLL load failed`. Upgrading to `pycolmap==4.2.1` (`22.9 MiB` wheel) resolved the ABI break cleanly—and required registering explicit `pycolmap.Rig` + `pycolmap.Frame` records (`rig.add_ref_sensor(...)`, `frame.add_data_id(...)`) rather than COLMAP 3's legacy `Image(cam_from_world=...)` constructor.
2. **Upstream `export_predictions_to_colmap` arg drift & `518×294` image overwrite (`src/server/bake-runner.ts:219-262`):** MapAnything's built-in COLMAP export helper had signature mismatches across versions, pulled optional `open3d`/`pycolmap` imports, and overwrote `images/` with downsampled `518×294` model tensors—feeding blurry quarter-res frames into Brush! Replacing it with a `43`-line pure-Python binary COLMAP writer preserved native `1600×900` frames and zero extra dependencies in the fallback lane.
3. **`Brush v0.3.0` headless flags & pre-`#435` seed cap (`src/server/bake-runner.ts:924-970,996-1005,1290-1306`):** Passing `--with-viewer false` made `brush_app.exe v0.3.0` exit `2` in `clap` (the boolean flag must be omitted headless, paired with `--export-every <steps>`). Separately, pre-`ArthurBrussee/brush#435` builds start over `--max-splats` if `points3D.bin` already holds `250k` seeds; deterministic `0.60×` Bresenham subsampling of `points3D.bin`/`.txt` + native `--max-splats` + post-Brush opacity decimation enforces the user's cap end-to-end.
4. **Display blur disguised as geometry blur (`charter-worlds#34`):** Even crisp splats looked soft until we replaced the fixed `1280×720` `object-fit: contain` canvas with a `ResizeObserver`-driven HiDPI backing buffer (`dpr <= 2`), switched `PortalOverlayController` 3D pin projection to CSS pixels (eliminating Retina/mobile pin drift), scaled the EWA splat radius clamp with viewport size (`clamp(0.15 * max(uViewport), 160, 384)`, cutting near-wall overdraw `36%`), and disabled `preserveDrawingBuffer` in the Player—all inside a **`26.85 KiB` gz** zero-React Web Player rendering live at **`60 FPS`** across Chromium, Firefox (`ubuntu-24.04`), and WebKit (`macos-15`).

## Caveats

- **Synthetic matte architecture vs. glossy real-world scans:** Both benchmark rooms used procedural matte materials (`roughness 0.58–0.92`, `128 spp` Cycles OPTIX) with clean architectural texture. Real smartphone walk-arounds add motion blur, rolling shutter, specular reflections, and textureless drywall where SIFT match density is lower—which is why `bake-runner.ts` enforces a `>= 500` surviving 3D tracks check and gracefully falls back to raw `MapAnything-Apache` poses rather than aborting.
- **Optional `BSD-3-Clause` refinement vs. pure `Apache-2.0` baseline:** `MapAnything-Apache` and `Brush` are `Apache-2.0`; `pycolmap` (`COLMAP`) is `BSD-3-Clause` (permissive and commercially clean, with zero copyleft). Users who want strictly `Apache-2.0` dependencies can omit `pycolmap` and keep the automatic fallback.
- **Single-workstation measurements:** All RTX 5090 wall times (`113–119 s`), VRAM peaks (`<= 14.23 GiB`), and CPU SIFT+Ceres BA timings (`12.8 s`) were measured on one Windows 11 workstation (Core Ultra 9 285K + RTX 5090 32 GB, Python `3.12.15`, `pycolmap 4.2.1`, `Brush v0.3.0`).

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-11-mapanything-pycolmap-ba-360-sharpness.md`.
- `charter-worlds/charter-worlds`: [`v0.8.0`](https://github.com/charter-worlds/charter-worlds/releases/tag/v0.8.0) (`14ca6ed`, 5th consecutive Immutable Release, PRs [`#34`](https://github.com/charter-worlds/charter-worlds/pull/34)–[`#36`](https://github.com/charter-worlds/charter-worlds/pull/36), npm OIDC `0.8.0` SHA-256 `5f0a11c9048fe68ca09c0cb9d6fc364ccfad4f47a435b7acbceac5d7307d682e` / Rekor `4346234693`, OpenSSF Scorecard `Signed-Releases: 10/10`, OpenSSF Best Practices [`#17933`](https://www.bestpractices.dev/en/projects/17933) `198%` + OSPS Baseline L1 & L2 `100%`).
- Live interactive dual-360° showcase: [`charter-worlds.github.io/charter-worlds/demo/`](https://charter-worlds.github.io/charter-worlds/demo/) backed by immutable MIT Hugging Face dataset [`charter-worlds/demo-showcase`](https://huggingface.co/datasets/charter-worlds/demo-showcase) @ `f2b1fdbc1e20c139fda9cffbcafbc240dba92f5e` (`cloister-courtyard.spz` `b1978e50...`, `chapel-nave.spz` `9a87b686...`).
- Upstream pinned tools: [`facebook/map-anything-apache`](https://huggingface.co/facebook/map-anything-apache) (`Apache-2.0`), [`colmap/colmap`](https://github.com/colmap/colmap) / `pycolmap 4.2.1` (`BSD-3-Clause`), and [`ArthurBrussee/brush v0.3.0`](https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0) (`Apache-2.0`).
