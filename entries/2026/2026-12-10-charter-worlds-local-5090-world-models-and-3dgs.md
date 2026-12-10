---
id: 2026-12-10-charter-worlds-local-5090-world-models-and-3dgs
title: "Charter Worlds on a single 32 GB RTX 5090: world-model quantization, low-RAM loading, and SPZ v3 browser rendering"
date: 2026-12-10
kind: finding
relevance: act
fields: [world-models, 3dgs, local-ai, quantization, webgl]
tags: [charter-worlds, zing-0.5, iris-5b, flashworld, spz, rtx-5090, fp8, webgl2]
---

## Summary

Across four bounded `$0.00` RTX 5090 (32 GB SM120, Windows 11) benchmark windows for `charter-worlds/charter-worlds` (`v0.1.0` → `v0.2.0`), we evaluated three open-weight world models—`seedleap/zing-0.5` (`Apache-2.0`), `acvlab/ABot-World-0-5-5B-Iris` (`Apache-2.0`), and `imlixinyang/FlashWorld` (`CC-BY-NC-SA-4.0`)—against the same 5-Gate CV rubric and live studio loop. The headline engineering lessons were all non-obvious until measured on real weights: quantizing every linear layer of `Zing-0.5` to SM120 FP8 broke backward optical-flow fidelity (`3/4`), whereas quantizing only the `60` FFN linears while keeping attention in BF16 held `4/4` directionality and cut `7,622 MiB` off peak card VRAM; staging `Iris-5B` directly onto GPU before loading `uMT5-XXL` dropped peak host RAM from a `90.73%` soft-abort to `50.76%`; and loading genuine Niantic C++ `spz 1.1.0` FlashWorld outputs into our browser WebGL2 renderer uncovered four real format incompatibilities that synthetic `.spz` tests missed.

## Key points

- **Why partial FP8 beat full FP8 on `seedleap/zing-0.5` (`832×480`, `Apache-2.0`).**
  - Baseline unoptimized BF16 passed `10/12` cells across 3 rooms × 4 painterly Constraint-Charm presets (`storybook-gouache` `3/3` at `0.9675` mean return-gaze cosine; `chiaroscuro-oil-impasto` `3/3` at `0.8939`), running `6.21 fps` steady (`385`-frame rollouts) with a single-sample VAE-decode VRAM spike to `30,930 MiB`.
  - Adding temporal chunked/tiled `Wan2.2` VAE decode + zero-`.item()` attention (`sageattention-1.0.6`) and running a head-to-head quantization A/B revealed a sharp split:
    - `bf16-optim`: `2/2` full 5-Gate pass, `5.15 / 7.49 fps`, `25,586 MiB` peak card VRAM.
    - `fp8-sm120-optim` (all `300` linear layers in FP8): lowest peak VRAM (`20,886 MiB`) and fastest (`6.48 / 7.71 fps`), **but dropped to `1/2` pass** (`market-square` backward motion failed Gate 2 at `3/4` directions).
    - **`fp8-ffn-optim` (`60` FFN linears in FP8, `240` attention linears kept in BF16):** **`2/2` full pass (`4/4` directions on both cells)**, `5.96 / 7.36 fps`, and `23,308 MiB` peak card VRAM (`-7,622 MiB` vs. baseline).
  - Wired into `ws_worker.py --backend zing-0.5 --precision auto` behind `/api/stage` alongside `@ai-rpg-engine/sidecar` (`v3.12.0`) Play Mode, live browser streaming reached **`4.20 fps` steady** (`140 ms` initial anchor TTFF, `21,224 MiB` peak VRAM, `46.31 °C` peak temp, `0` console/HTTP errors).

- **Why `ABot-World-0-5-5B-Iris` (`1280×704`, `Apache-2.0`) soft-aborted on 64 GB RAM—and the staging fix.**
  - On Window 1, upstream `load_streaming_model()` deserialized the diffusion backbone and text encoder simultaneously in CPU RAM, spiking host RAM from `36.5%` to **`90.73%`** before touching GPU VRAM (`2,578 MiB`, `31.3 °C`). Our 2-second `vitals_monitor.py` sidecar tripped its `>= 85%` soft-abort cleanly before Windows OOM or Watchdog kill.
  - Patching `bench/colab/gpu_iris.py` to stage `Generator` (`bfloat16`) onto `cuda:0` first, load `uMT5-XXL` via `meta` + `mmap=True` + `assign=True` second, and load `FantasyDecoder` + `Wan2.2_VAE` third cut peak host RAM to **`50.76%`** (`-39.97` percentage points). `Iris-5B` then completed `12/12` cells (`10/12` full 5-Gate pass, `12/12` `4/4` action fidelity, `3.56 fps` mean).

- **Four real-world Niantic C++ `spz 1.1.0` incompatibilities caught only against real FlashWorld bakes.**
  - On RTX 5090 (after applying 2-phase GPU `bfloat16` UMT5 pre-encode + FP8 GeMM to avoid the same `86–88%` CPU RAM spike), FlashWorld baked `4,055,040`-Gaussian SPZ v3 rooms in **`21.61–29.40 s`** (`63.13–64.02 MiB` `.spz`, `25,562 MiB` peak VRAM, `51.3 °C`, `0` breaches).
  - Feeding those genuine C++ `spz 1.1.0` files into Charter Worlds' pure-TypeScript WebGL2 viewer surfaced four bugs synthetic tests never triggered:
    1. **SPZ v3 smallest-three quaternion bit order:** `nianticlabs/spz` (`load-spz.cc:360`) unpacks components in descending order (`c = 3 -> 0`), not ascending (`0 -> 3`).
    2. **Sub-millimeter Gaussian scales:** real FlashWorld splats have a `0.0011 m` median linear scale (`p5 = 0.0001 m`); a `0.002 m` floor inflated splats 2–20×. Lowering the floor to `1e-5 m` restored sharp masonry and candles.
    3. **Real 24-view ceilings:** `704×480×2` FlashWorld clouds carry `4,055,040` Gaussians (`63–64 MiB`), requiring `96 MiB` and `10M`-Gaussian caps (up from `64 MiB` / `4M`).
    4. **Browser decode budget:** single-pass `O(N)` `256`-bin opacity histogram + Bresenham uniform sampling decimated `4.05M` Gaussians down to `262,144` splats in `~1.3 s`, rendering live at **`60 FPS`** in WebGL2 alongside Play Mode and WebGL2 `Pin Frame (<= 44 KB)`.

- **Honest licence boundary (`Apache-2.0` vs. `CC-BY-NC-SA-4.0`).**
  - `Zing-0.5` and `Iris-5B` carry `Apache-2.0` weights suitable for commercial game pipelines, whereas `imlixinyang/FlashWorld` carries `CC-BY-NC-SA-4.0`. FlashWorld weights and generated `.spz` files stay strictly local/gitignored (`0` committed to git or npm); Charter Worlds' Phase 4 roadmap adds per-asset `provenance.license` tagging and `--commercial-only` bundle filtering rather than shipping NC outputs.

## Studio relevance

`act`: Use `fp8-ffn-optim` (FFN-only FP8, BF16 attention) as the default SM120 optimization pattern for Wan2.2-family world models; require staged GPU weight loading (`meta`/`mmap`) on any 5B+ model paired with `uMT5-XXL`; keep `CC-BY-NC-SA-4.0` 3DGS bakes strictly isolated from commercial/MIT artifacts; and carry the `.ply` decimation parity + Web Worker LRU cache forward into Charter Worlds Phase 4 (`v0.3.0`).

## Claims

- [verified] [c-45d6ce78] On RTX 5090 (32 GB SM120), `seedleap/zing-0.5` (`Apache-2.0`) with `fp8-ffn-optim` (`60` FFN linears in FP8, `240` attention linears in BF16) + chunked Wan2.2 VAE + `sageattention-1.0.6` passed `2/2` full 5-Gate A/B cells (`4/4` action directions) at `5.96–7.36 fps` and `23,308 MiB` peak card VRAM (`-7,622 MiB` vs. Window 1 BF16 baseline `30,930 MiB`), whereas quantizing all `300` linears (`fp8-sm120-optim`) dropped Gate 2 action fidelity to `3/4` on `market-square`. (via: `rnd-data` `runs/charter-worlds--trackb-5090-20261209/files/window2-zing_ab_comparison.json` and `window2-zing-ffn-vitals-summary.json`, 2026-12-09)
- [verified] [c-370fbe7d] Staging `acvlab/ABot-World-0-5-5B-Iris` (`Apache-2.0`) `Generator` directly onto `cuda:0` before `meta`/`mmap` `uMT5-XXL` loading reduced peak host RAM from a `90.73%` proactive soft-abort (`2,578 MiB` VRAM) to `50.76%` across `12/12` cells (`10/12` 5-Gate pass, `12/12` `4/4` action fidelity, `3.56 fps` mean). (via: `rnd-data` `runs/charter-worlds--trackb-5090-20261209/files/window1-vitals-summary.json`, `window2-iris-vitals-summary.json`, and `window2-iris_results.json`, 2026-12-09)
- [verified] [c-bf0f1fe7] Real RTX 5090 `imlixinyang/FlashWorld` (`CC-BY-NC-SA-4.0`) bakes completed in `21.61–29.40 s` (`4,055,040` Gaussians, `63.13–64.02 MiB` SPZ v3, `25,562 MiB` peak card VRAM, `0` vitals breaches) and exposed four real Niantic `spz 1.1.0` compatibility requirements (`c = 3 -> 0` quaternion bit order, `1e-5 m` scale floor, `96 MiB` / `10M`-Gaussian caps, and `O(N)` `256`-bin `262,144`-splat `~1.3 s` WebGL2 decimation achieving `60 FPS`). (via: `rnd-data` `runs/charter-worlds--trackb-5090-20261209/files/phase3b-flashworld_results.json`, `phase3b-vitals-summary.json`, and `charter-worlds` PR `#8` `b8817b1`, 2026-12-10)

## Sources

- [primary] https://github.com/charter-worlds/charter-worlds/releases/tag/v0.2.0 — Charter Worlds `v0.2.0` release (zero-dependency `.ply`/`.spz` codec, WebGL2 EWA 3DGS viewer, and `Zing-0.5` / `Iris-5B` Track B harness, 2026-12-10).
- [primary] https://github.com/mcp-tool-shop-org/rnd-data/tree/main/runs/charter-worlds--trackb-5090-20261209 — Public SHA-256-pinned telemetry bundle (`18` files, `81,919` bytes, CC BY 4.0, merged via PR `#20` `4d85469`, 2026-12-10).
- [primary] https://huggingface.co/seedleap/zing-0.5 — `seedleap/zing-0.5` (`Apache-2.0`) model card and weights metadata (read 2026-12-10).
- [primary] https://huggingface.co/acvlab/ABot-World-0-5-5B-Iris — `acvlab/ABot-World-0-5-5B-Iris` (`Apache-2.0`) model card and weights metadata (read 2026-12-10).
- [primary] https://huggingface.co/imlixinyang/FlashWorld — `imlixinyang/FlashWorld` (`CC-BY-NC-SA-4.0`) model card confirming non-commercial share-alike weight licensing (read 2026-12-10).
- [primary] https://github.com/nianticlabs/spz — Niantic Labs `spz` (`MIT`) reference C++ codec (`load-spz.cc` SPZ v3 smallest-three quaternion layout, read 2026-12-10).
