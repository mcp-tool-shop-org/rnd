---
title: "Running open-weight world models and 4M-splat 3DGS rooms on one RTX 5090"
description: "What actually broke—and what worked—when we benchmarked Zing-0.5, Iris-5B, and FlashWorld at $0.00 on a 32 GB workstation and wired them into a browser studio."
date: 2026-12-10
status: confirmed
shelf: shipped in charter-worlds v0.2.0
---

## The question

Can a single developer workstation (one 32 GB RTX 5090, 64 GB host RAM, `$0.00/s` inference) serve open-weight walkable rooms live to a browser studio without blowing VRAM, triggering host OOMs, or hiding non-commercial model licences inside an MIT codebase?

## What we found

- **Quantizing attention to FP8 broke camera fidelity; quantizing only the FFN saved `7.6 GiB` cleanly.**
  On `seedleap/zing-0.5` (`832×480`, `Apache-2.0`), naive BF16 passed `10/12` 5-Gate cells (`storybook-gouache` `3/3` at `0.9675` mean return-gaze cosine; `chiaroscuro-oil-impasto` `3/3` at `0.8939`) but briefly spiked to `30,930 MiB` during VAE decode. Adding temporal chunked `Wan2.2` VAE decode + `sageattention-1.0.6` and running a controlled A/B showed why blind quantization hurts world models:
  - Quantizing all `300` linear layers (`fp8-sm120-optim`) hit the lowest VRAM (`20,886 MiB`) and fastest speed (`6.48–7.71 fps`), **but backward optical flow degraded (`3/4` action directions on `market-square`)**.
  - Quantizing only the **`60` FFN linears** while leaving all `240` attention linears in BF16 (`fp8-ffn-optim`) preserved **`4/4` action fidelity across every cell**, held `5.96–7.36 fps` offline (`4.20 fps` live 1-latent-block streaming inside `@ai-rpg-engine/sidecar` Play Mode), and cut peak card VRAM by **`7,622 MiB`** (`23,308 MiB` bench / `21,224 MiB` live).
- **Host RAM—not GPU VRAM—was the first failure mode on `ABot-World-0-5-5B-Iris` (`1280×704`, `Apache-2.0`).**
  Upstream `load_streaming_model()` deserialized the diffusion backbone and `uMT5-XXL` in CPU memory simultaneously, driving host RAM from `36.5%` to **`90.73%`** while GPU VRAM sat idle at `2,578 MiB`. Our 2-second `vitals_monitor.py` sidecar tripped its `>= 85%` soft-abort before a hard crash. Staging `Generator` (`bfloat16`) onto `cuda:0` first and loading `uMT5-XXL` via `meta` + `mmap=True` dropped peak host RAM to **`50.76%`**, unlocking `12/12` completed cells (`10/12` full pass, `12/12` `4/4` action fidelity, `3.56 fps` mean).
- **Real C++ `spz 1.1.0` FlashWorld bakes exposed four bugs synthetic tests never saw.**
  Baking `4,055,040`-Gaussian SPZ v3 rooms on the RTX 5090 took `21.61–29.40 s` (`63.13–64.02 MiB` `.spz`, `25,562 MiB` peak VRAM). Opening those genuine Niantic C++ files in our browser WebGL2 viewer immediately caught:
  1. SPZ v3 smallest-three quaternions unpack in descending order (`c = 3 -> 0`), not ascending (`0 -> 3`).
  2. Real FlashWorld Gaussian scales have a `0.0011 m` median (`p5 = 0.0001 m`); clamping at `0.002 m` inflated every splat 2–20× until we lowered the floor to `1e-5 m`.
  3. 24-view `704×480×2` clouds exceed `4M` Gaussians / `64 MiB`, requiring `10M` / `96 MiB` caps.
  4. Single-pass `O(N)` `256`-bin opacity histogram decimation down to `262,144` splats brought load time to `~1.3 s` and sustained **`60 FPS`** WebGL2 walking with live Play Mode subtitles and WebGL2 `Pin Frame (<= 44 KB)`.

## Caveats

- **Licence boundary:** `Zing-0.5` and `Iris-5B` are `Apache-2.0`, but `imlixinyang/FlashWorld` carries `CC-BY-NC-SA-4.0` weights. Neither weights nor generated `.spz` clouds are committed to `charter-worlds` or `rnd-data`—only sanitized benchmark telemetry is published.
- **Single-room scope in `v0.2.0`:** Multi-room Web Worker `.spz` LRU caching, directional entry poses, and `--commercial-only` portable bundle export are queued for `charter-worlds v0.3.0`.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-charter-worlds-local-5090-world-models-and-3dgs.md` and `licences/registry.json`.
- `mcp-tool-shop-org/rnd-data`: [`runs/charter-worlds--trackb-5090-20261209/`](https://github.com/mcp-tool-shop-org/rnd-data/tree/main/runs/charter-worlds--trackb-5090-20261209) (`18` SHA-256-pinned public telemetry files, `81,919` bytes, `CC BY 4.0`, PR `#20` `4d85469`).
- `charter-worlds/charter-worlds`: [`v0.2.0`](https://github.com/charter-worlds/charter-worlds/releases/tag/v0.2.0) (`aacfd7a`, npm `charter-worlds@0.2.0` OIDC SLSA v1).
