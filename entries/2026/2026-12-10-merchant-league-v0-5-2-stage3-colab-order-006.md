---
id: 2026-12-10-merchant-league-v0-5-2-stage3-colab-order-006
title: "Running 106.9 hours of unattended Colab T4 evaluations: Order 006 operational findings"
date: 2026-12-10
kind: finding
relevance: act
fields: [colab, evals, operations, agents]
tags: [merchant-league, colab-runner, t4, g4, a100, task-scheduler, budget]
---

## Summary

Stage 3 of the `merchant-league v0.5.2` (`5ba0553e`) Colab evaluation campaign (`Order 006`) completed `8/8` `Qwen2.5-14B` seeds, `8/8` `Qwen2.5-7B` seeds, and a `Mistral-Nemo-12B` canary across `106.90` GPU-hours at an authoritative account-balance drop of **`138.62 / 350.0 CU`** (`3,031.61 -> 2,892.99 CU`, `0` sessions at close). Beyond model outcomes, running a multi-day campaign surfaced four concrete operational limits in Google Colab's paid GPU pool and Windows launcher lifecycle that directly shape how we schedule long cloud jobs.

## Key points

- **Non-T4 pool failures cost `0.00 CU` when caught at open time—and exposed a `google-colab-cli 0.8.0` bug.**
  - Three non-T4 attempts (`A100_80GB` ×2 timing out after `180 s` on `colab new`, and `G4/high-mem` rejected immediately) spent `0.00 CU`.
  - Root cause on `G4`: `google-colab-cli 0.8.0` sent `shape=hm` (high-memory), which single-shape `G4` rejects upstream (`#345`). Upgrading to `google-colab-cli 0.8.1` and explicit shape handling in `colab-runner v0.3.1` closes that launch bug.
- **Hard 2-T4 concurrent account ceiling (`HTTP 412`).**
  - Probing a third concurrent `Tesla T4` session returned `HTTP 412 "Allocation refused (precondition failed)"` at `0.00 CU`, establishing `2` simultaneous T4 windows as the clean sharding limit on this account (`1.32 CU/hr` per window).
- **Canary gates save compute (`Mistral-Nemo-12B` halted at `6.60 CU`).**
  - `Mistral-Nemo-12B` seed `s101` (`5.00 h`, `6.60 CU`) completed cleanly (`done`), then halted immediately at the canary gate after logging `5/36` `wrong_part_refusals` in `talk`, preventing ~`46 CU` of wasted remaining seeds.
- **Host-restart attrition (`26.15 CU`) solved by detached OS Task Scheduler launchers.**
  - Mid-campaign host restarts/freezes terminated child launcher processes (`19.81 h`, `26.15 CU` lost; orphans stopped cleanly via `colab_runner stop` with zero unverified results kept).
  - Starting `2026-12-09T05:53Z`, launching remaining split `talk`/`silent` `14B` windows from one-shot Windows Task Scheduler tasks (outside the agent host process tree, self-deleting on exit) eliminated launcher kills completely.

## Studio relevance

`act`: Keep `colab-runner` capped at `<= 2` concurrent `T4` shards per account; require `google-colab-cli >= 0.8.1` before retrying `G4` windows; keep 1-seed canary gates mandatory before full 8-seed fan-outs; and launch multi-hour remote jobs via detached OS tasks so agent-host restarts never orphan or abort live cloud windows.

## Claims

- [verified] [c-6992cbb6] `Stage 3` (`merchant-league v0.5.2` @ `5ba0553e`, Order `006`) dropped the Colab account balance by `138.62 CU` (`3,031.61 -> 2,892.99 CU`, within the `350.0 CU` cap) across `106.90 h` of `T4` runtime (`1.32 CU/hr`), completing `8/8` `Qwen2.5-14B` seeds (`75.00 CU`), `8/8` `Qwen2.5-7B` seeds (`33.22 CU`), and halting `Mistral-Nemo-12B` at the `1-seed` canary (`6.60 CU`, `5/36` `wrong_part_refusals` in `talk`). (via: `experiments/colab-golden-path/data/units-ledger.md`, 2026-12-09)
- [verified] [c-d2130f2d] `google-colab-cli 0.8.0` failed to open `G4` instances because it sent `shape=hm` to single-shape `G4` (`0.00 CU`), while a third concurrent `T4` returned `HTTP 412 "Allocation refused (precondition failed)"` (`0.00 CU`); moving multi-hour split-seed launchers into self-deleting Windows Task Scheduler tasks eliminated the host-restart losses (`26.15 CU` prior to `2026-12-09T05:53Z`). (via: `experiments/colab-golden-path/data/units-ledger.md`, 2026-12-09)

## Sources

- [rig] `experiments/colab-golden-path/data/units-ledger.md` — Authoritative Stage 3 Order `006` Colab CU ledger (`3,031.61 -> 2,892.99 CU`, 2026-12-09).
- [primary] https://github.com/mcp-tool-shop-org/colab-runner/releases/tag/v0.3.1 — `colab-runner v0.3.1` release with hardened session lifecycle and OpenSSF Best Practices `#17883` (2026-12-09).
