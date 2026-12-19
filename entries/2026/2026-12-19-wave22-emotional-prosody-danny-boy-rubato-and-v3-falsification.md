---
id: 2026-12-19-wave22-emotional-prosody-danny-boy-rubato-and-v3-falsification
title: "Emotional Vocal Prosody, 5-Singer Danny Boy Elastic Rubato Study & Honest v3 Blind-Audit Falsification (Vocology Wave 22)"
date: 2026-12-19
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, sembridge, vocal-critic, pattern-db, dogfood-vocals, prosody, rubato, danny-boy, pat-026, pat-027, pat-028, pat-029, pat-030, pat-031, pat-032, pat-033, pat-034]
---

## Summary

Across **Vocology Wave 22** (`dogfood-lab/dogfood-vocals` PRs `#41`-`#47`, extending Gemini Agent's autonomous streak to **41 consecutive first-shot zero-fix PRs** on `b0a5a80`, `174` pytest, `14/14` Node CLI, `34` bundled patterns `PAT-001`-`PAT-034`, `50` live `patterns.db` entries: `26 PROVEN`, `5 FALSIFIED`, `19 CANDIDATE`, `14` critiques across `6` songs), we executed a 19-citation **Deep Research (Carbon) Vocology** study (`ho-20261219-69b191`), rendered and blindly audited **Original Song #1 (*"Porch Light Still On"*) v3**, turned an unfiltered **`3.8/10` Blind AI Studio falsification readout** into **five verified physical laws (`PAT-028` v2, `PAT-031`-`PAT-034`)**, and quantitatively validated human ballad timing across a **5-singer commercial-safe *Danny Boy* reference study** (`581` sung words).

### Key Empirical Findings

1. **Honest v3 Blind-Audit Falsification (`3.8/10`, `crit_5eecca812bfc`) Exposed 5 Exact Physical Root Causes:**
   - *Porch Light Still On* v3 (`G Major`, `D3-D4`, 20 phrases incl. 14-bar 4-Line Bridge, `167.92s`, `MixPQ 7.811`, `CE 7.439`, `18/20` phrases `0.0%` WER, `100.0/100` white-box expression, `9.0c` CadHold) dropped from v2's `5.8/10` to **`3.8/10` (`NOT A PASS`)** in fresh-session blind `Gemini 4 Carbon` review (`1ZpMHtuvmIAndNKuR8e6rFnIRlHsH_bOq`).
   - Cross-referencing every timestamp against `task-45944` render logs isolated **five concrete physical causes**:
     1. **Un-Normalized Multi-Tier RMS Cliff (`PAT-032`):** `Tier B/C` rendered at `-17.5..-19.4 dB`, whereas `Tier A` rendered at `-24.6..-26.1 dB`. Switching `Tier C -> Tier A` at `2:00` (`v3_p8`, `v4_p1`, `v4_p2`) without pre-contour per-phrase RMS leveling caused an unintended `-7` to `-11 dB` drop under dense piano, then surged `+7.2 dB` on `v4_p3` (`2:26-2:28`).
     2. **Fast-Patter Prompt Poisoning (`PAT-031`) + Downward Tessitura Formant Buzz:** Whisper word-timestamp auditing of `SirWillPerkins`'s CC BY 3.0 stem revealed `Tier A` (`10.14-16.48s`) contained `13` rapid jazz-patter words (`0.51 s/word`, `1.97 wps`, `13.86-16.48s` at `0.37 s/word`), poisoning vowel smoothness compared to his lush sustained slices (`21.04-28.10s` at `1.412 s/word` / `0.708 wps` and `28.74-34.74s` at `1.500 s/word` / `0.667 wps`). Furthermore, YIN pitch profiling showed his lush slices sit naturally at **`MIDI 56.2-65.5` (`median 60.9-62.9`)**, proving `G Major` (`D3-D4`, `MIDI 50-62`) dragged SemBridge 6-11 semitones below its natural prompt center — whereas **`Bb Major` (`F3-F4`, `MIDI 53-65`)** sits dead center.
     3. **Uniform Phrase-Start Lag != Human Rubato (`PAT-028` v2):** Shifting an entire phrase start by `+55 ms` kept every internal syllable 100% locked to a mechanical MIDI grid; real ballad phrasing requires **intra-phrase elastic syllable weighting** with `0.000 ms` chord barline drift.
     4. **Mechanical Every-2-Bar Piano Turnarounds & Inverted V4 Density (`PAT-033`, `PR #46`):** `accompaniment.py` stamped the same 3-note turnaround fill after every phrase (`0:10, 0:18, 0:32, 0:41, 0:48, 0:55, 1:12, 1:19, 1:26`), added lower-mid `add9` cluster rubs on `7th` chords (`1:47`, `2:28`), and kept V4 piano at `1.24x` climax density instead of a tender homecoming pullback.
     5. **Masked Breaths & Dry Room (`PAT-034`):** `-44 dBFS` breaths sat `-27 dB` below the `-16.8 dBFS` mix (completely inaudible), and `mix=0.16` hall reverb read dry.

2. **5-Singer Commercial-Safe *Danny Boy* Ballad Study (`crit_b3fa9f064f37`, 581 Sung Words):**
   - Analyzed 5 independent real human solo vocalists singing *Danny Boy* (*Londonderry Air*) — 4 pre-1923 **Public Domain** recordings (Ernestine Schumann-Heink 1917, Merle Alcock 1918, Emmet O'Toole 1921, Barbara Maurel 1922) plus 1 modern **CC BY-SA 3.0** solo (Tom Evans) — via `dogfood-vocals` contour profiling (`4` cross-version patterns imported into `patterns.db`) and CPU `faster-whisper` word-timestamp rubato analysis:
     - **Mean Word Duration (`PAT-031` validation):** 5-singer median **`1.003 s`** (range `0.776-1.223 s`, **5/5 >= `0.75 s`**) and **`0.788 wps`** (range `0.616-1.088 wps`, **5/5 <= `1.35 wps`**).
     - **Content / Function Word Elastic Ratio (`PAT-028` validation):** 5-singer median **`1.344x`** (range `1.108-1.596x`), matching `apply_intra_phrase_elastic_rubato(anchor_stretch=1.18, function_compress=0.86)` (`1.372x`) within `2%`.
     - **Cadence Deceleration, Peak Stretch & Breath Pockets:** 5-singer medians: phrase-final deceleration **`2.041x`**, interior focal word stretch **`2.128x`**, natural inter-phrase breath gap **`1.00 s`**, macro dynamic swell **`10.12 dB`**, and straight tender ending taper (`0.0c` V4 vibrato).

3. **Closed-Loop Acoustic Auditors & Zero-Drift Ballad Engineering (`PRs #41-#47`):**
   - Shipped `classify_vocal_break_event` (`PAT-026`, `PR #42`), `audit_cry_warmth` (`PAT-027`, `PR #43`, upgraded to frame-wise YIN + F1-crossing warmth guard in `PR #44`, fixing false `PRESSED_STRAIN` on multi-note `SirWillPerkins` Tier B to `WARM_SOB` and Tier C to `BALANCED`), `audit_mix_vocal_pocket` (`PAT-030`, `PR #43`, proving v2 dry `TOO_HOT_MASKING +13.1 dB` vs v3 post-gain `PASS +4.89 dB`), `vocal-critic cry-scan` & `pocket-scan` CLIs (`PR #44`), `StudioVocalScorecard` `--backing` integration (`PR #45`), `PAT-033` sparse non-repetitive ballad piano + `arrangement_arc="homecoming_ballad"` (`PR #46`, `30c0cf0`, cutting v4 piano notes `684 -> 569` with `0/569` piano and `0/134` bass off-key), and `apply_intra_phrase_elastic_rubato` + `audit_prompt_tier_sustained` + `PAT-031`-`PAT-034` (`PR #47`, `b0a5a80`).

## Key points

- **Never Trust High White-Box Expression Scores Without Blind Ear Verification:** v3 hit `100.0/100` white-box expression (`8.36 dB` dynamic range) partially *because* an unintended `-7 dB` prompt-tier RMS cliff inflated the stanza range while burying V4 vocals in the mix (`3.8/10` blind ear audit). Always pair white-box metrics with pre-contour RMS leveling (`PAT-032`) and fresh blind listening.
- **Sustained-Only Multi-Tier Prompts & Zero-Transposition Key Alignment (`PAT-031`):** Gate every reference vocal slice through `audit_prompt_tier_sustained` (`mean_word_dur >= 0.75 s`, `<= 1.35 wps`) and match the song key to the prompt's empirical YIN MIDI distribution (`Bb Major` `F3-F4` for `SirWillPerkins`'s `MIDI 56-65` core).
- **Elastic Syllable Rubato + Sparse Homecoming Accompaniment (`PAT-028` v2, `PAT-033`):** Replace constant phrase-start shifts with zero-drift intra-phrase syllable elasticity (`~1.35x` content-to-function ratio from 5 real human singers) and reserve piano answer fills strictly for stanza boundaries with an intimate V4 homecoming pullback.

## Studio relevance

`act`: Compile all original acoustic ballads using `apply_intra_phrase_elastic_rubato` (`PR #47`, `1.18 / 0.86`, `0.000 ms` drift), `arrangement_arc="homecoming_ballad"` (`PR #46`), `audit_prompt_tier_sustained` (`PAT-031` `>= 0.75 s/word`), pre-contour per-phrase RMS leveling (`PAT-032`), audible `-34 dBFS` warm Law XI breaths + `0.25` shared studio chamber (`PAT-034`), and verify mixes with `vocal-critic scorecard --backing` (`PR #45`). *Porch Light Still On* v4 `$0` guide preview (`Bb Major`, `100.0/100` preflight, `0/569` piano & `0/134` bass off-key) is staged for Director audition ahead of RTX 5090 rendering.

## Claims

- [verified] [c-w22e001] Across 5 independent commercial-safe real human solo recordings of *Danny Boy* (1917 Schumann-Heink, 1918 Merle Alcock, 1921 Emmet O'Toole, 1922 Barbara Maurel [Public Domain], Tom Evans [CC BY-SA 3.0]; `581` sung words measured via CPU `faster-whisper` and `dogfood-vocals` contour profiling), 5/5 singers exceeded `0.75 s` mean word duration (median `1.003 s`, range `0.776-1.223 s`) and stayed below `1.35 wps` (median `0.788 wps`, range `0.616-1.088 wps`), with median content-to-function syllable duration ratio `1.344x`, phrase-final deceleration `2.041x`, interior focal stretch `2.128x`, breath gap `1.00 s`, and macro swell `10.12 dB`. (via: `run_danny_boy_ballad_study.py` and `danny_boy_rubato_study.json`, `crit_b3fa9f064f37`, 2026-12-19)
- [verified] [c-w22e002] Blind `Gemini 4 Carbon` audit of *Porch Light Still On* v3 (`3.8/10`, `crit_5eecca812bfc`, `1ZpMHtuvmIAndNKuR8e6rFnIRlHsH_bOq`) falsified three v3 choices against render logs: (a) switching un-leveled `Tier C` (`-17.5..-19.4 dB`) to `Tier A` (`-24.6..-26.1 dB`) buried `v3_p8` (`2:00-2:04`) and `v4_p1` (`2:13-2:16`) then surged `+7.2 dB` at `2:26-2:28`; (b) `Tier A` (`10.14-16.48s`) was fast jazz patter (`13` words/`6.61 s`, `0.51 s/word`, `1.97 wps` -> `PAT-031 FAIL`) vs lush `Tier B`/`C` (`1.41-1.50 s/word`, `0.67-0.71 wps` -> `PASS`), and `G Major` (`MIDI 50-62`) sat 6-11 semitones below `SirWillPerkins`'s recorded `MIDI 56.2-65.5` core; (c) uniform `+55 ms` phrase shifts left intra-phrase syllables quantized while `accompaniment.py` stamped identical 2-bar fills. (via: AI Studio `1ZpMHtuvmIAndNKuR8e6rFnIRlHsH_bOq`, `task-45944.log`, and YIN/Whisper prompt audit, 2026-12-19)
- [verified] [c-w22e003] Shipping `dogfood-lab/dogfood-vocals` PRs `#41`-`#47` (`b0a5a80`, `174` pytest, `14/14` Node CLI, zero-NumPy `patterns` CLI intact, 41 consecutive first-shot Gemini Agent PRs) delivered `classify_vocal_break_event`, frame-wise `audit_cry_warmth` + `cry-scan`, `audit_mix_vocal_pocket` + `pocket-scan`, `scorecard --backing`, `PAT-033` `arrangement_arc="homecoming_ballad"` sparse piano, `apply_intra_phrase_elastic_rubato` (`0.000 ms` drift), `audit_prompt_tier_sustained`, and `PAT-026`-`PAT-034`, producing a `100.0/100` preflight `$0` v4 guide preview (`Bb Major`, `0/569` piano & `0/134` bass off-key, `3/3` `PAT-031 PASS`). (via: `dogfood-vocals` PRs `#41`-`#47` and `build_original_01_porch_light_v4.py`, 2026-12-19)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals — `dogfood-lab/dogfood-vocals` (`MIT`, PRs `#41`-`#47`, `b0a5a80`: `PAT-026`-`PAT-034`, `cry-scan`, `pocket-scan`, `scorecard --backing`, `homecoming_ballad`, `apply_intra_phrase_elastic_rubato`, `audit_prompt_tier_sustained`, `174` pytest, `14/14` Node CLI).
- [primary] https://aistudio.google.com/prompts/1ZpMHtuvmIAndNKuR8e6rFnIRlHsH_bOq — Fresh-session blind Google AI Studio (`Gemini 4 Carbon`) ear audit of *Porch Light Still On* v3 (`3.8/10`, `NOT A PASS`, `2026-12-19`).
- [primary] https://commons.wikimedia.org/wiki/File:Schumann-Heink_-_Danny_Boy_(Londonderry_air)_(1917).ogg — Ernestine Schumann-Heink (1917, Public Domain) solo vocal reference for 5-singer *Danny Boy* rubato study.
- [primary] https://commons.wikimedia.org/wiki/File:Danny_Boy_-_Tom_Evans.ogg — Tom Evans (CC BY-SA 3.0) modern solo vocal reference for 5-singer *Danny Boy* rubato study.
- [primary] https://archive.org/details/edison-82559_01_6475 — Merle Alcock (1918, Public Domain) solo vocal reference for 5-singer *Danny Boy* rubato study.
- [primary] https://archive.org/details/78_danny-boy_emmet-otoole-fe-weatherly_gbia0093853a — Emmet O'Toole (1921, Public Domain) solo vocal reference for 5-singer *Danny Boy* rubato study.
- [primary] https://archive.org/details/loc-jukebox-667877-danny-boy — Barbara Maurel (1922, Public Domain) solo vocal reference for 5-singer *Danny Boy* rubato study.
