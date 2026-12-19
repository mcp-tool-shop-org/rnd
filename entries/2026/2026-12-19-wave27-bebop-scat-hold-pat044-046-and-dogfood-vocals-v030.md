---
id: 2026-12-19-wave27-bebop-scat-hold-pat044-046-and-dogfood-vocals-v030
title: "Bebop/Scat Generative SVS Falsification (PAT-039), SFZ Key-Release Click Gate (PAT-045), Arrangement Breathing Room (PAT-044), & dogfood-vocals v0.3.0 Release (Vocology Wave 27)"
date: 2026-12-19
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, scat, bebop, falsification, salamander-piano, sfz, release-noise, dogfood-vocals, pat-039, pat-044, pat-045, pat-046]
---

## Summary

Following Director producer audition of **Original Song #2 (*"Last Call on Cellar Glass"* v1.2, `crit_339be27283f2` — `Not a PASS`, placed on hold)**, **Vocology Wave 27** recorded four load-bearing boundary and artifact laws (`PAT-039` flipped to `FALSIFIED` for generative SVS; `PAT-044` arrangement breathing room; `PAT-045` `212`-count Salamander SFZ key-release click gate; `PAT-046` placid crooner prompt monotony ceiling), fixed the periodic `> 900 Hz` SFZ key-release clicking bug directly in `dogfood_vocals.salamander_piano` (`dogfood-lab/dogfood-vocals#57`, `205` pytest, `16/16` Node CLI, `27/27` shipcheck `100%`), bundled `catalog/patterns.json` (`46` patterns: `35 PROVEN`, `7 FALSIFIED`, `4 CANDIDATE`) and `catalog/reference_studies.json` (`8` PD studies) into the published npm tarball, and tagged **`dogfood-vocals v0.3.0`** for dual npm + PyPI OIDC publication before placing the bebop/scat vocal lane on hold.

### Key Empirical Findings

1. **Generative Score-Conditioned SVS Bebop/Scat Falsification (`PAT-039 -> FALSIFIED`) & Crooner Monotony Ceiling (`PAT-046`):**
   - Even when Whisper transcribes swung scat vocables at `0.0%` WER (`"doo-dah, doo-bop, shoo-dah."`) and white-box `scat-scan` reports `1.000` staccato pocket damping and `5.6c` cadence pitch lock, both Director audition (`crit_339be27283f2`: *"the skatting and bee bop don't really hit properly. Also the voice or the emotion is too monotone for the expressive emotes"*) and blind `Gemini 4 Carbon` audits (`crit_4ee778db1564`, `crit_0e9531771d04`, `Swing & Scat Groove 5/10`) independently confirmed that current score-conditioned flow-matching SVS renders scat vocables as flat, literal sung text without idiomatic horn-like tongue/lip transients, timbral rasp, or spontaneous expressive inflection.
   - `PAT-039` is therefore flipped to **`FALSIFIED`** for generative score-conditioned SVS (retaining `scat-scan` strictly as an analytical profiler for human reference recordings), while `PAT-046` records the **placid sustained crooner prompt monotony ceiling** on high-emote blues/jazz material.

2. **Arrangement Suffocation From Wall-to-Wall 4-to-the-Bar Comping (`PAT-044`):**
   - Running 4-to-the-bar walking upright bass + Beat-1 / `"2-and"` / `"4-and"` Charleston piano stabs + inter-phrase blues piano fills continuously from Bar 1 through Bar 56 left zero acoustic breathing space (`crit_339be27283f2`: *"It's too much without room to breathe"*), contrasting sharply with the Official Director `PASS` on sparse stanza-pyramid Original Song #1 (*"Porch Light Still On"* v4.1, `crit_f8f3cc29bb77`).

3. **Quantitative Root Cause of Periodic Clicking Throughout (`PAT-045` — `212` Stacked SFZ `rel*.wav` Key-Release Clacks):**
   - Investigating the Director's observation (*"Also there's a clicking sound throughout"*) via per-stem `> 900 Hz` 10 ms peak-frame analysis (`task-47185.log`) proved **`0` spikes on `bass_L`** (`max|d2| = 0.0032`) vs **`212` `> 900 Hz` transient spike frames on `piano_L`**.
   - Root cause in `src/dogfood_vocals/salamander_piano.py` (`line 269`): `if include_release_noise and note.duration_sec >= 0.28:` triggered 4 simultaneous mechanical damper/key-return WAV samples (`rel*.wav` at `r_gain = 0.015` per voice = `0.060` stacked) on every short `0.35-0.73 s` 4-note Charleston chord release across 56 bars — amplified further in relative prominence whenever low piano fundamentals (`< 205 Hz`) were high-passed to clear the upright bass.
   - Raising the `trigger=release` threshold to **`note.duration_sec >= 1.35`** and lowering `r_gain` to **`0.006`** (`dogfood-vocals#57`, verified by `test_pat045_salamander_release_noise_gated_to_long_sustains`) eliminates 100% of rhythmic comping key-off clicks while preserving subtle damper release air on long ballad sustains.

## Key points

- **Hold Generative Bebop/Scat Until Expressive Articulation Transfer Exists (`PAT-039`, `PAT-046`):** Do not use score-conditioned flow-matching SVS + single-crooner prompts for bebop/scat or high-emote blues/jazz; keep the vocal lane focused on lyrical melodies with genuine breathing room (`PAT-044`).
- **Never Fire SFZ `trigger=release` Samples on Short Rhythmic Chords (`PAT-045`):** Gate piano `rel*.wav` mechanical key-return noise strictly to `note.duration_sec >= 1.35 s` (`r_gain <= 0.006`) so multi-note comping stabs never stack periodic `> 900 Hz` clicks.

## Studio relevance

`act`: Freeze the Vocology Wave 1–27 campaign cleanly on published **`@dogfood-lab/dogfood-vocals@0.3.0`** / **`dogfood-vocals==0.3.0`** (`46` bundled patterns, `8` PD studies, `205` pytest, `16/16` Node CLI) with the bebop/scat original-song experiment placed on hold per Director decision.

## Claims

- [verified] [c-w27e001] Per-stem `> 900 Hz` transient spike analysis on Original Song #2 (`task-47185.log`) measured `0` spike frames on the upright bass stem (`max|d2| = 0.0032`) vs `212` `> 900 Hz` spike frames on the Salamander Grand piano stem caused by `4x` stacked `trigger=release` (`rel*.wav`) samples firing on short `>= 0.28 s` Charleston chords; gating `include_release_noise` in `dogfood_vocals.salamander_piano` to `note.duration_sec >= 1.35` (`r_gain = 0.006`, `PAT-045`, `dogfood-lab/dogfood-vocals#57`) eliminates release-sample firing on `< 1.35 s` chords (`atol=1e-12`). (via: `task-47185.log`, `task-47243.log`, and `dogfood-vocals#57`, 2026-12-19)
- [verified] [c-w27e002] Director audition (`crit_339be27283f2`) and blind `Gemini 4 Carbon` audits (`crit_4ee778db1564`, `crit_0e9531771d04`, `Swing & Scat Groove 5/10`) falsified generative score-conditioned flow-matching SVS for bebop/scat vocables (`PAT-039 -> FALSIFIED`) and established `PAT-044` (mandatory arrangement breathing space) and `PAT-046` (placid sustained crooner prompt monotony ceiling), bringing `catalog/patterns.json` to `46` patterns (`35 PROVEN`, `7 FALSIFIED`, `4 CANDIDATE`) and live `patterns.db` to `70` patterns / `27` critiques across `13` songs. (via: `patterns.db` and `dogfood-vocals#57`, 2026-12-19)
- [verified] [c-w27e003] Merging `dogfood-lab/dogfood-vocals#57` and tagging `v0.3.0` (`205` pytest, `16/16` Node CLI, `27/27` shipcheck `100%`, `front-door verify` `PASS`, `atlas check` clean) packaged `catalog/patterns.json` (`46` patterns) and `catalog/reference_studies.json` (`8` studies) in the `20`-file npm tarball (`91.0 kB`), verified via isolated external tarball unpack (`TARBALL_PROOF version=0.3.0 sdk={"patterns":46,"proven":35,"falsified":7,"studies":8}`). (via: `task-47250.log` and `dogfood-vocals#57`, 2026-12-19)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals/pull/57 — `dogfood-lab/dogfood-vocals` PR `#57` (`v0.3.0` release: `PAT-045` `salamander_piano.py` `>= 1.35 s` SFZ key-release click gate, `PAT-039` falsification + `PAT-042`–`PAT-046` `46`-pattern catalog, tarball `files[]` inclusion, `205` pytest, `16/16` Node CLI, `27/27` shipcheck).
- [primary] https://github.com/dogfood-lab/dogfood-vocals/releases/tag/v0.3.0 — `dogfood-vocals v0.3.0` dual OIDC npm (`@dogfood-lab/dogfood-vocals@0.3.0`) + PyPI (`dogfood-vocals==0.3.0`) release.
