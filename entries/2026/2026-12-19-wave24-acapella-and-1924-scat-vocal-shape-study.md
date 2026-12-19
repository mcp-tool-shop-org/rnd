---
id: 2026-12-19-wave24-acapella-and-1924-scat-vocal-shape-study
title: "Multi-Version Unaccompanied A Cappella & 1924 Early Jazz Scat Vocal Shape Study, Director PASS on Porch Light Still On, and scat-scan CLI (Vocology Wave 24)"
date: 2026-12-19
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, music-theory, scientific-instrumentation]
tags: [vocology, acapella, scat, swing, blue-notes, dogfood-vocals, vocal-critic, pattern-db, pat-035, pat-036, pat-038, pat-039, pat-040, pat-041]
---

## Summary

Across **Vocology Wave 24** (`dogfood-lab/dogfood-vocals` PRs `#51`-`#52` on `c27ae80`, extending Gemini Agent's autonomous streak to **46 consecutive first-shot zero-fix PRs**, `192` pytest, `15/15` Node CLI, `37` bundled patterns, `8` Public-Domain reference studies `REF-001`-`REF-008`, and **`65` live `patterns.db` entries: `31 PROVEN`, `6 FALSIFIED`, `28 CANDIDATE`, `21` critiques across `9` unique songs**), **Original Song #1 (*"Porch Light Still On"* v4 / v4.1 Zero-Swoosh)** earned an **official Director `PASS`** (`crit_f8f3cc29bb77`) following a 19-for-19 exact-second breath-swoosh confirmation (`crit_eee287e4cc8a`, `PAT-035` & `PAT-036` promoted to `PROVEN`), and we executed a **6-recording (`18.8 min`) Public-Domain Unaccompanied A Cappella & 1924 Early Jazz Scat Vocal Shape Study** (`$0.00` GPU spend) isolating **four proven groove & microtonal vocal laws (`PAT-038`-`PAT-041`)**.

### Key Empirical Findings

1. **19-for-19 Breath-Swoosh Verification & Official Director `PASS` on Original Song #1 (`PAT-035` & `PAT-036` -> `PROVEN`):**
   - Independent Director listening (`crit_eee287e4cc8a`) identified all **19 out of 19** `-34 dBFS` synthetic 1/f noise breath injections (`0:11.5..2:31.2`) to the exact second (`±0.4 s`). Removing all 19 synthetic breath swooshes and rebalancing `v4.1` into a `+3.971 dB` (`PAT-030 PASS`) `28 ms` pre-delayed `1.28 s` wooden studio chamber with `2.6-3.8 kHz` dynamic de-glare earned an explicit **Director `PASS`** (`crit_f8f3cc29bb77`).
   - `PR #51` (`0433e92`) codified `PAT-034` (`FALSIFIED`) and `PAT-035` (`PROVEN`) into `catalog/patterns.json` (`37` bundled patterns) and shipped `PAT035_SAFE_SYNTHETIC_CEILING_DB = -48.0` + `audit_synthetic_breath_swooshes`.

2. **3-Version Unaccompanied A Cappella Shape Study (*"Good News, the Chariot's Coming!"* — 1914 Tuskegee, 1916 Fisk Jubilee, 1921 Southern Four; `REF-007`):**
   - With zero backing instruments (`100%` pure human vocal energy across `513.2 s`), all three pre-1922 ensembles articulated words **`3.1x` faster** than our 5-singer *Danny Boy* ballad baseline (`0.320 s` vs `1.003 s` median word; `2.942 Hz` onset rate, `0.260 s` median IOI) without sounding like rushed speech patter by combining:
     - **Syncopated Swing Bounce (`PAT-038`):** **`1.614x`** median consecutive long/short IOI ratio (`1.614x` Tuskegee 1914, `1.871x` Fisk 1916, `1.542x` Southern Four 1921).
     - **Staccato Pocket Release (`PAT-039`):** **`84.9%`** of sub-second syllable transitions damped `>= 4.5 dB` between bounces (`84.3%`, `84.9%`, `90.7%`; `3.26 dB` median attack crest).
     - **Gospel Microtonal Scoops & Fall-Offs (`PAT-040`):** **`+65.7c`** rapid upward onset curls (`+57.7c..+74.7c` in `30-110 ms`) and **`-175.0c`** phrase-tail fall-offs (**`175.0c` on 1914 Tuskegee vs `176.0c` on 1916 Fisk — `1.0` cent cross-ensemble agreement!**).
     - **Pocket Catch-Breaths (`PAT-041`):** **`0.190 s`** median catch-breath (`0.140-0.205 s` — **`5.3x` shorter** than *Danny Boy*'s `1.000 s` ballad breaths).

3. **3-Recording 1924 Early Jazz & Scat Shape Study (Cliff Edwards *"Ukulele Ike"* & Marion Harris, 1924 Public Domain FLACs; `REF-008`):**
   - Comparing 1924 jazz scat pioneer Cliff Edwards (*"It Had to Be You"* improvised `"eedle-deedle-dee"` scat chorus + *"Fascinating Rhythm"* syncopated effer-scat solo) against 1924 blues-jazz torch singer Marion Harris (*"It Had to Be You"* w/ Phil Ohman piano) across `615.8 s` revealed how human scat separates itself from both torch singing and speech patter:
     - **Locked Triplet Swing Bounce (`PAT-038`):** **`1.714x`** median IOI ratio across all three 1924 recordings within `±0.04x` (`1.714x` Cliff Edwards *It Had to Be You*, `1.655x` Marion Harris, `1.727x` Cliff Edwards *Fascinating Rhythm*).
     - **Hyper-Crisp Scat Pocket & Consonant Crest (`PAT-039`):** Cliff Edwards's scat tracks hit **`94.0%` and `91.6%` staccato pocket release** with **`4.14-4.37 dB` percussive consonant crest** (`+1.0..+1.3 dB` sharper attack bounce than Marion Harris's `3.11 dB` / `84.1%` lyric torch phrasing).
     - **Neutral-Third Blue-Note Curls & Jazz Fall-Offs (`PAT-040`):** **`+75.1c`** median rapid upward blue-note curl (`+64.5c..+81.1c`, peaking at `178` scoops on *Fascinating Rhythm*) paired with **`-148.4c`** (`-134.7c..-183.5c`) downward tail fall-offs and **`0.160 s`** (`0.160-0.190 s`) groove catch-breaths (`PAT-041`).
   - `PR #52` (`c27ae80`) shipped `profile_acapella_scat_shape` and `dogfood-vocals scat-scan` + `REF-007`/`REF-008`.

## Key points

- **Why Fast Human Scat Sounds Musical While Fast SVS Patter Sounds Like TTS (`PAT-038` + `PAT-039`):** Fast SVS patter (`PAT-031`) smears adjacent syllables at `1.00:1` uniform timing with continuous energy, whereas human scat & rhythmic a cappella pair **`1.61x-1.73x` triplet swing bounce** with **`85%-94%` `>= 4.5 dB` inter-syllable staccato damping pockets** and **`+4.1..+4.4 dB` consonant attack crests**.
- **Two-Sided Microtonal Pitch Framing (`PAT-040`):** Soulful a cappella and jazz scat bookend pitched vowel nuclei with a `+65..+75c` (`30-110 ms`) upward blue-note onset curl and a `-148..-175c` (`110-180 ms`) phrase-tail downward fall-off.
- **Genre-Scaled Breath Pockets (`PAT-041` + `PAT-035`):** Compress rest/catch-breath pockets from `1.00 s` (slow ballads) down to `0.15-0.21 s` for swing, scat, and upbeat spirituals — always silent/clean (never synthetic pink-noise swooshes).

## Studio relevance

`act`: Use `dogfood-vocals scat-scan` (`PR #52`) and `PAT-038`-`PAT-041` (`1.61-1.73x` swing bounce, `>= 85%` `4.5 dB` staccato pocket damping, `+65..+75c` blue-note onset curls, `-150..-175c` tail fall-offs, `0.16-0.20 s` silent catch-breath pockets) whenever composing or auditing upbeat a cappella, gospel, blues, or jazz-scat vocal arrangements.

## Claims

- [verified] [c-w24e001] Director audition (`crit_eee287e4cc8a`) matched 19/19 synthetic `-34 dBFS` `place_pre_phrase_breaths` timestamps (`0:11.5..2:31.2`) on *Porch Light Still On* v4 to the exact second (`±0.4 s`); removing all 19 synthetic breath swooshes and rebalancing `v4.1` into a `+3.971 dB` (`PAT-030 PASS`) `1.28 s` pre-delayed wooden chamber earned an official Director `PASS` (`crit_f8f3cc29bb77`), and `dogfood-lab/dogfood-vocals#51` (`0433e92`) shipped `PAT035_SAFE_SYNTHETIC_CEILING_DB = -48.0`, `audit_synthetic_breath_swooshes`, `PAT-034` (`FALSIFIED`), and `PAT-035` (`PROVEN`). (via: `task-46548.log`, `task-46556.log`, `patterns.db`, and `dogfood-vocals#51`, 2026-12-19)
- [verified] [c-w24e002] Across 3 Public-Domain unaccompanied a cappella recordings of *Good News, the Chariot's Coming!* (1914 Tuskegee Institute Singers, 1916 Fisk University Jubilee Quartet, 1921 The Southern Four; `513.2 s`) and 3 Public-Domain 1924 jazz/scat recordings (Cliff Edwards *It Had to Be You* & *Fascinating Rhythm*, Marion Harris *It Had to Be You*; `615.8 s`), singers articulated `2.49-3.20` syllables/sec (`0.26-0.34 s` a cappella words vs `1.003 s` *Danny Boy* ballad baseline) with consensus `1.614x` (a cappella) and `1.714x` (1924 jazz/scat) swing bounce ratios, `84.9%` and `91.6%` (`94.0%` peak scat) `>= 4.5 dB` staccato pocket release ratios, `3.26 dB` vs `4.14 dB` (`4.37 dB` peak scat) attack crests, `+65.7c` and `+75.1c` `30-110 ms` upward blue-note scoops, `-175.0c` and `-148.4c` downward fall-offs, and `0.190 s` and `0.160 s` catch-breaths (`PAT-038`-`PAT-041`). (via: `run_acapella_scat_shape_study.py`, `acapella_scat_study_summary.json`, `crit_a8fcb1b29e16`, and `crit_be13327ddeec`, 2026-12-19)
- [verified] [c-w24e003] Merging `dogfood-lab/dogfood-vocals` PRs `#51`-`#52` (`c27ae80`, `192` pytest, `15/15` Node CLI, `4/4` green CI, 46 consecutive first-shot zero-fix Gemini Agent PRs) delivered `audit_synthetic_breath_swooshes`, `profile_acapella_scat_shape`, `dogfood-vocals scat-scan`, `37` bundled patterns, and `8` Public-Domain reference studies (`REF-001`-`REF-008`). (via: `dogfood-vocals` PRs `#51`-`#52` and `task-46645.log`, 2026-12-19)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals — `dogfood-lab/dogfood-vocals` (`MIT`, PRs `#51`-`#52`, `c27ae80`: `audit_synthetic_breath_swooshes`, `profile_acapella_scat_shape`, `scat-scan`, `REF-007`/`REF-008`, `192` pytest, `15/15` Node CLI).
- [primary] https://archive.org/details/loc-jukebox-11028-good-news — Tuskegee Institute Singers (1914, Library of Congress National Jukebox, Public Domain) unaccompanied a cappella *Good News*.
- [primary] https://archive.org/details/loc-jukebox-653180-good-news-the-chariot-s-coming — Fisk University Jubilee Quartet (1916, Library of Congress National Jukebox, Public Domain) unaccompanied a cappella *Good News, the Chariot's Coming*.
- [primary] https://archive.org/details/edison-50885_01_8069 — The Southern Four (1921, UCSB Edison Archive FLAC, Public Domain) unaccompanied a cappella *Good News, Chariot's Comin'!*.
- [primary] https://archive.org/details/78_it-had-to-be-you_cliff-edwards-ukelele-ike-kahn-jones_gbia0277063b — Cliff Edwards ("Ukulele Ike", 1924 Public Domain FLAC) *It Had to Be You* (early improvised jazz scat chorus).
- [primary] https://archive.org/details/78_it-had-to-be-you_marion-harris-phil-ohman-isham-jones-gus-kahn_gbia3004828a — Marion Harris w/ Phil Ohman (1924 Public Domain FLAC) *It Had to Be You*.
- [primary] https://archive.org/details/78_fascinating-rhythm_cliff-edwards-ukelele-ike-gershwin_gbia0341984b — Cliff Edwards ("Ukulele Ike", 1924 Public Domain FLAC) *Fascinating Rhythm* (syncopated effer-scat showcase).
