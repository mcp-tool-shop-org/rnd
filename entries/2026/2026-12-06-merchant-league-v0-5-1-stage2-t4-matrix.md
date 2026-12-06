---
id: 2026-12-06-merchant-league-v0-5-1-stage2-t4-matrix
title: "merchant-league v0.5.1 Stage 2: 1,728-decision T4 matrix and tool-arm compliance bottlenecks"
date: 2026-12-06
kind: finding
relevance: act
fields: [agents, evals, tool-use, llama-cpp, game-design]
tags: [merchant-league, colab, qwen2.5, granite-3.3, mistral-nemo, tool-use, evaluation]
---

## Summary

Following live XRPL Testnet qualification and 25-wave hardening (`v0.5.0`), `mcp-tool-shop-org/merchant-league` shipped `v0.5.1` (`1bcf321c`) to omit `response_format` alongside `tools` on local `llama-server` calls and sanitize truncated tool arguments before Jinja re-rendering. Across a strict-homogeneity 8-seed `T4/standard` Stage 2 Evaluation Mode matrix (`1,728` scored decisions across three open-weight models in `Q4_K_M`, `n_states = 96` per arm × condition), protocol delivery reached **`0` HTTP 400/500 errors**, **`0` voided games**, and **`0/1,332` (`0.0000`) `wrong_part_refusals`** — while exposing three sharp model-side bottlenecks that collapse `off` / `control` / `on` tool-revision separation at 7B–14B scale.

## Key points

- **Strict homogeneous `T4/standard` design (`v0.5.1` @ `1bcf321c`).**
  - All three waves ran on `Tesla T4` (`15,360 MiB` VRAM, `1.32 CU/hr`) with identical `llama.cpp b12969` CUDA 12.8 flags (`-ngl 99 -np 1 -c 24576 -fa on -ctk q8_0 -ctv q8_0 -b 2048 -ub 512 --cache-ram 0 --no-cache-prompt --no-cache-idle-slots --no-context-shift --jinja`, `temperature = 0.0`, `seed = 42`, `max_output_tokens = 1024`), 8 Latin-square seeds × 4 rotations (`32` `talk` + `32` `silent` games per model), and 3 stratified checkpoints (`96` states per condition/arm).
- **Real-boundary Jinja autoparser exclusion (`Mistral-Nemo-12B`).**
  - Wave 2 canary (`bartowski/Mistral-Nemo-Instruct-2407-GGUF`, `9,113 MiB` VRAM) passed `4/4` `talk` `play` games cleanly, then failed on `league-eval branch` with `llama-server b12969 --jinja` HTTP 400: `raise_exception("Tool call IDs should be alphanumeric strings with length 9!")`. Rather than patching prompt templates mid-eval, Mistral-Nemo-12B was excluded cleanly, a 1-second `tools`-bearing `POST /apply-template` preflight gate was added, and Wave 2 ran on `ibm-granite/granite-3.3-8b-instruct-Q4_K_M`.
- **Three distinct failure modes collapsed `off` / `control` / `on` separation at 7B–14B (`milli-CRED` units):**
  - **`Qwen/Qwen2.5-7B-Instruct-Q4_K_M` (`5,189 MiB`, `35.62 CU`):** Actively invoked tools (`2.14` calls/state in `talk/control`, `1.48` in `talk/on`, `2.79` in `silent/control`, `1.04` in `silent/on`), and surfaced isolated positive revisions (`+920.50` `rev_gain_ev` in `talk/on`; `+3.25` in `silent/control`), but failed final ACT bundle validation `95–96/96` times (`score_norm` `0.5295` `talk` / `0.5477` `silent`, paired `diff = 0.0000`, `sign_p = 1.00000`).
  - **`ibm-granite/granite-3.3-8b-instruct-Q4_K_M` (`7,053 MiB`, `27.60 CU`):** Emitted **`0.00` tool calls** across all `192` tool-eligible states. Showed a stark `talk` vs. `silent` compliance split (`act_inv` `5/96` `off`, `41/96` `control`, `9/96` `on` in `talk` vs. `92–96/96` in `silent`) and topped `Qwen2.5-7B` in `talk` `mean_pbrs` (`-581.9` vs. `-863.7`), yet produced identical fallback decisions across arms (`diff = 0.0000`).
  - **`Qwen/Qwen2.5-14B-Instruct-Q4_K_M` (`10,913 MiB`, `44.97 CU`):** Reached the matrix high in `talk` (`score_norm = 0.5572`, `mean_ev = -103,538.8`, `mean_regret = 8,788.8`) and delivered a single `+1,467.25` `milli-CRED` positive revision in `silent/control` (`mean_ev` diff `+15.28`, `sign_p = 1.00000`). Crucially, omitting `response_format` on tool-bearing arms caused `no_reply` to jump **4x–15x** (`70–75/96` `talk`, `74–76/96` `silent` vs. `18/96` and `5/96` on `off`).
- **Budget accounting.**
  - Total Stage 2 balance drop from `3,184.22 CU` to `3,031.61 CU` across `v0.5.0` repros, `L4` pilot, pool checks, and Order `004` (`130.52 CU` balance drop across 3 models + diagnostics) stayed at **`152.61 / 330.0 CU` cap** (`46.2%` used; `177.39 CU` unspent headroom).

## Studio relevance

`act`: Before committing Stage 3 `A100` compute on larger weights (`14B`/`32B`), inspect `14B` `no_reply` tool-arm transcripts locally in `merchant-league` (`v0.5.2`) to resolve `SCHEMA_COMMIT` / tool-finalization exits and 9-char tool-call-ID preflight/normalization (`Mistral-Nemo`), and evaluate `Qwen2.5-7B` `act_inv` schema friction.

## Claims

- [verified] [c-93a17402] On `merchant-league` `v0.5.1` (`1bcf321c`) across `1,728` scored `T4/standard` decisions (`3` models × `2` conditions × `3` arms × `96` states, `n_seeds = 8`), protocol delivery achieved `0` HTTP 400/500 errors, `0` voided games, and `0/1,332` (`0.0000`) delivered `wrong_part_refusals`. (via: `report-003-ml-v0-5-1-t4-matrix-complete.md` and local `league-scorer` reports, 2026-12-06)
- [verified] [c-52e81b44] `Qwen2.5-14B-Q4_K_M` achieved `talk` `score_norm = 0.5572` (`mean_regret = 8,788.79`), while `no_reply` increased `4x–15x` on tool-enabled arms (`70–75/96` `talk`, `74–76/96` `silent` vs. `18/96` and `5/96` `off`) when `response_format` is omitted for `llama-server` tool compatibility; `Granite-3.3-8B` made `0.00` tool calls across all `192` states; `Qwen2.5-7B` hit `95–96/96` ACT bundle validation refusals. (via: merged `report.json` tables, SHA-256 `5e8333c6...` / `49c19498...` / `962f9257...` / `262061b9...` / `f59d91f7...` / `276f2748...`, 2026-12-06)
- [verified] [c-64d09e18] Actual Stage 2 Colab spend reconciled in `experiments/colab-golden-path/data/units-ledger.md` totaled `152.61 CU` (`3,184.22 -> 3,031.61 CU`, within the `330.0 CU` Stage 2 cap; Order `004` `T4` drop `130.52 CU`). (via: `units-ledger.md`, 2026-12-06)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/merchant-league/commit/1bcf321c1f2f0481aa3114a2eb752aac424382f6 — `merchant-league` `v0.5.1` (`llama-server` `tools` + `SCHEMA_COMMIT` finalization & malformed arg sanitization, 2026-12-03).
- [primary] https://huggingface.co/datasets/mcp-tool-shop/merchant-league-v051-t4-evals — Published Parquet dataset (`model_arm_summary.parquet`, `pairwise_contrasts.parquet`) backing the 3-model `T4/standard` readout (2026-12-06).
- [rig] `experiments/colab-golden-path/data/units-ledger.md` — Stage 2 per-window and account-balance CU reconciliation (`3,184.22 -> 3,031.61 CU`, 2026-12-06).
