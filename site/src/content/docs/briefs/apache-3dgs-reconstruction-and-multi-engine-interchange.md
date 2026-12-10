---
title: "Full-chain Apache-2.0 3DGS on one RTX 5090—and what breaks when real splats hit game engines"
description: "An 87-source commercial license audit, a sub-60-second local RTX 5090 MapAnything-Apache + Brush benchmark, and four real-boundary catches from feeding genuine Brush splats into Charter Worlds v0.6.0 across Web, Godot 4, Unity 6, UE5, and glTF 2.0."
date: 2026-12-10
status: measured
shelf: benchmarked on charter-worlds v0.6.0 (feeds v0.7.0)
---

## The question

After shipping `charter-worlds v0.6.0` (`WalkGrid` collision, `room.collision.glb`, and multi-engine export packs for Web, Godot 4, Unity 6, Unreal Engine 5, and glTF 2.0 / Blender), we wanted ground truth on two things that marketing demos routinely gloss over:

1. **Can an indie studio actually bake walkable 3D Gaussian Splatting (3DGS) rooms locally under a 100% commercially clean open license?** Not "MIT repo wrapping NC weights"—clean across code, pretrained weights, upstream encoders, and territorial output clauses—running on a single 32 GB RTX 5090 (`sm_120`) at `$0.00` cloud spend?
2. **What breaks the moment real multi-view `.ply` reconstructions hit a real web player and multi-engine exporter**—the ugly edges that synthetic test splats hide?

## What we found

### 1. Zero surveyed single-pass 3DGS room generators are commercially clean full-chain

Auditing 87 primary license files, model cards, and upstream dependency trees in December 2026 turned up an uncomfortable reality: **not one** widely cited single-pass text-to-3DGS or image-to-3DGS room generator is clean across its entire chain for unrestricted commercial game distribution.

| Generator / Stack | Where the commercial chain breaks |
| :--- | :--- |
| `FlashWorld` | `Apache-2.0` code, **`CC-BY-NC-SA-4.0`** pretrained weights |
| Apple `ml-sharp` / `Depth Pro 2` | Research-only `LICENSE_MODEL` (no commercial distribution) |
| Tencent `HY-World-2.0` | Territorial output restrictions excluding the **EU, UK, and South Korea** |
| `Matrix-3D` / `WorldGen` / `WorldMesh` | `FLUX.1-dev` non-commercial weights + Inria / `nvdiffrast` NC submodules |
| `Depth Anything 3` (`DA3-GIANT`) | **`CC-BY-NC-SA-4.0`** pretrained weights |
| NVIDIA `Lyra 2.0` | Internal Scientific R&D weights |
| `2DGS` / `PGSR` / `MILo` | Upstream Inria non-commercial 3DGS license |
| **`facebook/map-anything-apache` + `ArthurBrussee/brush`** | **Clean `Apache-2.0` full-chain** (`map-anything` code + weights + `DINOv2` encoder + Rust/wgpu `brush`, bypassing `gsplat` Blackwell `sm_120` CUDA/MCMC bugs `#1053` and `#1040`) |

That narrowed our local RTX 5090 benchmark to the single full-chain `Apache-2.0` pipeline: **multi-view frames -> `facebook/map-anything-apache` (metric poses + sparse points) -> `ArthurBrussee/brush` (Rust/wgpu MCMC 3DGS) -> `charter-worlds@0.6.0` (`MIT`)**.

### 2. Sub-60-second full-chain `Apache-2.0` room baking works on one RTX 5090

We ran two strictly bounded `public-synthetic` scenes under Watchdog (`AllowKill`) + 2-second `vitals_monitor.py` telemetry (`$0.00`, `0` breaches, post-run idle `2,306 MiB`):

- **Scene A (`arch-room-gt`):** 32 views (`960×540`) rendered in headless Blender 5.0.1 of a known `8.0 m × 6.0 m × 3.2 m` textured room with a `0.6 m` central pillar, `1.4 m` arched doorway, and `1.0 m` wooden crate—run completely **blind** (zero GT poses/intrinsics passed to MapAnything) to measure exact pose and metric-scale error.
- **Scene B (`zing-chapel-rollout`):** 32 parallax frames sampled from a 193-frame (`832×480`) rollout of **`seedleap/zing-0.5`** (`Apache-2.0`, `fp8-ffn-optim`, `56.77 s`, `22,725 MiB` peak)—testing the complete **text -> `Apache-2.0` video world model -> `MapAnything-Apache` -> `Brush` -> `Charter Worlds v0.6.0`** chain.

First, an unpublished Blackwell (`sm_120`, PyTorch `2.10.0+cu128`, `bf16`) A/B on `facebook/map-anything-apache`'s `memory_efficient_inference` flag:

| MapAnything-Apache Mode (`bf16`, 32 views) | Infer Time | PyTorch Alloc Peak | Card Peak VRAM | Sim(3) ATE | Median Rot Err |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `memory_efficient_inference=False` | `8.81 s` *(incl. warmup)* | `16.87 GiB` | `25,164 MiB` | `1.2017 m` | `2.178°` |
| **`memory_efficient_inference=True`** | **`3.74 s`** (`6.40 s` Scene B) | **`8.86 GiB`** | **`12,960 MiB`** (`12,649` Scene B) | **`1.2017 m`** | **`2.178°`** |

`memory_efficient_inference=True` cuts card peak VRAM nearly in half with **`0.000°` rotation delta and `0.0000 m` ATE delta**—meaning it fits comfortably on 16 GB consumer cards, not just a 32 GB 5090.

Second, on **Scene B (`zing-chapel-rollout`)**, continuous parallax video converged remarkably fast in `Brush v0.3.0` (`3,731 MiB` peak VRAM, `175,372` final splats, `39.47 MiB` raw SH3 `.ply`):

| Brush `v0.3.0` Step Checkpoint | Elapsed (RTX 5090) | Held-Out 4-View PSNR (`000/008/016/024`) |
| :--- | ---: | ---: |
| **`5,000` steps** | **~`43 s`** | **`28.32 dB`** (`27.81 / 28.75 / 27.69 / 29.04`) |
| `10,000` steps | ~`86 s` | `28.49 dB` (`27.90 / 28.78 / 28.73 / 28.57`) |
| `15,000` steps | `129.94 s` | `28.46 dB` (`28.13 / 28.89 / 28.34 / 28.47`) |

Look at that plateau: **`5,000` steps already delivers `99.5%` of peak PSNR (`28.32` vs `28.49 dB`) in ~`43 s`**. Paired with `6.40 s` cached `MapAnything-Apache`, full-chain `Apache-2.0` reconstruction runs in **`~50 seconds` at `<= 12.6 GiB` VRAM**—and `charter-worlds@0.6.0` compresses that `39.47 MiB` `.ply` down to a **`2.87 MiB` `.spz` v3** (`13.73×`) rendering a crisp, sunlit gouache gothic chapel nave in our `25.99 KiB` gz WebGL2 Player.

### 3. The honest failure mode: blind 360° rings with occluders break MapAnything's positions

Scene A (`arch-room-gt`) taught an equally valuable lesson—one we would have missed if we had only benchmarked Scene B.

On Scene A, blind `MapAnything-Apache` nailed gravity within **`1.2°`** of pure OpenCV `-Y` and held median camera rotation error to **`2.178°`**, recovering a `6.03 × 2.61 × 5.30 m` cloud (`11.8–24.6%` smaller than GT `8.0 × 6.0 × 3.2 m`, matching its `26.15%` wider predicted focal length `472.6 px` vs GT `640 px`). **Yet Sim(3) ATE hit `1.2017 m` (`SE(3) 1.3955 m`).** Inspecting opposite-side cameras (`frame_000` at `+2.65 m` vs `frame_008` at `-2.65 m`, `5.30 m` apart) showed MapAnything collapsed their separation to `1.19 m` across the occluding central pillar and visually repetitive striped walls. Brush compensated for that `1.20 m` pose error by hitting the `500,000`-splat cap (`248.33 s`, `112.54 MiB` SH3 `.ply`) with prominent vertical foreground needle streaks in novel viewpoints.

Even on that degraded cloud, `charter-worlds@0.6.0`'s anisotropic `WalkGrid` (`49.2 ms` on 500k splats) still flagged **`25/25` center pillar cells blocked**, automatically spiral-snapped spawn onto open floor, built a `539,608 B` `room.collision.glb`, and blocked `8/8` physics rays with `0` clips. The capture takeaway is blunt: **continuous overlapping parallax trajectories beat sparse, occluded, visually symmetric 360° rings** for blind feed-forward pose models.

### 4. Four real-boundary bugs real Brush `.ply` files exposed inside `charter-worlds@0.6.0`

None of these showed up in our 169 unit/E2E tests on synthetic splats; every single one jumped straight out of real Brush outputs:

1. **`f_rest_0..44` is `76.3%` of file bytes for `5.6%–6.7%` RMS color energy—and tripped our `96 MiB` upload cap.** Brush's default 500k SH3 `.ply` (`112.54 MiB`) failed `ProjectStore.saveRoomSplat` (`PAYLOAD_TOO_LARGE > SPLAT_MAX_BYTES = 96 MiB`), even though `90 MB` of that file was higher-order SH discarded by both our SH0 WebGL2 renderer and SH0-honest engine baker. Baking with Brush `--sh-degree 0` cuts 500k splats from `112.54 MiB` to **`26.70 MiB` (`4.21×`)**, and `.spz` v3 cuts them to **`8.04 MiB` (`14.00×`)**.
2. **`Auto-Center & Floor` centroid spawning breaks front-hemisphere video bakes.** Placing spawn at the `p10..p90` XZ cloud centroid worked well on 360° Scene A, but on Scene B's forward sweep it dropped the player **`11.8 m` deep inside the foreground pew rows** (`2.41 m²` tight aisle pocket). Moving `spawnPose` to MapAnything's transformed **camera-0 vantage (`[-3.275, 1.77, 11.788]`)** immediately turned the same `.ply` into a gallery-grade chapel vista.
3. **`brush_app.exe v0.3.0` writes `0` bytes to redirected stdout pipes on Windows.** Headless integration cannot parse Brush's stdout for progress; it needs to watch `--export-path` `.ply` and optional `--eval-save-to-disk` outputs.
4. **Canonical un-mangled interchange beats engine-specific axis hacks.** Pre-scaling `.ply` ×100 for Unreal Engine 5 creates a `10,000×` room when UE5 plugins apply their own meter-to-centimeter conversion. Emitting strictly canonical formats in `charter-worlds export engine --commercial-only` passed **8/8 `zipfile.testzip()`** across both real Brush scenes:

| Scene | Raw Brush SH3 `.ply` | Godot `.ply` (`RDF` m) | Unity `.spz` v3 (`RUB` m) | UE5 `.ply` (`RDF` m) | glTF `.splat.glb` (`KHR_gaussian_splatting`) | `.collision.glb` |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| `arch-room-gt` (`500k`) | `112.54 MiB` | `26.70 MiB` (`4.21×`) | **`8.04 MiB` (`14.00×`)** | `26.17 MiB` (`4.30×`) | `28.61 MiB` (`3.93×`) | `539,608 B` |
| `zing-chapel-rollout` (`175k`) | `39.47 MiB` | `9.37 MiB` (`4.21×`) | **`2.87 MiB` (`13.73×`)** | `8.87 MiB` (`4.45×`) | `10.04 MiB` (`3.93×`) | `68,092 B` |

*(Why SPZ v4 and `.sog` stayed out of `v0.6.0`: browser `DecompressionStream("zstd")` is still missing (`mdn#29824`), Windows Node 24/26 hits silent `node:zlib` Zstd corruption (`nodejs/node#66465`), `.sog` needs `>60 kB` `webp.wasm` because browser WebP decoders premultiply alpha (`playcanvas/engine#10002`), and Khronos `KHR_gaussian_splatting_compression_spz_2` PR `#2531` remains an unmerged draft—leaving compliant `.splat.glb` uncompressed.)*

## Caveats

- **Front-hemisphere video bakes are not 360° rooms:** `zing-chapel-rollout` only swept a `1.51 m × 0.94 m` forward arc, so moving outside that ~`1.5 m` parallax frustum or turning `180°` honestly reveals dark void and stretched boundary needles. Full 360° walkability requires an overlapping multi-angle capture path (real smartphone walk-around or closed-loop camera orbit).
- **SH0 baking drops specular view-dependence:** Across our two matte/stylized indoor rooms, `sh_rest / sh_dc` RMS energy was only `5.6%–6.7%`, making SH0 an obvious win for file size and web bandwidth; glossy metallic or mirror-heavy interiors will lose specular highlights until optional SH1–3 baking lands.
- **Single-GPU measurements:** Timings and VRAM peaks reflect one Windows 11 workstation (`RTX 5090 32 GB`, PyTorch `2.10.0+cu128`, `Brush v0.3.0` Vulkan/wgpu); Linux/AMD or other VRAM tiers will vary.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-apache-3dgs-reconstruction-and-multi-engine-interchange.md`.
- `charter-worlds/charter-worlds`: [`v0.6.0`](https://github.com/charter-worlds/charter-worlds/releases/tag/v0.6.0) (`97adc02`, `isImmutable: true`, PRs `#22–#25`, `169/169` Vitest, `21` WCAG 2.1 AA axe audits, `25.99 KiB` gz Web Player, `0` CodeQL, Scorecard `8.2/10`, [`/handbook/engine-exports/`](https://charter-worlds.github.io/charter-worlds/handbook/engine-exports/)).
- Upstream `Apache-2.0` artifacts pinned in `CW-TRACKB-P7-008`: [`facebookresearch/map-anything`](https://github.com/facebookresearch/map-anything) (`v1.1.4`, `3d10cf7a`), [`facebook/map-anything-apache`](https://huggingface.co/facebook/map-anything-apache), [`ArthurBrussee/brush v0.3.0`](https://github.com/ArthurBrussee/brush/releases/tag/v0.3.0) (Windows zip SHA-256 `b68e3e9cf052d51bf3ee30776fa5a364de7f2ba13b58443128ff97bb7bcfcd6`), and [`seedleap/zing-0.5`](https://huggingface.co/seedleap/zing-0.5).
