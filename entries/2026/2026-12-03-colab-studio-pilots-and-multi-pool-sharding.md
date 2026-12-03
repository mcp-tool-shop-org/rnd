---
id: 2026-12-03-colab-studio-pilots-and-multi-pool-sharding
title: "Colab studio pilots (2.214 CU) and horizontal multi-pool GPU/TPU sharding ceilings"
date: 2026-12-03
kind: finding
relevance: act
fields: [gpu-computing, compute, evaluation, testing]
tags: [colab, colab-runner, repro-audit, ai-playtest, multi-pool, l4, a100]
---

## Summary

Follows [[2026-11-29-useful-background-work-for-cloud-tpus-and-gpus-seeds-68-and-69]] with live studio measurements from
two paid Google Colab pilots executed through `mcp-tool-shop-org/colab-runner` on `2026-12-01` (`2.214 CU` total booked
across both lanes) and documents the measured horizontal concurrency ceilings enforced on our Colab Ultimate account.
Both pilots confirmed that cheap `L4` (`~2.0–2.3 CU/h`) and `A100` windows deliver zero-hallucination bug-repro
screening (`0` false positives / `0` hallucinated APIs) and multi-family local-model playtesting (`0%` parser unknown
across `75` turns) when paired with strict setup validation and AST context slicing, while multi-pool horizontal
sharding bypasses `G4` `503` stockouts cleanly across up to `20` concurrent sessions.

## Key points

- **Pilot Lane 1 — `v2` `14B + AST` Repo Repro-Audit (`1.576 CU` total across 2 repos).**
  - `colab-runner-repro-p2` (`L4`, `NF4 4-bit`, `0.340 CU`): audited `12/12` repository slices with AST public-signature
    and sibling-test context; `0` false positives survived sandboxed verification.
  - `interlock-repro-p2` (`A100` fallback `bf16`, `1.236 CU`): audited `12/12` slices; `2` candidate failures survived
    on-VM screening -> `0/2` confirmed as true bugs on local human/orchestrator inspection, and **`0` hallucinated APIs**
    across all generated repro tests (validating AST signature injection and harness-exception auto-discard in
    `colab-runner/examples/repo_repro_audit/`).
- **Pilot Lane 2 — `Harrow Gate` 3-Family `ai-playtest` (`0.638 CU` total).**
  - Attempt 1 (`0.110 CU`) surfaced a missing `zstd` utility during VM setup and exited cleanly under `colab-runner`'s
    baseline setup gate rather than burning a full window; fixed immediately in setup.
  - Attempt 2 (`L4`, `0.528 CU`) ran three distinct open-weight model families (`gemma3:12b`, `mistral-nemo:12b`,
    `qwen3:14b`) through `75` total turns across `10` rooms of `Harrow Gate` (`mcp-arcade-cabinets` `feat/harrow-gate`)
    with `0%` parser unknown responses and verified `{"cal":1}` stderr truth logs.
- **Measured Colab Ultimate multi-pool horizontal ceilings (`colab_runner/cards.py`, dated `2026-11-26`).**
  - Colab containers are isolated behind Google's proxy with no cross-VM NVLink/RDMA interconnect (no multi-node
    tensor-parallel training across `L4`s). Instead, horizontal sharding works across independent per-accelerator pools
    up to **`20` concurrent account sessions**:
    - `3 × A100 40 GB` (`standard`), `3 × A100 80 GB` (`high-mem`), `3 × L4` (`standard`, `24 GiB`), `3 × T4` (`16 GiB`),
      `3 × G4` (`96 GiB`, frequently `503`), `1 × TPU V6E1` (`31.25 GiB HBM`), `1 × TPU V5E1` (`16 GiB HBM`), and
      `5 × CPU` (`high-mem`).
  - `colab-runner` `queue run` (`examples/multi_pool_queue.toml`) adds pre-open `min_balance` checks, per-card capacity
    backoff, `--resume`, and opt-in `comparative = false` fallback routing while refusing fallback on `comparative = true`
    studies so paired benchmark arms never mix hardware silently.

## Studio relevance

`act`: directly governs the studio's active multi-pool Colab campaign (`sdlab` `wave-2026-11-26` Part C completion across
`A100` + `L4` scoring, rolling into the `merchant-league` `v0.5.0` multi-model Evaluation Mode matrix) and keeps `G4`
stockouts from stalling throughput.

## Claims

- [verified] [c-c24abddb] The `2026-12-01` Colab studio pilots consumed `2.214 CU` total stable-rate booked (`0.340 u` `colab-runner`
  `L4 NF4` `12/12` slices / `0` FPs; `1.236 u` `interlock` `A100 bf16` `12/12` slices / `0` hallucinated APIs; `0.110 u`
  `zstd` setup catch + `0.528 u` `L4` `Harrow Gate` 3-family `ai-playtest` across `75` turns / `10` rooms / `0%` parser
  unknown). (via: studio `BOARD.md`, `units-ledger.md`, and `colab-runner` `c5b77b6`, 2026-12-01)
- [verified] [c-c346a7c2] On the studio's Colab Ultimate account, `colab_runner/cards.py` enforces a `20`-session global ceiling with
  independent per-pool ceilings (`3` each for `A100` `standard`, `A100_80GB` `high-mem`, `G4`, `L4`, and `T4`; `1` each
  for `V5E1` and `V6E1`; `5` for `CPU`), enabling horizontal multi-pool sharding when `G4` hits `503`. (via:
  `mcp-tool-shop-org/colab-runner` `c5b77b6` `colab_runner/cards.py:3-160` and `colab_runner/queue.py`, 2026-12-03)

## Sources

- [rig] https://github.com/mcp-tool-shop-org/colab-runner — `colab-runner` `c5b77b6` (`colab_runner/cards.py`, `colab_runner/queue.py`, `examples/multi_pool_queue.toml`, `examples/repo_repro_audit/`, 2026-12-03).
- [rig] https://github.com/mcp-tool-shop-org/mcp-arcade-cabinets/tree/feat/harrow-gate — `Harrow Gate` calibration cabinet tested by the 3-family `ai-playtest` pilot (2026-12-01).
- [rig] https://github.com/mcp-tool-shop-org/interlock — target repository for the `interlock-repro-p2` `A100 bf16` `14B + AST` pilot (2026-12-01).
