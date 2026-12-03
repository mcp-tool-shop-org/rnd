---
title: "What 2.214 Colab compute units bought us — and how horizontal multi-pool sharding works"
description: "Live pilot results for 14B + AST bug-repro auditing and 3-family Harrow Gate playtesting, plus measured Colab Ultimate per-pool concurrency ceilings."
date: 2026-12-03
status: measured
shelf: not yet (feeds active multi-pool Colab campaign)
---

## The question

Seeds 68 and 69 argued that small `L4` (`~2 CU/h`) windows and host-CPU parallelism should beat waiting on scarce `G4` cards for studio verification work. When we run real `colab-runner` pilots on our own repositories — and when `G4` returns `503` — what do cheap `L4`/`A100` windows actually produce per compute unit, and how far can we fan out smaller GPUs and TPUs in parallel?

## What we found

- **Two paid Colab studio pilots spent `2.214 CU` total (`2026-12-01`) with zero hallucinated APIs:**
  - **Lane 1 (`v2` `14B + AST` Repro-Audit — `1.576 CU`):**
    - `colab-runner-repro-p2` (`L4 NF4 4-bit`, `0.340 CU`): `12/12` slices audited, **`0` false positives** survived on-VM sandbox verification.
    - `interlock-repro-p2` (`A100` fallback `bf16`, `1.236 CU`): `12/12` slices audited, `2` candidates survived on-VM checks -> `0/2` confirmed as true bugs on local inspection, and **`0` hallucinated APIs** across all generated tests thanks to AST public-signature + sibling-test injection.
  - **Lane 2 (`Harrow Gate` 3-Family `ai-playtest` — `0.638 CU`):**
    - Attempt 1 (`0.110 CU`) caught a missing `zstd` utility immediately in `colab-runner`'s baseline setup gate and exited cleanly.
    - Attempt 2 (`L4`, `0.528 CU`) ran `gemma3:12b`, `mistral-nemo:12b`, and `qwen3:14b` across `75` turns and `10` rooms of `Harrow Gate` (`mcp-arcade-cabinets` `feat/harrow-gate`) with **`0%` parser unknown** responses and verified `{"cal":1}` stderr truth logs.
- **Clustering smaller GPUs/TPUs on Colab means horizontal multi-pool sharding, not cross-VM NCCL:**
  - Colab containers have no cross-VM NVLink/RDMA interconnect. Instead, our Ultimate plan enforces **independent per-pool ceilings** up to **`20` concurrent sessions** (`colab_runner/cards.py`): `3 × A100 40 GB`, `3 × A100 80 GB`, `3 × L4`, `3 × T4`, `3 × G4`, `1 × V6E1`, `1 × V5E1`, and `5 × CPU`.
  - Fanning disjoint render shards, eval seeds, and model families across `A100` + `L4` + `V6E1` via `colab-runner queue run` eliminates `G4` `503` stalls while preserving strict card homogeneity (`comparative = true`) inside paired experiments.

## Caveats

- **Small pilot sample size (`2` repos, `1` calibration game):** `0` false positives on `colab-runner` and `0/2` true bugs on `interlock` confirm low noise, not high bug-recall across arbitrary codebases.
- **TPU `V6E1`/`V5E1` live CU/h rates and host vCPU shapes still await a live probe** (queued after the active Part C + `merchant-league` `v0.5.0` eval campaign).

## Receipts

`mcp-tool-shop-org/rnd`:
- `entries/2026/2026-11-29-useful-background-work-for-cloud-tpus-and-gpus-seeds-68-and-69.md`
- `entries/2026/2026-12-03-colab-studio-pilots-and-multi-pool-sharding.md`

`mcp-tool-shop-org/colab-runner`:
- `c5b77b6` (`colab_runner/cards.py`, `colab_runner/queue.py`, `examples/multi_pool_queue.toml`, `examples/repo_repro_audit/`).
