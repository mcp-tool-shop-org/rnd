---
title: "Why tool-use separation collapses in 7B–14B quantized market agents"
description: "1,728 scored Tesla T4 decisions on merchant-league v0.5.1 across Qwen2.5-7B, Granite-3.3-8B, and Qwen2.5-14B expose three distinct local-serving compliance failure modes."
date: 2026-12-06
status: confirmed
shelf: not yet (v0.5.2 tool-finalization fix queued)
---

## The question

After `merchant-league v0.5.1` (`1bcf321c`) removed `response_format` from tool-bearing `llama-server` requests and sanitized truncated tool calls so `HTTP 400`/`500` errors dropped to zero, does giving 7B–14B open-weight `Q4_K_M` agents live market-preview tools (`control` and `on` arms vs. `off`) produce measurable regret reduction or EV lift under strict `Tesla T4` card homogeneity?

## What we found

- **Protocol transport reached zero infrastructure errors (`1,728` scored decisions, `n_seeds = 8`, `n_states = 96`):** Across all three completed models (`576` scored decisions each across `talk` and `silent`), `v0.5.1` logged **`0` HTTP 400/500 errors**, **`0` voided games**, and **`0/1,332` (`0.0000`) delivered `wrong_part_refusals`**.
- **Strict Jinja preflight caught `Mistral-Nemo-12B` cleanly (`HTTP 400`):** `llama-server b12969 --jinja` rejected synthetic tool-call IDs (`Tool call IDs should be alphanumeric strings with length 9!`) on Wave 2's first `branch` round; Wave 2 switched cleanly to `ibm-granite/granite-3.3-8b-instruct-Q4_K_M` after adding a 1-second `POST /apply-template` preflight gate.
- **Three model-scale failure modes collapsed `off` / `control` / `on` separation (`milli-CRED` units):**
  - **`Qwen2.5-7B-Q4_K_M` (`35.62 CU`):** Used preview tools (`1.04–2.79` calls/state on `control`/`on`), yet failed final ACT JSON validation `95–96/96` times (`score_norm = 0.5295` `talk` / `0.5477` `silent`, paired `diff = 0.0000`).
  - **`Granite-3.3-8B-Q4_K_M` (`27.60 CU`):** Achieved high ACT compliance in `talk` (`5–41/96` refusals vs. `93–96/96` in `silent`), beating `7B` in `talk` `mean_ev` (`-105,236` vs. `-112,108`), but emitted **`0.00` tool calls** across all `192` tool-eligible states.
  - **`Qwen2.5-14B-Q4_K_M` (`44.97 CU`):** Hit the matrix high in `talk` (`score_norm = 0.5572`, `mean_regret = 8,788.8`) and logged a single `+1,467.25` milli-CRED revision in `silent/control` (`mean_ev` diff `+15.28`, `sign_p = 1.00000`). However, dropping `response_format` on tool arms coincided with a **4x–15x `no_reply` spike** (`70–75/96` `talk`, `74–76/96` `silent` vs. `18/96` and `5/96` on `off`).

## Caveats

- **Small quantized weights only:** All three models were evaluated at `Q4_K_M` on `15,360 MiB` `Tesla T4` cards with `max_output_tokens = 1024`; tool-arm `no_reply` likely mixes token truncation with missing post-tool `SCHEMA_COMMIT` triggering.
- **Budget discipline:** Total Stage 2 spend across `v0.5.0` repros, `L4` pilot, pool checks, and Order `004` (`130.52 CU`) was **`152.61 / 330.0 CU` cap** (`3,031.61 CU` final balance).

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-06-merchant-league-v0-5-1-stage2-t4-matrix.md` and `experiments/colab-golden-path/data/units-ledger.md`.
- `mcp-tool-shop-org/merchant-league`: `v0.5.1` (`1bcf321c`).
- Hugging Face Dataset: [`mcp-tool-shop/merchant-league-v051-t4-evals`](https://huggingface.co/datasets/mcp-tool-shop/merchant-league-v051-t4-evals) (`SHA-256`: `5e8333c6...`, `49c19498...`, `962f9257...`, `262061b9...`, `f59d91f7...`, `276f2748...`).
