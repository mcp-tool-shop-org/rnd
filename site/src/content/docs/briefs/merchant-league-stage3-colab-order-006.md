---
title: "106.9 GPU-hours on Colab T4s: what breaks in unattended multi-day evals"
description: "Operational field notes from merchant-league v0.5.2 Stage 3 (Order 006, 138.62 / 350.0 CU): single-shape G4 rejections, the 2-T4 ceiling, canary halts, and surviving host restarts."
date: 2026-12-10
status: confirmed
shelf: operational doctrine in colab-runner v0.3.1
---

## The question

When you scale a cloud GPU evaluation from a one-hour pilot to a multi-day `100+` GPU-hour matrix (`merchant-league v0.5.2`, `Order 006`), which failures actually cost compute units—and which operational guards pay for themselves immediately?

## What we found

- **Authoritative budget:** Stage 3 dropped the Colab account balance by **`138.62 / 350.0 CU`** (`3,031.61 -> 2,892.99 CU`, `0` active sessions at close) across `106.90` `Tesla T4` GPU-hours (`1.32 CU/hr`), completing `8/8` `Qwen2.5-14B` seeds (`75.00 CU`) and `8/8` `Qwen2.5-7B` seeds (`33.22 CU`).
- **Two zero-cost upstream/pool boundaries:**
  - **`google-colab-cli 0.8.0` rejected `G4` at `0.00 CU`:** the CLI sent `shape=hm` (high-memory), which single-shape `G4` rejects upstream (`#345`). Upgrading to `0.8.1` and `colab-runner v0.3.1` fixes shape selection.
  - **2-T4 concurrent ceiling (`HTTP 412` at `0.00 CU`):** opening a third concurrent T4 returned `HTTP 412 "Allocation refused (precondition failed)"`, pinning clean shard parallelism at `<= 2` T4s per account.
- **One canary gate saved ~`46 CU`:** `Mistral-Nemo-12B` seed `s101` (`5.00 h`, `6.60 CU`) completed cleanly and halted immediately at `5/36` `wrong_part_refusals` in `talk` rather than burning seven additional seeds.
- **Host-restart attrition (`26.15 CU`) disappeared once launchers left the agent process tree:** Early agent-host restarts killed `19.81 h` of in-flight launcher processes (`colab_runner stop` cleaned up every orphan; zero partial outputs kept). Moving remaining split `talk`/`silent` `14B` windows to self-deleting one-shot Windows Task Scheduler tasks decoupled cloud runtimes from host freezes completely.

## Caveats

- Overlapping `2× T4` windows mean the sum of `rate × elapsed_h` (`140.98 CU`) slightly overstates the authoritative account-balance drop (`138.62 CU`); always reconcile against account balance rather than wall-clock sums alone.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-10-merchant-league-v0-5-2-stage3-colab-order-006.md` and `experiments/colab-golden-path/data/units-ledger.md`.
- `mcp-tool-shop-org/colab-runner`: [`v0.3.1`](https://github.com/mcp-tool-shop-org/colab-runner/releases/tag/v0.3.1).
