---
id: 2026-11-29-troubleshooting-a-three-way-thinking-judge-seed-70-and-cal-for
title: Troubleshooting a three-way thinking judge: seed 70, CAL forensic readout, and two-stage readout
date: 2026-11-29
kind: finding
relevance: act
fields: [evaluation, judges, calibration]
tags: [qwen3-6, vllm, deep-research, calibration, reasoning-dataset-lab]
---

## Summary

Gemini Deep Research seed 70 (2026-11-29) diagnosed why `Qwen/Qwen3.6-35B-A3B` failed the preregistered three-way
`HOLD` gate (`198/264 = 75.00%` under `strict_both_orders`) in `reasoning-dataset-lab` even though pooled `AB+BA` raw
logprobs (`rule_b`) already scored `221/240` (`92.08%`) on valid `HOLD` pairs. A `$0` CPU-only `CAL` forensic readout
(`a0e1d49` / `8c00df74`, zero `HOLD` reads) tested every mechanism in seed 70 against the recorded `CAL` logs: it
**falsified** the hypothesis that `presence_penalty = 1.5` and `temperature = 1.0` flipped bare `A`/`B`/`C` tokens after
`</think>` (`0/1,088` sampled-vs-argmax flips), proved that `100%` of the `12.82%` seed noise and `14.8%` order flips
originate in `<think>` trajectory branching (heavily skewed to `at_most` polarity), and showed that 3-parameter
temperature+bias calibration (`bcts_3param`) reaches `95.33%` (`245/257`) out-of-fold `rule_b` accuracy on `CAL`.
Following the forensic diagnosis, `reasoning-dataset-lab` PR `#155` (`4c0f6d68`) shipped two-stage post-`</think>`
readout, `presence_penalty = 0.0`, shared `"Reply with the answer label alone."` system prompting, and `max_new_tokens = 1`
on `nothink-*` arms (`$0` CPU-verified; zero RunPod spend granted yet). See also
[[2026-11-26-when-should-a-model-reason-adaptive-reasoning-for-local-word]].

## Key points

- **Seed 70's post-`</think>` penalty-flip mechanism was falsified on `CAL` logs.**
  - Bare `A`/`B`/`C` letters appeared inside `<think>` in `576/576` (`100%`) of `QC` Seed 1 and Seed 2 `CAL` calls, yet
    `raw_verdict != argmax_verdict` happened `0/1,088` (`0.0%`) times because post-`</think>` logits are extremely sharp
    (median `logit_gap = 15.25`).
  - Between `QC` Seed 1 and Seed 2 (`515` shared valid pairs), `same_order_raw_verdict_disagreement` (`66/515 = 12.82%`)
    equalled `same_order_argmax_verdict_disagreement` (`66/515 = 12.82%`) with `0/515` argmax-agrees/raw-differs cases.
    Thus `100%` of valid seed noise and `14.8%` (`38/257`) valid order flips come from `<think>` reasoning-path
    branching rather than final-token sampling noise.
- **3-parameter `bcts_3param` calibration lifts `CAL` OOF `rule_b` to `95.33%`, but cannot fix `<think>` order flips.**
  - On 6-fold triad-grouped `CAL` cross-validation (`n = 257` valid pairs), `uncalibrated` `rule_b` scored `233/257`
    (`90.66%`, NLL `1.5156`, `cannot_tell` `65/84 = 77.38%`); 2-parameter `log_bias_2param` moved to `240/257`
    (`93.39%`, NLL `0.6521`) with unstable bias jumps (`-3.5` to `-11.2`) due to overconfident logits; 3-parameter
    `bcts_3param` (`T = 3.945, b = [0, -1.044, +1.017]`) stabilized across all folds (`T` in `[3.70, 4.16]`) and hit
    `245/257` (`95.33%`, NLL `0.3423`, `cannot_tell` `76/84 = 90.48%`, binary-collapsed `99.22%`).
  - Under `strict_both_orders` (`AB == BA`), `bcts_3param` stayed flat (`211/257 -> 211/257`) because valid order flips
    remain `38/257` (`14.8%`).
  - **Polarity asymmetry is the dominant remaining error axis:** on `CAL` `at_least` items (`144`), valid `rule_b`
    `cannot_tell` recall is `38/41` (`92.68%`), whereas on `at_most` items (`144`) it drops to `27/43` (`62.79%`, with
    `39.53%` valid `strict_both_orders` recall).
- **Formatting rejections (`5.56%` on `QC`) and `N0`'s `1.91M`-token prose waste were readout defects, now fixed in PR `#155`.**
  - On `CAL`, `32/32` invalid `QC` Seed 1 calls carried recoverable `top_20_logprobs` (`29` trailing explicit choice, `3`
    other, `0` length-stopped); lenient recovery lifted `QC` Seed 1 `rule_b` across all `288` items from `233/288`
    (`80.90%`) to `263/288` (`91.32%`).
  - `N0` (`nothink-greedy`) had been run with `max_new_tokens = 32,768` and no `"label alone"` system prompt (emitting
    `1,911,296` tokens across `11,789` GPU-s with `0/1,104` strict valid calls, while token-0 logprobs read English
    `"A..."` prose starts as `100%` `supported`); lenient text extraction recovered `188/288` (`65.28%`) strict accuracy.
  - `reasoning-dataset-lab` PR `#155` (`4c0f6d68`, merged 2026-11-29) implemented two-stage post-`</think>` readout:
    Stage 1 stops at tokenizer-resolved `</think>` (`248069`, `special = False` at HF commit `345d467b`) under
    `temperature = 0.6, presence_penalty = 0.0` (matching upstream Qwen3.6 Thinking Mode guidance); Stage 2 continues
    after the native `"\n\n"` delimiter (`chat_template.jinja` at `345d467b`) with greedy `max_tokens = 1, logprobs = 20`;
    all four arms now share `MuJudgeAdapter.SYSTEM_PROMPT`, and `nothink-*` arms cap at `max_new_tokens = 1`.
- **Licence error caught in seed 70.**
  - Seed 70 listed `MachinePulseAI/karpo-decision-31B` under `Apache-2.0`. Primary Hugging Face inspection showed its
    weights carry the **MachinePulse Community License** (Apache-2.0 applies to code only); it is excluded from
    permissive candidates unless audited.

## Studio relevance

`act`: the harness readout defect is now merged in `reasoning-dataset-lab#155` (`$0` CPU-verified). Any future live
RunPod `CAL` validation window remains held for an explicit cost-capped grant; if targeting `strict_both_orders >= 85%`
rather than calibrated `rule_b`, the next lever must address `at_most` `<think>` branching (dual-witness / interval
prompting or selective bilateral escalation), not post-`</think>` sampling tweaks.

## Claims

- [verified] [c-54a52d59] On the recorded `CAL` logs (`1,088` valid calls across `QC` Seed 1 and Seed 2), bare `A`/`B`/`C` appeared
  inside `<think>` in `576/576` calls per seed, yet `raw_verdict != argmax_verdict` occurred `0/1,088` times (median
  `logit_gap = 15.25`), and `same_order_raw_verdict_disagreement` equalled `same_order_argmax_verdict_disagreement` at
  `66/515` (`12.82%`). (via: `$0` Step 0 `CAL` forensic readout `READOUT-2026-11-29-d5c-qwen36-cal-forensic-step0.json`,
  sha256 `8c00df74`, commit `a0e1d49`, 2026-11-29)
- [verified] [c-d472208e] Out-of-fold 6-fold triad-grouped `bcts_3param` (`T = 3.945`, `b = [0, -1.044, +1.017]`) achieves `245/257`
  (`95.33%`, NLL `0.3423`) `rule_b` valid accuracy on `CAL` (`cannot_tell` `76/84 = 90.48%`), up from `233/257`
  (`90.66%`, NLL `1.5156`) uncalibrated, while `strict_both_orders` stays at `211/257`. (via: Step 0 `CAL` forensic
  readout `8c00df74`, 2026-11-29)
- [verified] [c-56fb16bf] On `CAL`, valid `rule_b` `cannot_tell` recall splits sharply by polarity: `38/41` (`92.68%`) on `at_least`
  items versus `27/43` (`62.79%`) on `at_most` items (`39.53%` valid `strict_both_orders` on `at_most`). (via: Step 0
  `CAL` forensic readout `8c00df74`, 2026-11-29)
- [verified] [c-a9a4775a] In `Qwen/Qwen3.6-35B-A3B` at Hugging Face commit `345d467b`, `</think>` is single token `248069` with
  `special = False`, and `chat_template.jinja` places `</think>\n\n` as the post-thinking boundary. (via: direct HF file
  inspection of `tokenizer_config.json` and `chat_template.jinja` during `reasoning-dataset-lab#155` review, 2026-11-29)
- [verified] [c-66d6a15d] `reasoning-dataset-lab` PR `#155` (merged `4c0f6d68`, 2026-11-29) implements two-stage post-`</think>`
  readout, `temperature = 0.6` / `presence_penalty = 0.0`, shared `MuJudgeAdapter.SYSTEM_PROMPT`, and
  `max_new_tokens = 1` on `nothink-*` arms, passing CI run `46273332473` across Python 3.12–3.14. (via: GitHub PR
  `#155` and CI run `46273332473`, 2026-11-29)
- [verified] [c-9a5d735a] `MachinePulseAI/karpo-decision-31B` weights are licensed under the MachinePulse Community License, not
  Apache-2.0 as seed 70 claimed. (via: primary Hugging Face model card check, 2026-11-29)
- [unverified] [c-63736977] Seed 70's reported JevBench two-stage accuracy jump (`81.4% -> 94.8%`) and `arXiv:2611.10319` body repair
  precision (`78%–98%`) were not checked in the full paper bodies.

## Sources

- [aggregator] https://gemini.google.com/ — Gemini Deep Research, seed 70 (`2026-11-29-70-troubleshooting-three-way-thinking-judge-REPORT.md`, 2026-11-29; harvest verified against local code and `CAL` logs).
- [rig] https://github.com/mcp-tool-shop-org/reasoning-dataset-lab/pull/155 — `reasoning-dataset-lab` PR `#155` (`4c0f6d68`, merged 2026-11-29) and Step 0 `CAL` forensic readout (`a0e1d49` / `8c00df74`).
- [primary] https://huggingface.co/Qwen/Qwen3.6-35B-A3B/tree/345d467b117d1fd5eda9b879a5988de9ae5f47a7 — `Qwen/Qwen3.6-35B-A3B` pinned `chat_template.jinja` and `tokenizer_config.json`.
- [primary] https://arxiv.org/abs/2610.02076 — Li & Wagle (2026), *LLM-as-Jev* (abstract verified; body figures unverified).
- [primary] https://arxiv.org/abs/2611.10319 — Canoğlu & Qara (2026), *Prove What You Can* (abstract verified; body figures unverified).
