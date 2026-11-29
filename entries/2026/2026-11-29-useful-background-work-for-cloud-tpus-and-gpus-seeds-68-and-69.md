---
id: 2026-11-29-useful-background-work-for-cloud-tpus-and-gpus-seeds-68-and-69
title: Useful background work for cloud TPUs and GPUs (seeds 68 and 69)
date: 2026-11-29
kind: finding
relevance: act
fields: [gpu-computing, compute, evaluation]
tags: [colab, tpu, gpu, deep-research, background-work]
---

## Summary

Two Gemini Deep Research runs (seeds 68 and 69, 2026-11-27) audited what background work makes good use of spare cloud
TPU and GPU compute units without porting our PyTorch/CUDA stack blindly. The two reports converge on one structural
lesson: our highest-value background workloads are bottlenecked on host CPUs and deterministic verification, not raw
accelerator FLOPS. For TPUs, porting Qwen training or image LoRA is premature (`TorchTPU 0.2.0` and single-chip DiT
LoRA recipes remain immature), so the only near-term TPU experiment worth probing is using a TPU VM's large host CPU
pool (`44 vCPU / 176 GB`) for parallel solver verification. For GPUs, the L4 (`12 vCPU / 52 GiB`) beats T4 as the
default background workhorse for item-bank hardening and IRT audits, while G4 is an FP64 cost trap compared with A100,
and silent GPU data corruption plus runner cost-accounting gaps require explicit guardrails before unattended month-end
runs.

## Key points

- **Cloud TPUs (seed 68): host CPU first, no JAX/LoRA port yet.**
  - The strongest TPU angle is the host VM (`44 vCPU / 176 GB` on GCP v6e-1; assumed identical on Colab), not the MXU,
    because CPU-bound solver verification dominates our dataset generation loop.
  - Our stack is Qwen on Hugging Face / PyTorch / CUDA; TPU-native paths (JAX/Tunix, vLLM-JAX, TorchTPU `0.2.0`) carry
    rough edges (cold XLA compiles, vLLM-TorchTPU CI limited to `v7x`, single-chip DiT LoRA immature, and JAX
    out-of-bounds indexing silently clamping rather than raising `IndexError`).
  - Keep float64 math, exact proofs, and image LoRAs off TPUs. Probe a single ~20-minute `v5e-1` host-CPU solver farm
    run (`1x` vs `20x` workers, ~1–5 CU) and drop TPUs if items/min per CU does not decisively beat GPU hosts.
- **Cloud GPUs (seed 69): card fit, TF32 reproducibility, and silent data corruption.**
  - **Card selection:** L4 (`12 vCPU / 52 GiB`, ~1.5–2 CU/h) beats T4 (`2 vCPU / 12 GiB`) as the default background
    card; G4 (~8.7–10 CU/h, `1:64` FP64) is a cost trap for FP64 compared with A100-40 (`1:2` FP64, ~5.3–5.4 CU/h),
    winning mainly on RT cores / Blender OptiX and host vCPU count.
  - **Reproducibility & silent corruption:** TF32 defaults on for L4/A100/G4 but not T4, causing cross-card drift unless
    explicitly pinned alongside counter-based PRNGs keyed by item id. Tung et al. (`arXiv:2605.04213`) report that
    `98.99%` of GPU silent data corruptions manifest as valid-looking numbers rather than `NaN`, reinforcing CPU witness
    verification of generated answer keys.
  - **Highest-value GPU jobs:** (1) L4 item-bank hardening + 2PL IRT audit (resample 50–100 parameterizations per
    template with NoOp distractors, verify uniqueness on L4's 12 vCPUs, score small open models via vLLM, flag
    near-zero/negative discrimination items for key/extractor bugs); (2) cross-architecture answer-key audit (re-check
    1–2% of keys across cards with TF32 off); (3) evaluation deduplication/decontamination.
- **Runner guardrails flagged before unattended runs.**
  - Both reports warn that idle Colab VMs burn `100%` of their CU/h rate and that `0 CU` reverts sessions to free-tier
    rules; our `colab-runner` stop policy currently stops on cap, wall, or dead job (three stop reasons) without a CU
    balance floor or boot-time amortization in cost estimates. Any balance floor or unassign wrapper belongs strictly at
    launch/exit boundaries without adding mid-run kill paths.

## Studio relevance

`act`: before any unattended month-end compute spend, verify our plan's exact rollover terms and Colab CU rates directly
via `colab usage`. The two cheapest concrete probes are a bounded L4 item-bank hardening + IRT pilot (`<= 5 CU`) and a
1–5 CU `v5e-1` host-CPU solver-farm comparison; defer JAX/Tunix GRPO, evolutionary generator search, and TPU LoRAs.

## Claims

- [verified] [c-512a6001] `colab-runner` enforces a three-stop-reason policy (cost cap, wall clock, dead job) for running paid Colab
  windows, with rate guards at launch time only. (via: studio `colab-runner` policy and `reasoning-dataset-lab` PR `#153`, read 2026-11-29)
- [unverified] [c-63ebc65e] Colab TPU burn rates are approximately 3.71–4.08 CU/h for `v6e-1` and 2.90–3.14 CU/h for `v5e-1`, and GPU
  rates rose in late October 2026 to roughly 1.5–2 CU/h (L4), 5.3–5.4 CU/h (A100-40), 6.8–8.9 CU/h (A100-80), and
  8.7–10.05 CU/h (G4). (community-measured estimates in seeds 68–69; confirm with `colab usage` before capping)
- [unverified] [c-0497fac0] Colab's `v6e-1` runtime exposes the same 44 vCPU / 176 GB host VM shape as GCP Cloud TPU v6e-1.
- [unverified] [c-73ab8374] Tung et al. (`arXiv:2605.04213`) found 98.99% of GPU silent data corruptions produce valid-looking
  floating-point outputs rather than `NaN`. (cited in seed 69; paper body not read directly here)
- [unverified] [c-5eab1ec4] Google AI Ultra includes 2,000 CU/month with 90-day rollover, and hitting 0 CU reverts a running Colab
  session to free-tier rules requiring a ~75 CU coordinator floor. (secondary blog/FAQ citations in seeds 68–69; verify
  against our account plan and live Colab FAQ)
- [unverified] [c-396760b0] TorchTPU `0.2.0` passes 96.5% of runnable Hugging Face tests while vLLM-TorchTPU CI covers only `v7x`.
- [unverified] [c-3464862c] The studio qualifies for free multi-chip TPU Research Cloud (TRC) quota. (flagged as report inference in
  seed 68)

## Sources

- [aggregator] https://gemini.google.com/ — Gemini Deep Research, seed 68 (`2026-11-27-68-useful-background-work-for-cloud-tpus-REPORT.md`, 2026-11-27; harvest read against studio stack).
- [aggregator] https://gemini.google.com/ — Gemini Deep Research, seed 69 (`2026-11-27-69-useful-background-work-for-cloud-gpus-REPORT.md`, 2026-11-27; harvest read against studio stack).
- [primary] https://cloud.google.com/tpu/docs/v6e — Google Cloud TPU v6e architecture and host specifications.
- [primary] https://arxiv.org/abs/2605.04213 — Tung et al. (2026), GPU silent data corruption study cited in seed 69.
- [primary] https://arxiv.org/abs/2410.05229 — Mirzadeh et al. (2024), *GSM-Symbolic* parametric template robustness basis cited in seed 69.
