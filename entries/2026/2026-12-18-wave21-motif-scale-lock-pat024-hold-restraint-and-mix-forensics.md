---
id: 2026-12-18-wave21-motif-scale-lock-pat024-hold-restraint-and-mix-forensics
title: "Motif Diatonic Scale-Lock, PAT-024 Cadence Hold Restraint, Guide <SP> Rest Forensics & Vocal-to-Bass Mix Staging (Vocology Wave 21)"
date: 2026-12-18
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, sembridge, vocal-critic, pattern-db, motif-theory, dogfood-vocals, accompaniment, mixing, prosody, pat-024, pat-025]
---

## Summary

Across **Vocology Wave 21** (`dogfood-lab/dogfood-vocals` PRs `#34`-`#40`, completing **35 consecutive first-shot zero-fix Gemini Agent PRs** on `c51797a`, `155` pytest, `13/13` Node CLI, `37` patterns in live `patterns.db`: `20 PROVEN`, `5 FALSIFIED`, `12 CANDIDATE`), we rendered and blind-audited **Original Song #1 (*"Porch Light Still On"*) v1 and v2**, uncovering four critical accompaniment, diction, pacing, and mix-staging laws — and setting up our Wave 22 emotional vocal prosody breakthrough.

### Key Empirical Findings

1. **`PAT-024` Cadence Hold Restraint & A-A-A-Bridge-A Pacing (`PR #36`, `PR #38`):**
   - Original Song #1 v1 (`A Major`, `3/4`, `76 BPM`, `163.18s`) earned our highest studio blind AI Studio score (`6.4/10`, `crit_b5f1d5a069d0`, zero sour notes, clean tonic fade), while Director ear audit (`crit_e7f1772f4b78`) pinpointed over-held line endings (`3.0-4.5` beats on every phrase: *"road"*, *"drawn"*, *"door"*, *"on"*), noting that sustained holds hit far harder when reserved exclusively for climaxes and the final Amen.
   - Codifying **`PAT-024`** (`OVERHELD_ROUTINE_ENDING` for `>= 2` non-cadence endings `> 2.25` beats; `EXCESSIVE_ALL_LINE_HOLDS` when `>= 75%` of phrases end `>= 2.75` beats) inside pure-stdlib `vocal_critic.preflight` (`PR #38`, `472c803`) automatically caught **`11` over-held routine endings** (`2.92b` mean, `93.8%` long -> `74.0`) on v1 and scored v2 **`100.0/100`** (`0` over-held, `1.81b` mean, only `5.6%` = 1/18 final Amen `>= 2.75b`).

2. **Motif Diatonic Scale-Lock, Full-Octave LH, `<SP>` Guide Rest Filter & Beat-Locked Micro-Rests (`PAT-025`, `PR #37`, `PR #39`, `PR #40`):**
   - Director audition of the `$0` v2 guide preview caught loud artifacts at `:14` and `:30` plus out-of-tune accompaniment motifs. White-box forensics isolated four exact bugs in `accompaniment.py` and `originals.py`:
     - **`<SP>` MIDI-12 Salamander Sub-Bass Slams:** `render_clean_vocal_guide` failed to skip `pitch == 0` `<SP>` micro-rests, shifting them `+12` semitones into `MIDI 12 (C0)` Salamander hammer slams at `14.101s` (`v1_p2`: *"that `<SP>` I"*) and `29.870s` (`v1_p4`: *"light `<SP>` on"*). Filtering `pitch <= 0` dropped `:14` peak `-11.2 dB` (`0.2897 -> 0.1053`) and `:30` peak `-33.9 dB` (`0.3071 -> 0.0078`).
     - **60 Out-of-Key Accompaniment Notes (`34` Piano + `26` Bass in A Major):** (a) 10-semitone LH bounds `(48, 58)` excluded pitch class `B`, silently clamping every V2-V4 `Bm7` into a `C3+G3` C-major chord; (b) `add9` voicings and cadence fills derived `root_pc` from `bass_midi` instead of the chord root, injecting `A#4` on `E/G#` and `D#4`/`D#5` on `A/C#`; and (c) chromatic `+-1` walking bass injected `C2`/`D#2`/`F2`/`G2`.
     - **Micro-Rest Barline Drift:** Inserting `130 ms` `<SP>` tokens without borrowing duration from the preceding note shifted downstream syllables `+130 ms` to `+260 ms` across chord barlines.
   - Porting `@motif-studio/music-theory` (`scales.ts`, `chords.ts`, `motif.ts`) invariants into `accompaniment.py` (`PR #37`, `a2cfbdf`), adding beat-locked duration borrowing in `originals.py` + `vocal_composer.motif_bridge` (`PR #39`, `c3adcb9`), and shipping `audit_accompaniment_diatonic` (`PR #40`, `c51797a`) drove off-key accompaniment notes from **`60 / 707` -> `0 / 707`** (`0/594` piano, `0/113` bass, `PASS`) and gave direct `originals.py` compilation **`100.0/100`** with `0` clashes and `100.0%` on-grid timing — immediately earning Director `"This is great! Beautiful."` on the rebuilt `$0` preview.

3. **Vocal-to-Backing Mix Staging (`+10.8 dB` Masking Trap), `PAT-022` Continuity, & Law XI Validation:**
   - Rendering *Porch Light Still On* v2 (`147.58s`, 18 phrases incl. 7-bar Bridge) on the RTX 5090 achieved new all-time studio perceptual highs (**`MixPQ = 7.946 / CE = 7.485`**), improved mean cadence-hold MAE (`15.7c -> 12.8c`, Bridge climax `0.4c`, final Amen `4.5c`, `-180.0 dBFS` tail), and eliminated v1's `v2_p1` whisper collapse via `PAT-022` (`-20.6..-26.0 dB` across all 18 phrases).
   - Fresh blind `Gemini 4 Carbon` audit (`crit_5f93e957e476`, `5.8/10`) praised the 100%-in-tune piano arc, consistent chest timbre, and clean tonic fade, while revealing two subtle mix/diction truths:
     - **Dry Vocal `+10.8 dB` Masking Trap:** Even with Sprint 32's `750-1150 Hz` woody bass snap (`PAT-023`), mixing `-17.6 LUFS` dry vocal over `backing * 0.90` left vocal **`+10.8 dB` hotter in the midrange (`50.7` vs `39.9 dB`)** and pulled `55-130 Hz` bass sub-weight down `-3.7 dB` (`63.9 -> 60.2 dB`), making the upright bass sound buried; zero-breath gaps also felt dry (independently validating `PAT-011` Law XI physiological breaths). A `$0` CPU remix (`-2.8 dB` vocal, `+2.8 dB` backing, Law XI breaths, shared studio chamber) restored `55-130 Hz` sub-weight to **`64.8 dB` (`+4.6 dB`)** and settled vocal-over-backing midrange delta at a natural **`+5.8 dB`**.
     - **Over-Broad Diction Heuristics Falsified:** Inserting `130 ms` `<SP>` after ordinary alveolar stops (`t`/`d`) chopped legato refrains (*"porch light `<SP>` on"* read as pitch-stepped) and clipped `-t` on *"Heavy coat `<SP>` on"*; splitting `-ing` slurs (*"Shake"+"ing"*) sounded like *"Shake-in"*; and pushing `SirWillPerkins` to `E4 (MIDI 64)` in the Bridge caused upper-register formant grain (stay `<= D4 / MIDI 62` in G Major).

4. **The Emotional Prosody Horizon (Director Verdict `crit_66f77ce9b255`):**
   - Director praised the v2 Primary Studio Master (*"This is amazing"*) while identifying the decisive artistic gap between clean studio polish and tear-jerking emotional impact: **human vocal prosody** (dynamic vulnerability, non-metronomic rubato, cry-voice timbre, and a controlled vocal crack/break at the exact poignant turn), launching Wave 22 Deep Research (Carbon) Vocology.

## Key points

- **Enforce Motif Scale-Lock on Generated Accompaniment Too:** Checking vocal melody against chords is not enough — every generated piano LH/RH voicing, `add9`, cadence fill, and walking bass approach must pass `audit_accompaniment_diatonic` (`0` off-key notes) with chord root parsed separately from slash bass and full-octave `(>= 12 semitone)` folding bounds.
- **Scope `130 ms` `<SP>` Micro-Rests Tightly:** Restrict `<SP>` glottal separators to sibilants (`-s/-ce/-sh/-z`) and explicit commas/semicolons (`"set, and"`), always borrowing `<SP>` duration from the preceding note so chord barlines never drift; never break legato `t`/`d` phrases (`"light on"`) or split `-ing` words into two tokens.
- **Mix Vocal + Duo Inside One Acoustic Room (`+5..+6 dB` Mid Pocket):** Dry vocal stems mixed `+10 dB` over backing both expose SVS artifacts and perceptually erase woody upright bass even when the isolated bass bus is healthy; shared chamber reverb + Law XI physiological breaths + `+5.8 dB` midrange pocket unify the duo.

## Studio relevance

`act`: Gate every original composition through `dogfood-vocals originals compile` (`PR #39`, beat-locked micro-rests + `PAT-020` harmony + `PAT-024` cadence hold restraint) AND `vocal_composer.audit_accompaniment_diatonic` (`PR #40`, `0` off-key piano/bass notes); tighten `insert_sibilant_vowel_micro_rests` to exclude non-comma `t`/`d` legato pairs and keep `-ing` single-note; mix acoustic ballad masters at `+5..+6 dB` vocal-over-backing midrange pocket with shared room reverb and Law XI breaths; and apply Wave 22 Deep Research emotional-prosody levers in *Porch Light Still On* v3.

## Claims

- [verified] [c-w21e001] Porting `@motif-studio/music-theory` scale-lock and chord-root invariants into `dogfood_vocals.accompaniment` (`PR #37`, `a2cfbdf`), adding beat-locked micro-rest borrowing in `originals.py` (`PR #39`, `c3adcb9`), and shipping `vocal_composer.audit_accompaniment_diatonic` (`PR #40`, `c51797a`) eliminated all `60` off-key accompaniment notes on *Porch Light Still On* v2 (`34/594` piano + `26/113` bass -> `0/594` piano and `0/113` bass, `PASS`), eliminated all `11` `<SP>` `MIDI 12 (C0)` Salamander sub-bass guide slams (`:14` peak `-11.2 dB`, `:30` peak `-33.9 dB`), and brought direct `compile_original_song_score` output to `100.0/100` (`0` clashes, `100.0%` on-grid, `0` over-held). (via: `dogfood-vocals` PRs `#37`, `#39`, `#40` and `build_original_01_porch_light_v2.py`, 2026-12-18)
- [verified] [c-w21e002] Pure-stdlib `PAT-024` Cadence Hold Restraint preflight (`PR #38`, `472c803`, `149` pytest) discriminated *Porch Light Still On* v1 (`11` over-held routine endings, `2.92b` mean, `93.8%` `>= 2.75b`, `score 74.0`, flagging `OVERHELD_ROUTINE_ENDING` + `EXCESSIVE_ALL_LINE_HOLDS`) from v2 (`0` over-held routine endings, `1.81b` mean, `5.6%` final Amen `>= 2.75b`, `score 100.0`). (via: `dogfood-vocals` PR `#38` and real-boundary `audit_score_preflight` verification, 2026-12-18)
- [verified] [c-w21e003] Full 18-phrase RTX 5090 render of *Porch Light Still On* v2 (`147.58s`) set a new studio perceptual high (`MixPQ = 7.946 / CE = 7.485`, `12.8c` mean CadHold with `0.4c` Bridge climax and `4.5c` final Amen, `-180.0 dBFS` tail, `PAT-022` RMS continuity `-20.6..-26.0 dB`), while blind `Gemini 4 Carbon` audit (`crit_5f93e957e476`, `5.8/10`) and spectral forensics proved that mixing dry `-17.6 LUFS` vocal over `backing * 0.90` created a `+10.8 dB` midrange masking gap (`50.7` vs `39.9 dB`) and `-3.7 dB` sub-bass drop (`63.9 -> 60.2 dB`), corrected at `$0` GPU cost by `remix_orig01_v2_room_bass.py` (`V2_sub = 64.8 dB`, `+5.8 dB` mid pocket, shared studio chamber + Law XI breaths). (via: AI Studio session `1ClVpvjaqhszmJyFtoQB4TPwYlVCp04Up`, `orig01_v2_summary.json`, and `remix_orig01_v2_room_bass.py`, 2026-12-18)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals — `dogfood-lab/dogfood-vocals` (`MIT`, PRs `#34`-`#40`, `c51797a`: `PAT-021`-`PAT-025`, `PAT-024` preflight gate, Motif diatonic scale-lock + `<SP>` guide filter, beat-locked micro-rests, `vocal_composer.motif_bridge`, `155` pytest, `13/13` Node CLI).
- [primary] https://aistudio.google.com/prompts/1S0BVLGUI6UK4ox33OcMmol32jMfnu36z — Fresh-session blind Google AI Studio (`Gemini 4 Carbon`) ear audit of *Porch Light Still On* v1 (`6.4/10`, `2026-12-18`).
- [primary] https://aistudio.google.com/prompts/1ClVpvjaqhszmJyFtoQB4TPwYlVCp04Up — Fresh-session blind Google AI Studio (`Gemini 4 Carbon`) ear audit of *Porch Light Still On* v2 (`5.8/10`, `2026-12-18`).
- [primary] https://github.com/mcp-tool-shop-org/motif — `@motif-studio/music-theory` (`scales.ts`, `chords.ts`, `motif.ts`, `variation.ts`) source invariants ported into `dogfood-vocals` accompaniment and `vocal_composer.motif_bridge`.
