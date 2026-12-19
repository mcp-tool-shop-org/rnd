---
id: 2026-12-19-wave25-archival-static-bandlimit-and-swung-jazz-blues-preview
title: "78rpm Archival Static Bandlimiting (110-3000 Hz) & Swung 4/4 Jazz-Blues Composition Engine for Original Song #2 (Vocology Wave 25)"
date: 2026-12-19
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, archival-audio, scat, swing, jazz-blues, walking-bass, dogfood-vocals, vocal-critic, pat-038, pat-039, pat-040, pat-041]
---

## Summary

Following Director listening feedback noting prominent 1914-1924 78rpm shellac surface static on the six archival study transfers (`REF-007` and `REF-008`), **Vocology Wave 25** (`dogfood-lab/dogfood-vocals#53` on `2f542e0`, extending Gemini Agent's autonomous streak to **47 consecutive first-shot PRs**, `195` pytest, `15/15` Node CLI, `41` bundled patterns `PAT-001`-`PAT-041`, `$0.00` GPU spend) benchmarked and shipped zero-phase `110-3000 Hz` vocal-core bandlimiting (`archival_bandlimit: bool = True`) inside `profile_acapella_scat_shape` (`dogfood-vocals scat-scan`), recovering **6 out of 6 (`100%`)** historical transfers into `SWING_SCAT_GROOVE` under pure-CPU YIN pitch tracking while keeping unpitched noise rejection at `0.000`. In parallel, we shipped `accompaniment_style="swung_jazz_blues"` (4-to-the-bar walking upright bass in `MIDI 33..46` + Charleston Beat-1 / swung `"2-and"` Salamander Concert Grand comping, zero drums) and `apply_swing_bounce_and_pocket` (`PAT-038` + `PAT-039`), co-designing and compiling the `100.0/100` preflight-passing `$0` acoustic guide preview of **Original Song #2 (*"Last Call on Cellar Glass"*)** with `Gemini 4 Carbon`.

### Key Empirical Findings

1. **Why 78rpm Shellac Static Degraded Full-Band YIN & How `110-3000 Hz` Isolates the Human Groove Core:**
   - **Clean-room separation from SVS timbre:** Archival 1914-1924 recordings are never used as SVS timbre prompts or spectral-tilt targets (synthesis always conditions on clean 44.1 kHz studio `CC BY` / `CC0` recordings such as `SirWillPerkins`).
   - **Full-band static dilution vs `110-3000 Hz` vocal-core bandpass:** Broadband shellac hiss (`> 3.0 kHz`) and sub-110 Hz turntable rumble diluted full-band CPU YIN (`--no-fcpe`) `voiced_pitch_lock_ratio` below the `0.450` groove gate on `3/6` historical transfers (`1916 Fisk Jubilee`: `0.347`; `1924 Cliff Edwards Fascinating Rhythm`: `0.428`; `1924 Cliff Edwards It Had to Be You`: `0.443`), triggering false `UNPITCHED_SPEECH_PATTER` verdicts.
   - Applying a 3rd-order zero-phase Butterworth bandpass (`110-3000 Hz`, `sosfiltfilt`) prior to 10 ms log-energy and YIN extraction lifted all 6 historical recordings cleanly above `0.59` into **`6/6` (`100%`) `SWING_SCAT_GROOVE`** (`1914 Tuskegee`: `0.798 -> 0.818`; `1916 Fisk`: **`0.347 -> 0.639`**; `1921 Southern Four`: `0.550 -> 0.631`; `1924 Cliff Edwards Fascinating Rhythm`: **`0.428 -> 0.598`**; `1924 Cliff Edwards It Had to Be You`: **`0.443 -> 0.742`**, `swing=1.739x`, `pocket=0.993`; `1924 Marion Harris`: `0.634 -> 0.738`), while bandlimited Gaussian white-noise patter bursts maintained **`0.000`** voiced pitch lock (zero false pitch locks).

2. **Pre-GPU White-Box Catch on 12-Bar Blues Phrase-vs-Chord Grid Alignment (*"Last Call on Cellar Glass"*):**
   - Co-writing **Original Song #2 (*"Last Call on Cellar Glass"*, `G Minor Jazz-Blues`, `90 BPM`, `4/4`, `1.67x` triplet swing, `F3-F4` `MIDI 53-65`, 56 bars / `154.33 s`)** with AI Studio (`Gemini 4 Carbon`) initially spaced 4 three-bar vocal phrases (`+0, +12, +24, +36` beats) against a `4+4+4` bar chord table, creating 15 minor-2nd `CHORD_MELODY_CLASH` collisions (`score=58.0 FAIL`, e.g., `Db4`/`Eb4` singing over `D9` and `G3` landing on `D9`'s `F#3`).
   - Running `< 1 ms` `audit_score_preflight` caught every collision before rendering audio. Re-locking the 12-bar stanza harmony to the exact `3+3+3+3`-bar phrase cadence grid (`Gm7-Cm9-Gm7 | G9(2b)-Cm9(4b)-Cm6(6b) | Gm7-E9-Am7b5 | Eb9-D9(2b)-Gm7/Gm6`) and placing primary lexical accents on `4/4` strong beats / Charleston `"2-and"` anticipations raised preflight to **`100.0/100 PASS`** (`0` chord clashes, `0` voicing clashes, `100.0%` on-grid swung timing, `67.9%` stepwise motion, `0` wide leaps `>= 8` st, `1.67` beats mean routine tail hold, `551` Yamaha C5 Salamander Grand Charleston notes `>= MIDI 51`, and `221` 4-to-the-bar walking upright bass notes in `MIDI 33..46`).

## Key points

- **Bandlimit Historical 78rpm Transfers to `110-3000 Hz` Before Groove/F0 Extraction:** Keep `archival_bandlimit=True` (default in `profile_acapella_scat_shape` and `dogfood-vocals scat-scan`) so shellac hiss (`> 3 kHz`) and turntable rumble (`< 110 Hz`) cannot corrupt YIN periodicity or dynamic pocket ratios, and pass `--no-archival-bandlimit` only when diagnosing raw wideband artifacts.
- **Lock Phrase Windows Bar-for-Bar to Jazz-Blues Turnarounds (`PAT-020`):** When setting 4 vocal phrases across a 12-bar (`48`-beat) jazz-blues stanza (`3` bars = `12` beats per phrase), align the `bVI9 -> V9 -> i7` (`Eb9 -> D9 -> Gm7/Gm6`) turnaround directly to Phrase 4 (`+36..+48` beats) and split `V9/iv -> iv9` (`G9 -> Cm9`) on Beat 3 of Bar 4 (`+14.0` beats) so blue-5th curls (`Db4 -> C4`) resolve cleanly without `B3`-vs-`C4` rubs.

## Studio relevance

`act`: Use `accompaniment_style="swung_jazz_blues"` and `apply_swing_bounce_and_pocket` (`dogfood-vocals#53`) for swung `4/4` jazz-blues and scat vocal numbers, always running `audit_score_preflight` (`100.0/100 PASS`, `0` chord clashes) and staging a `$0` Salamander Grand + Walking Upright Bass guide preview before spending RTX 5090 SVS synthesis cycles.

## Claims

- [verified] [c-w25e001] Enabling `110-3000 Hz` zero-phase Butterworth bandlimiting (`archival_bandlimit=True` in `profile_acapella_scat_shape`, `dogfood-lab/dogfood-vocals#53` `2f542e0`) lifted CPU YIN (`--no-fcpe`) `voiced_pitch_lock_ratio` across all 6 Public-Domain 1914-1924 78rpm transfers into `6/6` (`100%`) `SWING_SCAT_GROOVE` (`1916 Fisk`: `0.347 -> 0.639`; `1924 Cliff Edwards Fascinating Rhythm`: `0.428 -> 0.598`; `1924 Cliff Edwards It Had to Be You`: `0.443 -> 0.742`; `1914 Tuskegee`: `0.798 -> 0.818`; `1921 Southern Four`: `0.550 -> 0.631`; `1924 Marion Harris`: `0.634 -> 0.738`) while keeping bandlimited Gaussian white-noise bursts at `0.000` voiced fraction. (via: `task-46719.log`, `task-46749.log`, and `dogfood-vocals#53`, 2026-12-19)
- [verified] [c-w25e002] Merging `dogfood-lab/dogfood-vocals#53` (`2f542e0`, `4/4` green CI, `195` pytest, `15/15` Node CLI, `41` bundled patterns `PAT-001`-`PAT-041`, 47th consecutive first-shot PR) shipped `archival_bandlimit` + `--no-archival-bandlimit`, `build_swung_jazz_blues_events` (`accompaniment_style="swung_jazz_blues"`), and pure-stdlib zero-drift `apply_swing_bounce_and_pocket`. (via: `dogfood-vocals#53` and `task-46773.log`, 2026-12-19)
- [verified] [c-w25e003] Original Song #2 (*"Last Call on Cellar Glass"*, `G Minor Jazz-Blues`, `90 BPM`, `4/4`, `swing_ratio=1.67`, `MIDI 53-65`, `56` bars / `154.333 s`) cleared `audit_score_preflight` at `100.0/100 PASS` (`0` chord clashes, `0` voicing clashes, `100.0%` on-grid swung timing, `67.9%` stepwise motion, `1.67` beats mean routine tail hold, `crit_c617a0a21a97`) and rendered `$0` CPU `salamander_grand` + 4-to-the-bar walking upright bass (`551` piano notes `>= MIDI 51`, `221` bass notes in `MIDI 33..46`) previews served `HTTP 200` on `http://127.0.0.1:8766/original_02_cellar_glass.html`. (via: `task-46774.log` and `crit_c617a0a21a97` in `patterns.db`, 2026-12-19)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals/pull/53 — `dogfood-lab/dogfood-vocals` PR `#53` (`2f542e0`: `archival_bandlimit`, `build_swung_jazz_blues_events`, `apply_swing_bounce_and_pocket`, `PAT-036` & `PAT-038`-`PAT-041` bundled, `195` pytest, `15/15` Node CLI).
- [primary] https://archive.org/details/loc-jukebox-653180-good-news-the-chariot-s-coming — Fisk University Jubilee Quartet (1916, LOC National Jukebox, Public Domain) *Good News, the Chariot's Coming* (`0.347 -> 0.639` YIN lock recovery under `110-3000 Hz` vocal-core bandlimiting).
- [primary] https://archive.org/details/78_it-had-to-be-you_cliff-edwards-ukelele-ike-kahn-jones_gbia0277063b — Cliff Edwards ("Ukulele Ike", 1924 Public Domain FLAC) *It Had to Be You* (`0.443 -> 0.742` YIN lock recovery under `110-3000 Hz` vocal-core bandlimiting).
