---
id: 2026-12-18-wave19-vibrato-mastery-pattern-db-and-ear-flywheel
title: "Vibrato mastery, Zero-IMD mixing, Zero-Mud Duo, SQLite FTS5 Pattern Knowledge DB, and Matched Blind-AI + Director Ear Forensics (Vocology Wave 19)"
date: 2026-12-18
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, vocal-pedagogy, scientific-instrumentation]
tags: [vocology, sembridge, vocalset, scorescope, vocal-critic, vibrato, pattern-db, dogfood-vocals, blind-audit, accompaniment]
---

## Summary

Across **Vocology Wave 19** (`dogfood-lab/dogfood-vocals` `v4.3â€“v4.5`, PRs `#4`â€“`#25` `65eb587`, `21` consecutive first-shot green PRs, `$0.00` cloud spend on local RTX 5090), we progressed from glitch-free solo vocal synthesis (Monograph II) to **human-grade vibrato mastery, Zero-IMD clarity, Zero-Mud acoustic duo accompaniment, a permanent SQLite FTS5 Pattern Knowledge Database, and closed-loop Blind AI Studio + Director matched-ear validation** across full 4-verse (`177.9 s`) singing.

### Key Empirical Breakthroughs (Laws IXâ€“XII & `PAT-001`â€“`PAT-019`)
1. **Prompt-Blended Vibrato Mastery & Law X (`v4.4` 4-Arm Commercial-Safe Shootout):**
   - Blending human `Straight` and `Vibrato` studio condenser phrases (`VocalSet female2`, `CC BY 4.0`) in the SVS reference prompt lifted `Elena Hybrid` (`Db Major`) on `vocal-critic vibrato-scan` from **`37.1` to `81.9 / 100`** (`+44.8` points, median extent `75.9c -> 36.6c`, delayed bloom `2.03x`) â€” earning Director PASS (*"huge jump in quality, natural, emotion, amazing vibrato, no artifacts"*).
   - Solo commercial-safe crooner & baritone arms confirmed Law X (real human prosody transfer) and Law IX (no synthetic self-bootstrap): **`SirWillPerkins` (`CC BY 3.0`, `A Major`)** achieved **`10.1c` MAE**, **`-17.5 dB` warmth**, `14.03 dB` CPPS, Blind AI `5.58`, and Director **PASS #1** (*"Amazing vibrato, emotion, natural, powerful"*); **`Marcus Baritone` (`VocalSet male6`, `CC BY 4.0`, `A Major`)** achieved **`#1` Blind AI `5.78`** (`+0.58` vs v4.3), **`0.0%` WER (`8/8`)**, `12.9c` MAE, `93.2/100` expressiveness, and Director **PASS #2**.
   - **Whisper LM Auto-Correction Blind Spot (`PAT-003`):** `Michelle Noel` (`CC BY 4.0`, `Db Major`) scored `0.0%` Whisper WER and `100/100` Glitch PASS yet received Director **FAIL** due to swallowed opening low-note attack and stretched/slurred enunciation â€” proving Whisper's language model masks slurred/stretched diction that human ears immediately reject.
2. **Zero-IMD Rule (`PAT-009`) & Wave 19 Law XI Breath Forensics (`PAT-010`, `PAT-011`):**
   - Disabling quadratic `x + c*x^2` harmonic exciters (`second_harmonic_mix=0.0`) eliminated `f_i +/- f_j` intermodulation distortion glare on harmonic vocals.
   - Both Director ears and Blind AI Studio independently caught the exact **8-for-8** timestamps (`0:02..1:17`) of identical `-35 dBFS` `4.6 kHz` synthetic breaths; exact-inverse stripping (`-12.9` to `-30.0 dB`) and upgrading `place_pre_phrase_breaths()` to `< 2.8 kHz` LPF `-44..-46 dBFS` (`-24..-26 dB` relative to phrase RMS) with per-breath formant/duration/lead jitter and `skip_first_phrase=True` eliminated synthetic hiss completely.
3. **Zero-Mud `studio_piano_bass` Duo (`PAT-012`, `PAT-013`):**
   - Director auditioned and rejected synthetic brushed drums on intimate ballads while strongly approving **`Salamander Concert Grand`** (`120 Hz` HPF + `-2.5 dB @ 250 Hz` mud carve + `-2.2 dB @ 1800 Hz` vocal pocket, LH lifted `>= MIDI 43`) paired with **`Karplus-Strong` upright bass** (`+2.5 dB` warm balance, zero drums).
4. **Matched Blind AI Studio + Director Forensics on Full 4-Verse `v4.5` (`PAT-015`â€“`PAT-019`):**
   - On `v45_sirwill_full4v_master` (`177.9 s`, `15/16` phrases `0.0%` WER / `0.78%` mean, `MixPQ = 7.922`, `EXPRESSIVE` `-17.29 dB` warmth), **both** the Director (`crit_594490c2481c`) and Blind AI Studio `Gemini 4 Carbon` (`crit_c6c53e0cba26`) independently converged word-for-word on the **same 5 root causes** (confirming `PAT-003` that Whisper WER & `MixPQ` alone are insufficient):
     1. `release_fade_sec=0.220` + `trim_phantom_tail()` sheared off phrase-final coda consonants (`-s` in *"snares"*, `-d` in *"believed"*, `-r` in *"fear"*) -> **Coda-safe release taper** (`PAT-017`).
     2. Splitting *"appear"* -> `["uh", "peer"]` directly after sibilant *"grace"* with zero pause created *"grace-yuh-pear"* (`1:12`) -> **`55 ms` `<SP>` sibilant-to-vowel micro-rest** (`PAT-017`).
     3. Seed selection accepted `v1_p2` *"me"* at `25.2c` MAE -> **Hard `<= 15c` sustained cadence-note pitch gate** (`PAT-019`).
     4. Identical V1â€“V4 piano/bass density stagnated emotional arc and chopped mid-chord at `2:58` -> **V1->V4 Stanza Dynamic Pyramid + `+4.5s` chord decay & `1.5s` fade-out** (`PAT-015`, `PAT-018`).
     5. Karplus-Strong pluck energy `> 1.5 kHz` (`1:26â€“1:29`) read as acoustic guitar rather than upright double bass -> **`<= 650 Hz` thumb-LPF excitation + `90 Hz` hollow wooden body resonance** (`PAT-016`).
5. **Permanent SQLite FTS5 Pattern Knowledge Database & Shape Pattern Extractor (`dogfood-vocals` `65eb587`):**
   - Shipped `catalog/patterns.json` (`vocal-patterns/v1`), pure-stdlib `src/vocal_critic/pattern_db.py` (`SQLite FTS5` + `critiques` table + Markdown Songwriting Brief exporter), zero-NumPy PEP 562 lazy `dogfood-vocals patterns list|search|brief|record-critique` CLI, `src/vocal_critic/shape_patterns.py` (`100%` cov multi-recording Common Vocal Shape -> Pattern DB candidate extractor), `src/vocal_composer/song_craft.py`, and unified 3-engine `scorecard` + `ScoreScope` UI.

## Key points

- **Closed-Loop Human + Blind-LLM Ear Verification Works:** Blind `Gemini 4 Carbon` matched Director ear catches word-for-word (`"snares"`, `"grace appear"`, `"believed"`, `"me"`, `"fear"`) where automated Whisper WER (`0.78%`) and `MixPQ` (`7.922`) both missed the flaws.
- **Persistent Pattern Memory Replaces Ad-Hoc Prompting:** All proven levers and falsified anti-patterns now live in `dogfood-vocals` `catalog/patterns.json` and live studio `patterns.db`, exporting genre-filtered songwriting briefs before every new original composition or reference study.
- **Multi-Frame Baritone YIN Guard & Score-Guided Pitch Bounding:** Added `2..6`-frame voiced-median octave-continuity guard (`glitch_forensics.py`) plus optional `expected_f0_hz` pitch bounds to prevent baritone/soprano sub-harmonic false alarms.

## Studio relevance

`act`: Run every multi-verse vocal render and original composition through the closed-loop flywheel: export `dogfood-vocals patterns brief` -> apply `song_craft` (G2P hazard sanitization, `55 ms` sibilant-vowel micro-rests, coda-safe release taper, `<= 15c` cadence pitch gate) + `studio_piano_bass` (woody `<= 650 Hz` upright bass, V1->V4 Dynamic Pyramid, `+4.5s` fade tail) -> audit via unified `scorecard` + Blind AI Studio + Director ears -> persist critiques via `dogfood-vocals patterns record-critique`.

## Claims

- [verified] [c-w19e001] On the `v4.4` 4-arm commercial-safe shootout (`http://127.0.0.1:8766/v44_mastery.html`), Straight->Vibrato reference prompt blending raised `Elena Hybrid` (`VocalSet female2`, `CC BY 4.0`) `vocal-critic vibrato-scan` from `37.1` to `81.9 / 100` (`75.9c -> 36.6c`, `2.03x` delayed bloom); `SirWillPerkins` (`CC BY 3.0`) scored `10.1c` MAE and `-17.5 dB` warmth (Director PASS #1); `Marcus Baritone` (`VocalSet male6`, `CC BY 4.0`) ranked `#1` Blind AI at `5.78` (`0.0%` WER `8/8`, `12.9c` MAE, Director PASS #2); while `Michelle Noel` (`CC BY 4.0`) received Director FAIL despite `0.0%` Whisper WER and `100/100` Glitch PASS, empirically validating `PAT-003`. (via: `v44_blind_audits.json`, `dogfood-vocals` PRs `#15`â€“`#20`, and Director audition, 2026-12-18)
- [verified] [c-w19e002] Stripping identical `-35 dBFS` `4.6 kHz` synthetic breaths (`-12.9` to `-30.0 dB` exact-inverse removal) after 8-for-8 matched Director + Blind AI timestamp detection (`0:02..1:17`) and replacing them with `< 2.8 kHz` LPF `-44..-46 dBFS` varied physiological breaths (`skip_first_phrase=True`, `PR #19`) plus zero-IMD (`second_harmonic_mix=0.0`) and Zero-Mud `studio_piano_bass` Duo (`Salamander Grand` `120 Hz` HPF / `-2.5 dB @ 250 Hz` + `Karplus-Strong` upright bass, zero drums, `PR #20`) eliminated metallic hiss and low-end mud across all passing arms. (via: `dogfood-vocals` `4783ca3` & `decf96d`, 2026-12-18)
- [verified] [c-w19e003] On full 4-verse `v45_sirwill_full4v_master` (`177.9 s`, `0.78%` Whisper WER across `16` phrases, `MixPQ = 7.922`), independent Blind AI Studio (`Gemini 4 Carbon`, `crit_c6c53e0cba26`, `3.4/10` commercial readiness) and Director (`crit_594490c2481c`, `NOT A PASS`) audits converged word-for-word on clipped phrase-final consonants (`"snares"`, `"believed"`, `"fear"`), `"grace-yuh-pear"` liaison (`1:12`), out-of-tune sustained `"me"` (`25.2c` MAE), flat V1â€“V4 dynamic arrangement with `2:58` hard cutoff, and metallic `> 1.5 kHz` bass pluck transients, recorded live in SQLite FTS5 `patterns.db` (`dogfood-vocals` `65eb587`). (via: AI Studio session `1fv_zfWD_eNtwuuDFQOG0HDUUgMRDE7qv`, `v45_summary.json`, and `E:/AI/rnd-local/bridge/patterns.db`, 2026-12-18)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals â€” `dogfood-lab/dogfood-vocals` (`MIT`, `65eb587`, PRs `#4`â€“`#25`: `vocal_critic.vibrato`, `scorecard`, `pattern_db`, `shape_patterns`, `vocal_composer.song_craft`, `studio_piano_bass`, ScoreScope Unified Scorecard).
- [primary] https://aistudio.google.com/prompts/1fv_zfWD_eNtwuuDFQOG0HDUUgMRDE7qv â€” 100% blind fresh-chat Google AI Studio (`Gemini 4 Carbon`) ear audit of `v45_sirwill_full4v_master` (`2026-12-18`).
- [primary] https://zenodo.org/records/1442513 â€” Wilkins et al. (2018), *VocalSet: A Singing Voice Dataset* (`v1.1`, `CC BY 4.0`, `male6` Marcus & `female2` Elena Straight/Vibrato reference stems).
- [primary] https://github.com/ASLP-lab/SemBridge â€” `ASLP-lab/SemBridge` (`Apache-2.0`, 44.1 kHz score-conditioned SVS baseline).
