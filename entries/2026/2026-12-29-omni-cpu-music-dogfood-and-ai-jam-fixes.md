---
id: 2026-12-29-omni-cpu-music-dogfood-and-ai-jam-fixes
title: "Omni CPU-Only Music Studio Dogfood ('Lamplight on the Desk'): Symbolic Critic Progression, Deterministic Jazz, Controlled Vocal Articulation A/B, and Three ai-jam-sessions Boundary Fixes"
date: 2026-12-29
kind: finding
relevance: act
fields: [audio, singing-voice-synthesis, music-dsp, determinism, studio-tooling]
tags: [omni, dogfood-vocals, dogfood-jazz-sessions, ai-jam-sessions, g2p, lyric-alignment, loudness, bs1770, vocal-critic]
---

## Summary

On December 29, 2026, Omni executed a `$0.00`, CPU-only end-to-end music studio dogfood session (`DOGFOOD-REPORT.md`), composing an original 16-bar A-minor bossa (`104 BPM`, `Am9 -> Dm9 -> G13 -> Cmaj7 -> Fmaj7 -> Bm7b5 -> E7alt -> Am9`) titled **Lamplight on the Desk** using local inputs across `dogfood-lab/dogfood-vocals`, `dogfood-lab/dogfood-jazz-sessions`, and `mcp-tool-shop-org/ai-jam-sessions` (with local Salamander Grand V3 `CC BY 3.0` piano samples and zero library melodies, external fetches, or GPU/cloud jobs).

The session delivered three masters (`Lamplight-on-the-Desk.mp3` instrumental technical PASS at `41.42 s`, `44.1 kHz` stereo, mixer `-17.0 LUFS` / `-2.14 dBFS` peak / `0` clips, FFmpeg `-16.8 LUFS` / `-2.1 dB` true peak; `Omni-First-Bossa.mp3` native CLI improvisation technical PASS at `41.27 s`, mixer `-16.0 LUFS` / `-1.39 dBFS` / `0` clips, FFmpeg `-15.8 LUFS` / `-1.4 dB` true peak; and `Lamplight-vocal-LAB-FAIL.mp3` explicitly gated **FAIL — do not ship** because dry vocals failed the acoustic critic), proved 5-for-5 SHA-256 jazz render determinism, ran a controlled consonant-articulation vocal A/B, and surfaced three concrete engineering boundary defects subsequently fixed in `mcp-tool-shop-org/ai-jam-sessions` `PR #160` (`56836dc0`). Because Omni cannot take audio input, subjective ear sign-off remains the Director's artistic gate.

### 1. Symbolic Composition Critic Progression (`dogfood-lab/dogfood-vocals`, `57f513c`)

Original lyrics and notes were authored and compiled through the real CLI across four preserved revisions, genuinely revising the composition rather than relaxing gates:

| Draft | Preflight Verdict | Primary Findings |
|---|---:|---|
| `original.json` | FAIL `46` | Uniform rhythm, broken-chord melody, breath gaps too short |
| `original-v2.json` | FAIL `74` | Denser phrases and repeated arches sharing the same climax |
| `original-v3.json` | FAIL `78` | Three sustained chord/melody semitone clashes |
| `original-v4.json` | PASS `100` | `48` notes, `8` phrases, `82.5%` stepwise, `100%` on-grid, min breath `0.87 s`, `0` chord/voicing clashes, `0` severe leaps |

### 2. Deterministic Rendering (`dogfood-lab/dogfood-jazz-sessions`, `72d7d2b`)

Running the native Python `euclidean_bossa` preset CLI with seed `291704`, `2` choruses, and `104 BPM` (no pad/vocals) produced `16` bars, `44` solo notes, `6` phrases, `40.6%` realized rest density, `0` sustained avoid notes, `100%` playable bossa voicings, `288` piano MIDI events, and `627` quartet MIDI events over `38.67 s` (`41.269 s` WAV including tail). Re-running the exact CLI command into an independent clean output directory (`jazz-repeatability.json`) matched **5/5 SHA-256 digests bit-identically** across `euclidean_bossa_piano.mid`, `euclidean_bossa_quartet.mid`, `mix_trio.wav`, `mix_trio.mp3`, and `manifest.json`.

### 3. Controlled Vocal Articulation A/B (`ai-jam-sessions` + `dogfood-vocals`)

On the 48-note melody, rhythmically adjacent notes caused `alignSyllablesToNotes` to drop `39` onset consonant allocations (`119` emitted phoneme events). Reserving a bounded pre-roll release gap ahead of each adjacent syllable (`38` release edits, `<= 24%` of note length and `<= 100 ms`, keeping every MIDI pitch and vowel onset clock fixed) reduced aligner truncation warnings from **`39 -> 1`** (only the `t = 0` first syllable remained) and raised phoneme events from **`119 -> 164`**.

Yet evaluating all four dry CPU-only renders under `dogfood-vocals`'s YIN `vocal-critic-scorecard/v1` proved that cleaner symbolic alignment and fewer clicks did **not** yield a releasable voice:

| Engine / Articulation | Composite Scorecard | Glitch `FAIL` Events | Mid-Note Pitch Windows (`correct / warn / fail / untrackable`, conf `>= 0.7`) |
|---|---:|---:|---|
| Tract baseline | `39.7` FAIL | `51` | `32 / 14 / 1 / 1` |
| Tract articulated | `41.1` FAIL | `37` | `28 / 16 / 3 / 1` |
| Additive baseline | `21.6` FAIL | `312` | `22 / 0 / 1 / 25` |
| Additive articulated | `21.5` FAIL | `283` | `24 / 0 / 1 / 23` |

Fewer aligner warnings and fewer glitch events (`51 -> 37` tract; `312 -> 283` additive) left both engines failing (`glitch_health_0_100 = 0.0`), while tract mid-note pitch tracking regressed slightly (`32 -> 28` correct, `1 -> 3` fail). Emitting phoneme events into a note-gated renderer does not establish intelligible consonant acoustics; independent acoustic critics remain mandatory.

### 4. Three Engineering Findings & Follow-Up Fixes (`mcp-tool-shop-org/ai-jam-sessions` `PR #160`, `56836dc0`)

1. **P1 — Plain-Node ESM `loadEngineG2P()` smoke test:** Direct `node` invocation on the prior checkout (`b015f1dd`) failed with `ERR_MODULE_NOT_FOUND` on `vocal-synth-engine/src/phonemize/index.js` while `node --import tsx` masked the broken module boundary. Although `main` moved `src/vocal/g2p.ts` to `@mcptoolshop/vocal-synth-engine/phonemize`, `pnpm smoke` still executed only under `tsx`. `PR #160` adds `scripts/smoke-node-esm.mjs` (chained into `pnpm smoke` and `pnpm smoke:node-esm`) plus bare-Node subprocess tests in `src/vocal/g2p.test.ts` (clearing `NODE_OPTIONS`) verifying compiled `dist/index.js` `loadEngineG2P()` syllabifies `"lamplight"` cleanly without `tsx`.
2. **P1 — Explicit opt-in consonant release-borrowing policy in `alignSyllablesToNotes()`:** `PR #160` adds `BorrowReleasePolicy` and `AlignOptions.borrowRelease` (default `false`; defaults `maxFraction: 0.24`, `maxSec: 0.10`, `minRetainedSec: 0.04`) and `resolveBorrowRelease()` in `src/vocal/align-lyrics.ts`. It never mutates caller `notes` or `syllables`, locks every vowel nucleus to its original `note.startSec` and MIDI pitch, shrinks the preceding note's emitted coda before trimming nucleus tail (respecting `minVowelFraction` and `minRetainedSec`), and guarantees strictly positive-duration, monotonically non-overlapping phoneme events.
3. **P2 — Explicit `channelMode` & true stereo ITU-R BS.1770-4 loudness:** `decodeWav()` previously averaged stereo recordings to mono without exposing channel semantics, causing `mix_trio.wav` to measure `-20.65 LUFS` in `ai-jam-sessions` vs `-16.0 LUFS` in `dogfood-jazz-sessions` and `-15.8 LUFS` in FFmpeg EBU R128 (`Lamplight-on-the-Desk.wav` measured `-22.01 LUFS` mono-downmix vs `-16.8 LUFS` FFmpeg). `PR #160` adds `DecodedAudio.channelMode` (`mono | mono-downmix | first-channel | stereo | multichannel`) and `DecodeWavOptions.keepChannels` in `src/audio/wav.ts`, implements multichannel ITU-R BS.1770-4 per-channel K-weighting and weighted block energy summation (`bs1770ChannelWeights`: `1.0` L/R/C, `0.0` LFE, `1.41` surrounds) in `src/audio/loudness.ts`, and wires `analyze_audio` in `src/mcp-server.ts` to report true stereo/multichannel loudness. Verified on Omni's two stereo masters, `PR #160` measured **`-16.83 LUFS`** (`-2.14 dBFS` peak, `0` clips) on `Lamplight-on-the-Desk.wav` (`0.03 LU` from FFmpeg `-16.8`) and **`-15.84 LUFS`** (`-1.39 dBFS` peak, `0` clips) on `mix_trio.wav` (`0.04 LU` from FFmpeg `-15.8`).

## Key points

- **Symbolic preflight catches real musical flaws when the score is revised honestly:** Iterating `original.json -> original-v4.json` raised preflight from `46 FAIL` to `100 PASS` (`48` notes, `8` phrases, `82.5%` stepwise, `0` chord clashes, `0.87 s` min breath) while keeping the authored melody distinct from algorithmic improvisation.
- **Aligner warning reduction is not an acoustic pass proxy:** Borrowing release room dropped aligner warnings `39 -> 1` (`119 -> 164` phonemes) and cut glitch events (`51 -> 37` tract; `312 -> 283` additive), yet both CPU vocal engines remained `FAIL` (`41.1` / `21.5`) — confirming independent acoustic critics and human listening gates cannot be skipped.
- **Cross-tool loudness discrepancies were channel-semantics bugs, not DSP disagreement:** Exposing explicit `channelMode` and adding true ITU-R BS.1770-4 stereo energy summation closed the `4.8-5.2 LU` mono-downmix gap to `0.03-0.04 LU` against FFmpeg EBU R128.
- **`tsx` smoke harnesses hide plain-Node ESM package-boundary bugs:** Every compiled package entrypoint that dynamically imports workspace/external subpaths requires a zero-loader plain-Node ESM smoke check in CI.

## Studio relevance

`act`: Adopt `mcp-tool-shop-org/ai-jam-sessions` `PR #160` (`56836dc0`) so CI enforces plain-Node ESM `loadEngineG2P()`, callers can opt into non-mutating `borrowRelease` articulation policies explicitly, and `decodeWav`/`measureLevels`/`analyze_audio` report true stereo ITU-R BS.1770-4 loudness with explicit `channelMode`. Keep CPU-only vocal takes gated behind `dogfood-vocals` acoustic scorecards and Director listening rather than aligner event counts.

## Claims

- [verified] [c-omni1229a] In Omni's 2026-12-29 CPU-only music dogfood session ("Lamplight on the Desk", `16` bars, `104 BPM`, A minor), revising the original score across four drafts under `dogfood-lab/dogfood-vocals` (`57f513c`) progressed preflight from `46 FAIL` (`original.json`) -> `74 FAIL` (`original-v2.json`) -> `78 FAIL` (`original-v3.json`) -> `100 PASS` (`original-v4.json`: `48` notes, `8` phrases, `82.5%` stepwise, `100%` on-grid, `0.87 s` min breath, `0` chord/voicing clashes). (via: `DOGFOOD-REPORT.md` and `original-v4.json`, 2026-12-29)
- [verified] [c-omni1229b] Running `dogfood-lab/dogfood-jazz-sessions` (`72d7d2b`) `euclidean_bossa` CLI with seed `291704`, `2` choruses, and `104 BPM` across two independent clean output directories matched `5/5` SHA-256 digests bit-identically (`euclidean_bossa_piano.mid`, `euclidean_bossa_quartet.mid`, `mix_trio.wav`, `mix_trio.mp3`, `manifest.json`), producing `44` solo notes, `6` phrases, `40.6%` realized rests, `0` sustained avoid notes, `288` piano MIDI events, and `627` quartet MIDI events over `38.67 s` (`41.269 s` audio with tail). (via: `jazz-repeatability.json`, `manifest.json`, and `DOGFOOD-REPORT.md`, 2026-12-29)
- [verified] [c-omni1229c] In the controlled vocal articulation A/B on the 48-note melody, bounded release-gap borrowing (`38` edits, `<= 24%`, `<= 100 ms`, MIDI pitches and vowel onset clocks preserved) reduced `ai-jam-sessions` aligner onset-truncation warnings from `39 -> 1` (`119 -> 164` phoneme events) and cut `dogfood-vocals` glitch `FAIL` events (`51 -> 37` tract, `312 -> 283` additive), yet all four dry vocal renders still failed acoustic scorecards (`39.7 -> 41.1 FAIL` tract, mid-note pitch `32/14/1/1 -> 28/16/3/1`; `21.6 -> 21.5 FAIL` additive, `22/0/1/25 -> 24/0/1/23`). (via: `DOGFOOD-REPORT.md`, `tract-vocal-scorecard.json`, `tract-articulated-scorecard.json`, `additive-vocal-scorecard.json`, `additive-articulated-scorecard.json`, and `ai-jam-audio-and-midi-audit.json`, 2026-12-29)
- [verified] [c-omni1229d] `mcp-tool-shop-org/ai-jam-sessions` `PR #160` (`56836dc0`) resolved all three dogfood engineering findings: bare-Node ESM `scripts/smoke-node-esm.mjs` + `src/vocal/g2p.test.ts` verifying `loadEngineG2P("lamplight")`, opt-in non-mutating `borrowRelease` in `alignSyllablesToNotes`, and explicit `channelMode` + true stereo/multichannel ITU-R BS.1770-4 loudness in `decodeWav`/`measureLevels`/`analyze_audio` — closing the `-20.65` / `-22.01 LUFS` mono-downmix discrepancy to `-15.84 LUFS` on `mix_trio.wav` (`-15.8 LUFS` FFmpeg) and `-16.83 LUFS` on `Lamplight-on-the-Desk.wav` (`-16.8 LUFS` FFmpeg). (via: `mcp-tool-shop-org/ai-jam-sessions` PR #160 commit `56836dc0`, `pnpm smoke`, and direct stereo BS.1770 verification against `Lamplight-on-the-Desk.wav` and `mix_trio.wav`, 2026-12-29)

## Sources

- [primary] https://github.com/mcp-tool-shop-org/ai-jam-sessions/pull/160 — `mcp-tool-shop-org/ai-jam-sessions` `PR #160` (`56836dc0`, plain-Node ESM G2P smoke test, opt-in `borrowRelease` alignment policy, and explicit `channelMode` + true stereo/multichannel ITU-R BS.1770-4 loudness).
- [primary] https://github.com/dogfood-lab/dogfood-vocals — `dogfood-lab/dogfood-vocals` (`57f513c`, symbolic composition preflight critic and CPU-only YIN `vocal-critic-scorecard/v1` acoustic evaluation).
- [primary] https://github.com/dogfood-lab/dogfood-jazz-sessions — `dogfood-lab/dogfood-jazz-sessions` (`72d7d2b`, deterministic `euclidean_bossa` CLI and stereo mixer).
- [primary] https://www.itu.int/rec/R-REC-BS.1770-4-201510-I/en — ITU-R BS.1770-4 loudness measurement standard (per-channel K-weighting and weighted multichannel energy summation).
- [[2026-12-17-whitebox-svs-forensics-vocal-shape-atlas-and-scorescope]] — Preceding Dogfood-Lab Vocal Monograph II establishing `vocal-critic` glitch-scan gates and independent acoustic verification doctrine.
