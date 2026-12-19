---
id: 2026-12-19-wave26-cellar-glass-studio-master-and-50pr-milestone
title: "Original Song #2 ('Last Call on Cellar Glass') RTX 5090 Jazz-Blues Studio Master, Mid-Phrase <SP> Swoosh Gate (PAT-042), L1 Velvet-Noise Club IR (PAT-043) & 50-PR Autonomous Milestone (Vocology Wave 26)"
date: 2026-12-19
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, jazz-blues, scat, breath-swoosh, velvet-noise, convolution-reverb, dogfood-vocals, vocal-critic, pat-035, pat-036, pat-038, pat-040, pat-042, pat-043]
---

## Summary

Following Director `PASS` approval (`crit_e45aad1bd119`) on the `$0` Salamander Concert Grand + 4-to-the-bar Walking Upright Bass guide preview of **Original Song #2 (*"Last Call on Cellar Glass"*, `G Minor Swung Jazz-Blues`, `90 BPM`, `4/4`, `1.67x` triplet swing, `F3-F4` `MIDI 53-65`, `154.33 s`)**, **Vocology Wave 26** completed three sequential `dogfood-lab/dogfood-vocals` engineering PRs (`#54` `3a21870`, `#55` `059c7b4`, and **Milestone PR `#56` `4e3265a` — Gemini Agent's 50th consecutive first-shot zero-fix PR**, `204` pytest, `16/16` Node CLI), rendered all 16 phrases on the RTX 5090 using `SirWillPerkins` (`CC BY 3.0`) sustained-only jazz-crooner tiers (`2.03%` mean WER, `14/16` phrases at `0.0%` WER, `5.6c` mean cadence hold MAE), and closed two blind Google AI Studio (`Gemini 4 Carbon`) producer/vocology loops (`PAT-014`), establishing **`PAT-042` (Mid-Phrase `<SP>` Catch-Breath Synthetic Swoosh Gate)** and **`PAT-043` (L1-Calibrated Short-Decay Velvet-Noise Club IR vs L2 Plate Boom)**.

### Key Empirical Findings

1. **Rest-Preserving Pitch Calibration (`PR #55` `evaluate_phrase_pitch_with_rests`) & Milestone PR `#56` (`204` Pytest):**
   - In swung jazz-blues and scat phrases containing intentional mid-phrase `<SP>` (`pitch == 0`) Charleston catch-breath pauses (`PAT-039` / `PAT-041`), stripping `<SP>` items before phrase F0 calibration shifted post-pause expected note windows early by `0.33-0.83 s`, inflating `v1_p4` MAE to `75.1c`. Advancing the evaluation clock across `<SP>` durations without scoring unvoiced rest frames (`evaluate_phrase_pitch_with_rests`, `dogfood-vocals#55` `059c7b4`) immediately restored true note alignment (`v1_p4` cadence hold `6.2c`; song-wide mean cadence hold MAE `5.6c`).
   - `dogfood-vocals#54` (`3a21870`) wired `breath_swoosh` (`PAT-035`) and `scat_groove` (`PAT-038`) directly into `StudioVocalScorecard`, while Milestone `dogfood-vocals#56` (`4e3265a`, 50th consecutive first-shot PR) shipped lazy-NumPy `apply_jazz_tail_falloff` (`PAT-040`) and `apply_wooden_chamber_deglare` (`PAT-036`).

2. **`PAT-042` — Mid-Phrase `<SP>` Catch-Breath Synthetic Swoosh Gate & `C1`-Continuous Scat Envelopes:**
   - Although `PAT-035` (`audit_synthetic_breath_swooshes`) verified `0/15` inter-phrase gaps (`-55.99 dBFS`), our first blind `Gemini 4 Carbon` audit (`1xeZrebZLR4jRQYk0YAztybLCwphreodE`, `crit_4ee778db1564`) pinpointed faint synthetic breath intakes at **`0:34`, `1:06`, `1:39`, and `2:10`** — spaced by `32.0 s` (`12` bars at `90 BPM`), corresponding to internal `<SP>` catch-breath rests inside `v1_p4`, `v2_p4`, `v3_p4`, and `v4_p4` (`-19.7..-25.9 dB` unvoiced HF energy).
   - Scanning intra-phrase FCPE-unvoiced runs (`f0 == 0`) lasting `>= 110 ms` between the first and last voiced frames and applying a raised-cosine `-32 dB` floor strictly over `[u0 + 45 ms, u1 - 55 ms]` de-swooshed **35 mid-phrase `<SP>` catch-breath intervals** (`-120.0 dBFS` inter-phrase gap floor) while preserving every consonant closure and onset. Our second blind `Gemini 4 Carbon` audit (`1En-CZXsY0BD_QzmfCK6OKS10AoCkNFlk`, `crit_0e9531771d04`) confirmed **zero breath swooshes** across the entire `154.33 s` master and smooth terminal vibrato decay (`Timbre & Emotion` `5.5 -> 6.0/10`), while catching a single `1:17` boundary click caused by a scat pocket multiplier ending at `0.36` instead of `1.0` (`u = 1.0` before `"shoo-dah"`). Enforcing `C1`-continuous `sin^2` bell boundaries (`g(0) = g(1) = 1.0`) eliminated all 3 scat-bridge `lpc_click` events (`75.349 s`, `76.433 s`, `86.016 s` -> `0`).

3. **`PAT-043` — L1-Calibrated Short-Decay Velvet-Noise Club IR, Upper-Mid Belt De-Glare & Low-End Trio Separation:**
   - Combining `apply_wooden_chamber_deglare` (`chamber_mix=0.0`, `max_deglare_atten=0.42`) with a dynamic `2.35-4.35 kHz` upper-mid belt clamp (`62nd` percentile threshold) shifted `audit_cry_warmth` from `BALANCED` (`-18.53 dB` glare ratio) to **`WARM_SOB` (`-23.09 dB` glare ratio, `-4.56 dB` glare reduction; `+22.40 dB` low-to-high tilt)**.
   - Normalizing a dense stochastic Velvet-Noise impulse response by L2 norm (`sqrt(sum(h^2)) = 1.0` in v1.1) inflated steady-state reverb tail energy by `~10-12x` compared to sparse early reflections, producing an unwanted wide plate tail on the vocal (`Mix & Room` `4.0/10` in `crit_0e9531771d04`). Re-normalizing the stereo `0.56 s` brick-and-wood club IR by **L1 absolute sum** (`0.5 * (sum(|h_L|) + sum(|h_R|)) = 1.0`), routing higher piano room send (`0.32`) than vocal (`0.18`) and upright bass (`0.12`), and separating humanized woody upright bass (`-20%` L, `+/-8 ms` drift, `+3.8 dB @ 860 Hz` & `+2.6 dB @ 1480 Hz` fingerboard pluck) from `155 Hz` high-passed / `205 Hz` (`-5.0 dB`) carved Salamander Grand (`+22%` R, `+19 ms` layback) locked v1.2 cleanly at **`+4.33 dB` (`PAT-030 PASS`)** (Front-Row alt `+5.54 dB` `PASS`).

## Key points

- **Gate Mid-Phrase `<SP>` Catch-Breaths in Addition to Inter-Phrase Gaps (`PAT-042`):** Inter-phrase gap zeroing (`PAT-035`) must be paired with intra-phrase `>= 110 ms` FCPE-unvoiced `<SP>` cosine ducking (`-32 dB`, keeping `45 ms`/`55 ms` consonant margins), and all per-syllable dynamic articulation multipliers must satisfy `g(0) = g(1) = 1.0` (`C1`-continuous) to prevent boundary clicks.
- **Normalize Dense Velvet-Noise Convolution Room IRs by L1 Sum (`PAT-043`):** Always normalize stochastic Velvet-Noise room IRs by L1 sum (`sum(|h|) = 1`), keep jazz-club RT60 tight (`0.50-0.60 s`, `155-3050 Hz`), send more dry piano (`0.32`) than vocal (`0.18`), and high-pass piano comping at `155 Hz` (`-5.0 dB @ 205 Hz`) opposite `-20%` L woody upright bass (`+3.8 dB @ 860 Hz`).

## Studio relevance

`act`: Apply `evaluate_phrase_pitch_with_rests`, `apply_jazz_tail_falloff`, `apply_wooden_chamber_deglare`, intra-phrase `>= 110 ms` `<SP>` breath-swoosh ducking (`PAT-042`), and L1-normalized shared-club trio staging (`PAT-043`) across all swung jazz-blues, scat, and acoustic duo/trio vocal productions in `dogfood-vocals`.

## Claims

- [verified] [c-w26e001] Merging `dogfood-lab/dogfood-vocals` PRs `#54` (`3a21870`), `#55` (`059c7b4`), and `#56` (`4e3265a`, `4/4` CI green, `204` pytest, `16/16` Node CLI, zero-NumPy CLI verified) completed **50 consecutive first-shot zero-fix Gemini Agent PRs**, shipping `StudioVocalScorecard` `breath_swoosh` + `scat_groove` integration, rest-preserving `evaluate_phrase_pitch_with_rests`, lazy-NumPy `apply_jazz_tail_falloff` (`PAT-040`), and `apply_wooden_chamber_deglare` (`PAT-036`). (via: `dogfood-vocals#54`, `dogfood-vocals#55`, and `dogfood-vocals#56`, 2026-12-19)
- [verified] [c-w26e002] Rendering Original Song #2 (*"Last Call on Cellar Glass"*, `16` phrases, `154.33 s`, `G Minor Swung Jazz-Blues`, `90 BPM`, `1.67x` swing, `SirWillPerkins` `CC BY 3.0`) achieved `2.03%` mean Whisper WER (`14/16` phrases at `0.0%` WER including verbatim swung scat `v3_p1` `"doo-dah, doo-bop, shoo-dah."`), `5.6c` mean cadence hold MAE, `PAT-035` `PASS` (`0/15` flagged gaps, `-120.0 dBFS` gap floor), `SWING_SCAT_GROOVE` (`1.000` staccato pocket ratio, `1.000` voiced pitch lock), `WARM_SOB` (`-23.09 dB` glare ratio vs `-18.53 dB` pre-polish), and `+4.33 dB` Primary / `+5.54 dB` Front-Row `PAT-030 PASS` vocal pockets (`crit_c0f9cc783421`). (via: `task-47102.log`, `orig02_v1_summary.json`, and `patterns.db`, 2026-12-19)
- [verified] [c-w26e003] Smoothly cosine-ducking `35` intra-phrase FCPE-unvoiced `<SP>` runs (`>= 110 ms`) by `-32 dB` (`PAT-042`) eliminated all 4 `32.0 s`-periodic synthetic breath intakes (`0:34, 1:06, 1:39, 2:10`) flagged blind in AI Studio session `1xeZrebZLR4jRQYk0YAztybLCwphreodE` (`crit_4ee778db1564`) as confirmed blind in follow-up session `1En-CZXsY0BD_QzmfCK6OKS10AoCkNFlk` (`crit_0e9531771d04`, `0` breath swooshes), while `C1`-continuous `sin^2` scat bell shaping eliminated all 3 scat-bridge `lpc_click` events (`75.349 s, 76.433 s, 86.016 s` -> `0`). (via: `task-47084.log`, `task-47102.log`, `crit_4ee778db1564`, and `crit_0e9531771d04`, 2026-12-19)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals/pull/56 — `dogfood-lab/dogfood-vocals` Milestone PR `#56` (`4e3265a`, 50th consecutive first-shot PR: `apply_jazz_tail_falloff`, `apply_wooden_chamber_deglare`, `204` pytest, `16/16` Node CLI).
- [primary] https://github.com/dogfood-lab/dogfood-vocals/pull/55 — `dogfood-lab/dogfood-vocals` PR `#55` (`059c7b4`: rest-preserving `evaluate_phrase_pitch_with_rests` for mid-phrase `<SP>` jazz/scat pocket rests).
- [primary] https://github.com/dogfood-lab/dogfood-vocals/pull/54 — `dogfood-lab/dogfood-vocals` PR `#54` (`3a21870`: `breath_swoosh` & `scat_groove` wired into `StudioVocalScorecard`).
- [primary] https://aistudio.google.com/prompts/1xeZrebZLR4jRQYk0YAztybLCwphreodE — Blind Google AI Studio (`Gemini 4 Carbon`) v1 Vocology & Producer Audit (`crit_4ee778db1564`, pinpointing `0:34, 1:06, 1:39, 2:10` mid-phrase `<SP>` breath swooshes).
- [primary] https://aistudio.google.com/prompts/1En-CZXsY0BD_QzmfCK6OKS10AoCkNFlk — Blind Google AI Studio (`Gemini 4 Carbon`) v1.1 Verification Audit (`crit_0e9531771d04`, confirming `0` remaining breath swooshes, smooth terminal vibrato decay, and identifying the `1:17` scat envelope step & L2 Velvet-Noise IR plate gain resolved in v1.2).
