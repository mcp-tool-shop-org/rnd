---
id: 2026-12-18-wave20-reference-shape-studies-and-whitebox-coda-forensics
title: "Multi-Recording Public-Domain Reference Shape Studies, White-Box Codec-Frame Coda Forensics, and Zero-Clash Original Song Preflight (Vocology Wave 20)"
date: 2026-12-18
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, psychoacoustics, vocal-pedagogy, scientific-instrumentation]
tags: [vocology, sembridge, vocal-critic, pattern-db, reference-studies, dogfood-vocals, coda-forensics, accompaniment, harmony-preflight]
---

## Summary

Across **Vocology Wave 20** (`dogfood-lab/dogfood-vocals` PRs `#26`-`#33`, `v4.6` full 4-verse studio master, and Original Song #1 *"Porch Light Still On"*), we closed the full empirical vocal craft flywheel (`Original Song -> Matched Blind-AI + Director Critique -> Multi-Recording Public-Domain Reference Study -> SQLite FTS5 Pattern Knowledge DB`) at `$0.00` cloud GPU spend, uncovering five high-leverage white-box SVS and accompaniment laws.

### Key Empirical Findings

1. **Multi-Recording Public-Domain Reference Shape Studies (`REF-001`, `REF-004`, `REF-006`; 9 Human Recordings, 1909-2020s):**
   - Running shipped `dogfood-vocals studies analyze` (`8287102`, adaptive shortest-gap phrase clustering + note-plateau-relative pitch MAE/scoop) across 9 commercial-safe Public Domain and CC BY-SA recordings imported `12` empirical `CANDIDATE` patterns into live SQLite FTS5 `patterns.db` (`31` total patterns: `14 PROVEN`, `5 FALSIFIED`, `12 CANDIDATE`):
     - **`REF-001` (*Amazing Grace*, 4 recordings: 1922 Original Sacred Harp Choir, HWW Choral, USAF Reserve Band Southern Aire, USAF Band Jazz Vocal):** Progressive vibrato expanded `13.2c -> 11.6c -> 43.7c -> 51.0c` (`2.01x` P4 delayed bloom), dynamic swell climbed `5.8 -> 6.9 -> 8.2 -> 8.5 dB` (`PASS`, agreement `0.58`), rubato decelerated `0.62x -> 0.83x -> 1.16x -> 1.14x`, and within-note pitch MAE measured `7.6c-25.5c`.
     - **`REF-004` (*Shenandoah*, 3 recordings: 1939 LOC AFC `ihas.200031132`, LOC Song of America `ihas.200031139`, USAF Singing Sergeants):** Pure straight-tone opening bloomed `0.0c -> 0.0c -> 15.4c -> 42.2c` (`PASS`, agreement `0.61`), peaking in dynamic swell at Phrase 3 (`12.1 dB`), with within-note MAE `7.2c-24.9c`.
     - **`REF-006` (*Swing Low, Sweet Chariot*, 2 recordings: 1909 Fisk Jubilee Singers, USAF Academy Band Wild Blue Country):** Exhibited an inverted call-and-response contour (`18.0c -> 7.9c -> 0.0c -> 9.3c`, `8.0 -> 6.8 dB`, `1.52x` opening refrain stretch, `-4.8c` to `-9.7c` gospel onset scoops; `3/4` consensus gates `PASS`: vibrato `0.76`, dynamics `0.55`, breath placement `0.50`).
   - **Real-Audio Signal-Processing Validation:** Initial dogfooding on real multi-note audio exposed two metric traps missed by synthetic sine tests: exact-count gap matching (`len(spans) == n_phrases`) flattened rubato to `1.00x`, and whole-phrase median F0 mistook melodic octaves for `400-882c` MAE. Adaptive shortest-gap span merging and `> 80c`-jump note-plateau segmentation resolved both (`PR #32`).

2. **`v4.6` Full 4-Verse Studio Master (`3.4/10 -> 6.2/10`) & Exact Code Root-Cause Isolation:**
   - Applying `PAT-015`..`PAT-019` on `v46_sirwill_full4v_pass` (`SirWillPerkins`, `A Major`, `179.38s`) yielded `MixPQ = 7.943 / CE = 7.47`, `15/16` phrases at `0.0%` Whisper WER (`1.25%` mean), and `8.1c` mean cadence-hold MAE (`v1_p2` *"me"* dropped from `25.2c` to `8.4c`).
   - Fresh-session blind `Gemini 4 Carbon` ear audit (`crit_de49a5f29f78`, `6.2/10`) rated sustained cadence pitch `CLEAN / EXCELLENT` across every `E4` and `A3` resolution and confirmed *"snares"* and *"fear"* fixed, while exposing three exact code-level defects:
     - **Deep-Floor Coda Preservation (`-54 dB + 260 ms`):** `condition_clean_phrase_clip()` trimmed trailing audio at `-43 dB + 80 ms` and faded the final `45 ms`, slicing off quiet post-closure voiced stop bursts (`/d/` in *"found"*, *"relieved"*, *"believed"*) and soft fricative tails (`/z/` in *"years"*, *"praise"*) before coda-safe release tapering ran. Lowering the tail bound to `-54 dB + 260 ms` with an `18 ms` extreme-edge click guard preserves final stops and fricatives.
     - **SemBridge Codec-Frame Micro-Rest Threshold (`>= 130 ms`):** A `55 ms` `<SP>` token between *"grace"* and *"appear"* fell below a single SemBridge `80 ms` (`12.5 Hz`) codec patch and still liaised (`"gray-suh-pear"`). Raising `insert_sibilant_vowel_micro_rests` default to `0.130s` (`1.6` patches) guarantees physical glottal separation.
     - **Zero-Turnaround Final Cadence & Woody Bass Mid-Articulation:** `accompaniment.py` fired a 3-note cadence answer fill after the final solo phrase (`2:56.8`), cueing a phantom Verse 5 before fade-out; meanwhile `<= 650 Hz` thumb LPF reduced upright bass presence. Skipping final-phrase fills, sustaining the final tonic chord into `tail_sec`, widening V1->V4 pyramid velocity scaling (`0.74 -> 0.94 -> 1.14 -> 1.24`), raising default `bass_gain_db` to `4.0`, and adding `+2.2 dB @ 420 Hz` wood-fingerboard EQ fixed all three (`PR #33`).

3. **Zero-Clash Harmony & Bar-Aligned Preflight Gate on Original Song #1 (`PAT-020`):**
   - Director ear review of the `$0` acoustic guide preview for Original Song #1 (*"Porch Light Still On"*, `A Major`, `3/4`, `76 BPM`) immediately flagged out-of-tune notes; running `vocal-critic preflight` confirmed `FAIL 16.0/100` caused by `+1.0`-beat phrase shifts (`9` sustained minor-2nd clashes such as `A3` over `E/G#`), close-position `Dmaj7 [54, 57, 61, 62]` semitone clusters (`16` voicing rubs), and `4` `+8st` wide leaps.
   - Aligning phrases strictly to bar downbeats (`0/12/24/36`), opening voicings (`D [50, 54, 57]`, V3 climax `[50, 54, 57, 64]`), tightening `"the porch"` to `A3->D4` (`+5st`), and embedding zero-NumPy `audit_score_preflight` directly inside `dogfood_vocals.originals.compile_original_song_score()` (`PR #33`) eliminated all clashes (`0` chord clashes, `0` voicing clashes, `0` wide leaps, `100.0%` on-grid, `90.0/100` preflight) at `$0.00` GPU cost before synthesis.

## Key points

- **Genre-Dependent Empirical Vocal Shapes:** Multi-version Public Domain studies proved that lyrical hymns (*Amazing Grace*, *Shenandoah*) use progressive straight-to-vibrato bloom (`0-13c -> 42-51c`) and cadence deceleration (`1.14x`), whereas call-and-response spirituals (*Swing Low, Sweet Chariot*) invert the arc with an expansive opening refrain (`1.52x`, `18.0c`) and `-4.8c` to `-9.7c` gospel onset scoops.
- **Codec Patch Quantization Governs Micro-Rests:** SVS pause tokens shorter than `1.5x` the model's acoustic codec patch duration (`80 ms` in SemBridge -> `>= 130 ms` pause) smear across adjacent phonemes.
- **`$0` Acoustic Guide Audition + Automatic Harmony Preflight Saves GPU Hours:** Catching off-grid offsets and close-position semitone voicing rubs on `$0` Salamander Grand + upright bass guide previews prevents burning RTX 5090 compute on harmonically flawed scores (`PAT-020`).

## Studio relevance

`act`: Always compile original songs through `dogfood-vocals originals compile` (`PAT-020` zero-NumPy `harmony_preflight` gate requiring `0` severe chord clashes, `0` voicing rubs, and `100%` bar-aligned starts), audition the `$0` acoustic guide preview before launching GPU synthesis, enforce `-54 dB + 260 ms` tail preservation and `>= 130 ms` sibilant-vowel micro-rests during SemBridge inference, and run `dogfood-vocals studies analyze` on 2-4 commercial-safe Public Domain recordings whenever targeting a new vocal genre.

## Claims

- [verified] [c-w20e001] Running `dogfood-vocals studies analyze` (`8287102`, PR `#32`) across 9 verified Public Domain / CC BY-SA vocal recordings imported 12 consensus `CANDIDATE` patterns into SQLite FTS5 `patterns.db`: `REF-001` (*Amazing Grace*, 4 recs) showed progressive vibrato `13.2c -> 11.6c -> 43.7c -> 51.0c` (`2.01x` P4 bloom), dynamic swell `5.8 -> 8.5 dB` (`PASS`, agr `0.58`), rubato `0.62x -> 1.16x -> 1.14x`, and within-note MAE `7.6c-25.5c`; `REF-004` (*Shenandoah*, 3 recs) showed `0.0c -> 0.0c -> 15.4c -> 42.2c` vibrato (`PASS`, agr `0.61`) and `7.2c-24.9c` MAE; `REF-006` (*Swing Low, Sweet Chariot*, 2 recs) showed call-and-response `18.0c -> 7.9c -> 0.0c -> 9.3c` vibrato (`PASS`, agr `0.76`), `8.0 -> 6.8 dB` swell (`PASS`), and `-4.8c` to `-9.7c` onset scoops. (via: `REF-001`, `REF-004`, `REF-006` `comparison_report.md` and `E:/AI/rnd-local/bridge/patterns.db`, 2026-12-18)
- [verified] [c-w20e002] On full 4-verse `v46_sirwill_full4v_pass` (`179.38s`, `MixPQ = 7.943 / CE = 7.47`, `15/16` phrases `0.0%` WER, `8.1c` mean cadence-hold MAE with `v1_p2` *"me"* improved from `25.2c` to `8.4c`), fresh-session blind `Gemini 4 Carbon` ear audit (`crit_de49a5f29f78`) raised commercial readiness from `3.4/10` to `6.2/10`, rated cadence pitch `CLEAN / EXCELLENT` across all `E4`/`A3` holds, and isolated three code root causes: `-43 dB + 80 ms + 45 ms fade` coda truncation in `condition_clean_phrase_clip()`, sub-patch `55 ms < 80 ms` `<SP>` liaison on *"grace appear"*, and a post-final-phrase turnaround fill at `2:56.8` in `accompaniment.py`. (via: AI Studio session `1B6uw6yxKt4K1h0SDNGRYd9hYqPuveXpp` and `v46_summary.json`, 2026-12-18)
- [verified] [c-w20e003] Auditing Original Song #1 (*"Porch Light Still On"*) v1 against `vocal-critic preflight` corroborated Director ear feedback (`FAIL 16.0/100`: `9` sustained minor-2nd chord clashes from `+1.0`-beat phrase offset, `16` close-position `Dmaj7 [54,57,61,62]` semitone clusters, and `4` `+8st` wide leaps); realigning phrases to bar beats `0/12/24/36`, opening voicings, tightening the refrain leap to `+5st`, and embedding zero-NumPy `harmony_preflight` in `originals.py` (`PAT-020`, `PR #33`) eliminated all clashes (`0` chord clashes, `0` voicing clashes, `0` wide leaps, `100.0%` on-grid, `90.0/100` preflight) at `$0` GPU cost. (via: `build_original_01_porch_light.py`, `porch_light_still_on.score.json`, and `dogfood-vocals` PR `#33`, 2026-12-18)

## Sources

- [primary] https://github.com/dogfood-lab/dogfood-vocals — `dogfood-lab/dogfood-vocals` (`MIT`, PRs `#26`-`#33`: `PAT-015`-`PAT-020`, `originals.py`, `study_runner.py`, Node ESM SDK `src/index.mjs`, adaptive phrase clustering, zero-NumPy `preflight.py`, studio pyramid & woody bass upgrades).
- [primary] https://aistudio.google.com/prompts/1B6uw6yxKt4K1h0SDNGRYd9hYqPuveXpp — Fresh-session blind Google AI Studio (`Gemini 4 Carbon`) ear audit of `v46_sirwill_full4v_pass` (`6.2/10`, `2026-12-18`).
- [primary] https://commons.wikimedia.org/wiki/File:Shenandoah.ogg — U.S. Air Force Singing Sergeants *Shenandoah* (`Public Domain`, U.S. Federal Government work).
- [primary] https://www.loc.gov/item/ihas.200031132/ — Library of Congress American Folklife Center 1939 *Shenandoah* field recording (`Public Domain`).
- [primary] https://commons.wikimedia.org/wiki/File:Swing_Low,_Sweet_Chariot_-_Fisk_Jubilee_Singers_(1909).mp3 — Fisk Jubilee Singers 1909 *Swing Low, Sweet Chariot* (`Public Domain`).
- [primary] https://commons.wikimedia.org/wiki/File:Amazing_grace_1922.ogg — Original Sacred Harp Choir 1922 *Amazing Grace* (`Public Domain`).
