---
title: "Mathematical jazz improvisation, two-horn/B3/waveguide studio DSP, and 9-character pocket-locked vocal prosody"
description: "Building an 8-session zero-dependency jazz composition & multi-instrument studio DSP lab (@dogfood-lab/dogfood-jazz-sessions v0.2.0), the 9-character MusicalVoiceDirective v1 lane (voice-soundboard v2.5.11), and upstreaming 288-chord / quartal-rootless jazz verification into @mcptoolshop/ai-jam-sessions v2.12.0."
date: 2026-12-14
status: measured
shelf: shipped in @dogfood-lab/dogfood-jazz-sessions v0.2.0, @mcptoolshop/ai-jam-sessions v2.12.0 & voice-soundboard v2.5.11
---

## Why random scale walks, uncalibrated sample banks, and close-miked TTS break the jazz illusion

Composing convincing `4+` minute multi-movement jazz records—spanning modal quartets, New Orleans `12/8` Hammond B3 gospel ballads, Public-Domain holiday jazz reinterpretations, and five-piece Blue Note two-horn quintets—exposes five failure modes across symbolic MIDI generators, open acoustic sample libraries, and neural TTS pipelines:

1. **Chord-by-chord memorylessness and voice-leading jumps:** Sampling chord-scale pitches independently per bar produces wandering melodies (`0` thematic recall), crossed piano or two-horn inner voices, out-of-mode modal leaks (`E Dorian` `C#`/`F#` intruding on `Em7` inside a `D Dorian` *So What* vamp), and unplayable `> 5`-fret guitar stretches.
2. **Grid-locked swing and onset-aligned speech:** Aligning a spoken WAV's sample `0` (`wav_start`) to a musical beat ignores the **perceptual vowel P-center (`35–185 ms`)**, making initial consonant clusters drag behind the ride cymbal while unguarded placement collides with active horn, piano, or upright-bass solo phrases.
3. **Close-mic podcast boom vs. off-mic bandstand chairs and room-blended vintage ribbons:** Instrumentalists calling a chorus across a club stage (`"Take it, Coleman"`, `"Walk that wood, Ray"`) speak **away from the microphone** (`48–56 cm`), whereas billed front-of-stage vocalists singing or murmuring into a vintage RCA 44-BX ribbon (`19.5–22 cm`) still need `5.1–5.4 kHz` ribbon roll-off and `~0.43` `336 m³` wood-room bloom so they live *inside* the room rather than sounding pasted on top.
4. **Displacement-vs-radiation physics in plucked strings & synchronous tonewheel Doppler:** Displacement-weighted ($1/k^{1.5}$) guitar modes sound like square-gated organs rather than bridge-driven ($1/k^{0.76}$) cedar and nylon, while static organ pads lack the asynchronous `0.80 Hz` horn / `0.69 Hz` bass-drum acoustic Doppler of a Dual-Rotor Leslie 122 on *Chorale*.
5. **Silent `C3 = MIDI 60`, sample-rate, and `5.6x` gain traps in open `CC0` horn libraries:** Open orchestral/jazz sample banks mix `C3 = 60` and `C4 = 60` filename conventions, mix `48.0 kHz` and `44.1 kHz` WAVs (`-1.47 st` tuning error if loaded raw), and vary by up to `+15 dB` (`5.6x` RMS) between sustain, vibrato, and staccato recordings of the same instrument.

## What we built and measured

### 1. Eight-session, 5-layer jazz composition & multi-instrument DSP studio (`@dogfood-lab/dogfood-jazz-sessions@0.2.0`)

We built a deterministic, zero-dependency Python 3.12 composition and arrangement engine (`src/jazz_improv/`, bit-exact `mulberry32` parity with `@mcptoolshop/ai-jam-sessions@2.12.0` + 7-track 480 PPQN SMF-1 MIDI export, `60/60` `pytest` checks in `2.09 s`) paired with a 100% offline CPU studio DSP renderer (`src/rhythm_dsp/`, `$0.00` GPU/cloud spend):

- **Layer 1 — $\mathbb{Z}_{12}$ Harmonic Geometry, Minor-Plagal Glides & Two-Horn Frontline (`harmony_viterbi.py`, `quintet_horns.py`):** Crossing-free $L_1$ Viterbi comping across Bill Evans *So What* quartals, 1-semitone Type A/B rootless glides (`Gm9 [Bb3,D4,F4,A4] → C13 [Bb3,D4,E4,A4]`), Crescent City minor-plagal `Bb13 → Bbm6 → Fmaj9` and `Ab13 → Abm6 → Ebmaj9` church glides (`D4 → Db4 → C4` / `C5 → B4 → Bb4` inner-voice sighs), `100%` $\le 4$-fret monotonic 6-string Bossa grips, and crossing-free Two-Horn Blue Note Frontline voicings (`tenor <= trumpet - 3 st` across staccato octave calls, Blue Note 6ths, *So What* 4ths, 3rds, and call-and-response Shout Choruses).
- **Layer 2 — Target-Tone Lookahead, Parker Enclosures, Toussaint Slip-Notes & Schellenberg I-R (`melody_ir.py`, `arrangement.py`):** `97.9%–100.0%` strong-beat consonance and **`0` sustained avoid clashes across all `2,201` primary solo notes**, scale-aware Parker 3-/4-note enclosures, Allen Toussaint & Ellis Marsalis `52 ms` chromatic gospel slip-notes + `18 ms` pinky-rolled upper-sixth bells, and Schellenberg two-factor I-R contour.
- **Layer 3 — Head-Seeded & Public-Domain Carol $O(N)$ Factor Oracle (`factor_oracle.py`, `carols.py`):** Seeding the chord-relative Factor Oracle with either original 16-bar `A/A'` heads (`001`–`004`, `008`) or note-accurate pre-1900 Public-Domain Christmas carol scores (`005` *Veni, Veni, Emmanuel* 15th-c., `006` *God Rest Ye Merry, Gentlemen* 16th-c., `007` *Stille Nacht* 1818) drives `49–108` recognizable motif-recall variations across Solo Choruses 1 & 2.
- **Layers 4 & 5 — Euclidean Claves, Stick/Cross-Stick/Big-Four Drums & KTH Pocket (`rhythm_euclid.py`, `microtiming.py`, `brushed_drums.py`):** Rotated $E(3,8)$ and 3rd-onset rotated $E(5,16)$ `(3,3,4,3,3)` Bossa claves, Crescent City **Big-Four** (`1, 2&, 4`) brush lift, Blue Note hickory maple-rim cross-stick (`GM 37`), coated 14" stick snare (`GM 39`), and swinging ride-bell (`GM 53`), paired with KTH tempo-dependent swing decoupled from `+10` to `+26 ms` soloist layback.

| Session | Title | Ensemble / Form / Tempo / Seed | Runtime (`Bars`) | Strong-Beat Consonance (`Avoids`) | Factor Oracle Recalls (`Solo Notes`) | Studio Master (`Crest` / `Clips`) |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: |
| **`001`** | ***Sodium Rain on Fifth*** | Modal Piano Quartet · D Dorian · `82 BPM` · `19590817` | **`4m 37.4s`** (`92`) | **`100.0%`** (`0`) | `49` (`155` + `43` bass) | `-17.10 LUFS` (`18.08 dB` / **`0`**) |
| **`002`** | ***Fifty-Second Street Checkout*** | Bebop Piano Quartet · F Major · `132 BPM` · `20261214` | **`4m 06.3s`** (`132`) | **`100.0%`** (`0`) | `94` (`415` + `89` bass) | `-16.00 LUFS` (`17.06 dB` / **`0`**) |
| **`003`** | ***Salt Air & Nylon*** | Jobim Grand + Nylon Bossa · A Minor · `108 BPM` · `19610625` | **`4m 06.9s`** (`108`) | **`100.0%`** (`0`) | `82` (`240` + `43` bass) | `-17.38 LUFS` (`18.34 dB` / **`0`**) |
| **`004`** | ***Old Soul, New Orleans*** | Grand + Hammond B3 Chorale + **Otis** · F Maj / D Min · `72 BPM` · `19580218` | **`4m 46.2s`** (`84`) | **`100.0%`** (`0`) | `66` (`159` + `18` bass) | `-17.55 LUFS` (`18.35 dB` / **`0`**) |
| **`005`** | ***O Come, O Come, Emmanuel*** | Holiday Modal + **Celeste** · E Dorian / G Lydian · `88 BPM` · `18511224` | **`4m 46.0s`** (`102`) | **`100.0%`** (`0`) | `95` (`222` + `23` bass) | `-18.00 LUFS` (`18.79 dB` / **`0`**) |
| **`006`** | ***God Rest Ye Merry, Gentlemen*** | Holiday Guaraldi Hard-Bop · F Min / Ab Maj · `136 BPM` · `19651209` | **`4m 34.4s`** (`152`) | **`97.9%`** (`0`) | `104` (`445` + `73` bass) | `-16.63 LUFS` (`17.59 dB` / **`0`**) |
| **`007`** | ***Silent Night*** | Holiday `12/8` B3 Hymn + **Otis** · Eb Maj / C Min · `58 BPM` · `18181224` | **`4m 31.7s`** (`64`) | **`100.0%`** (`0`) | `108` (`193` + `15` bass) | `-19.96 LUFS` (`20.73 dB` / **`0`**) |
| **`008`** | ***Wake Up*** | **2-Horn Blue Note Quintet** (**Marcus** Tpt + **Coleman** Tenor) · G Min · `124 BPM` · `19640410` | **`4m 21.9s`** (`132`) | **`100.0%`** (`0`) | `100` (`372` relay · `187` tpt · `246` sax · `62` bass) | `-16.00 LUFS` (`16.99 dB` / **`0`**) |

### 2. Nine-character `MusicalVoiceDirective` v1 roster (`roster/characters.json` & `voice-soundboard v2.5.11`)

Every spoken or sung cue belongs to a persistent named character in `roster/characters.json` (`9` saved recipes, compilable to `@mcptoolshop/voice-soundboard-core@1.3.0` `MusicalVoiceDirective` v1 payloads via `dogfood-jazz directive <id>`):

- **Default `off_mic_bandstand` ensemble (`42–56 cm`, `160–165 Hz` HPF, `4.35–4.45 kHz` air-absorption LPF, `-12.0` to `-13.5 dB` direct, `0.55–0.68` room send, `0.0 dB` ducking):** **Carbon** (`carbon-keys`, piano `-18°`), **Ray** (`ray-wood`, bass `+18°`), **Clara** (`clara-nylon`, guitar `-16°`), **Keith** (`keith-breath`, root/5th piano breath `-22°`), **Marcus** (`marcus-brass`, frontline trumpet `-14°`), and **Coleman** (`coleman-reed`, frontline tenor sax `+14°`).
- **Deliberate `in_the_mic_lead_vocalist` RCA 44-BX ribbon features (`19.5–22 cm`, `5.1–7.35 kHz` Bessel LPF, `-1.2` to `-2.0 dB` midrange comping ducking):** **Celeste** (`celeste-ribbon`, snowlit modal alto `0°`), **Julian** (`julian-poet`, spoken-word guest `-3°`), and **Otis** (`otis-crescent`, Crescent City soul baritone `-4°`).

### 3. Upstreamed `@mcptoolshop/ai-jam-sessions@2.12.0` extended jazz engine & `voicingStyle: "jazz"`

To close the loop from `dogfood-jazz-sessions` back into `@mcptoolshop/ai-jam-sessions@2.12.0`, we expanded `src/songs/jam.ts`, `src/maker/verify-harmony.ts`, `src/maker/voicer.ts`, `src/analysis/symbols.ts`, and MCP `verify_harmony`:

- **288-chord round-trip vocabulary (`24 canonical qualities × 12 roots`):** Added bass-exact 5-note templates for `13`, `maj7#11`, `7b9`, `7#9`, `7alt`, and `m11` (recognizing 5-voice Bill Evans *So What* quartals `[0, 5, 10, 3, 7]` in root position and improving Debussy *Arabesque No. 1* mm. 10/80 `Aadd9 → F#m11` and Joplin *Peacherine Rag* m. 85 `C#7 → C#7b9` in the Gate-2 regression fixture) plus lead-sheet aliases (`maj7(#11)`, `M7#11`, `Δ7#11`, `7(b9)`, `7(#9)`, `alt`, `min9`, `min11`, `-7`, `-9`, `-11`).
- **Modal keys & `voicingStyle: "jazz"`:** Added all 7 church modes (`ionian..locrian`) to `keyToPitchClasses` and added `matchesJazzCompingVoicing` (`voicingStyle: "jazz"`), deterministically confirming 4+-voice Bill Evans Type A/B rootless guide-tone glides, *So What* / Lydian quartals, and Crescent City minor-plagal church glides while still rejecting bare 3-note triads, missing guide tones, and natural-`11` avoid clashes.

## Eight real-boundary acoustic, sample-calibration & music-theory catches

1. **`C3 = MIDI 60` octave convention across `229` `CC0-1.0` horn WAVs (`horns.py`):** Offline YIN fundamental preflight revealed both `VSCO-2-CE` Trumpet and `VCSL` Tenor Saxophone label middle C as `C3` (`0` outliers `> 35 cents`); assuming `C4 = 60` would have transposed the entire horn frontline `+12 st` sharp.
2. **Mixed `48.0 kHz` / `44.1 kHz` sample rates & YIN `0.0 cent` micro-tuning (`horns.py`):** Single-pass Catmull-Rom `(src_sr / dst_sr) * 2**(shift / 12)` resampling + per-sample YIN `A4 = 440.0 Hz` trim eliminated a `-1.47 st` Tenor Sax pitch drop and brass/reed intonation drift across two-horn 6ths.
3. **`5.6x` (`+15 dB`) raw inter-bank horn gain variance (`horns.py`):** Normalizing active-body RMS to `0.14` across `stac`/`sus`/`vib` banks eliminated jarring volume drops when transitioning from tongued staccato punches into delayed-vibrato sustains while retaining `v1`/`v2`/`v3` velocity timbre.
4. **Fletcher-Rossing bridge driving-force radiation ($1/k^{0.76}$) vs. string displacement ($1/k^{1.5}$) (`nylon_guitar.py`):** Raised Session `003` crest factor from `14.74 dB` to **`18.34 dB`**.
5. **Asynchronous Dual-Rotor Leslie 122 Chorale & AO-28 Hammond B3 foldback (`hammond_b3.py`):** Decoupling upper horn (`0.80 Hz`) and lower wooden drum (`0.69 Hz`) fractional-delay Doppler across an `800 Hz` crossover yielded authentic New Orleans church air on Sessions `004` and `007`.
6. **Room-blended vintage RCA 44-BX ribbon vs. dry close-mic broadcast vocals (`roster/characters.json`):** Giving **Otis** and **Celeste** `19.5–22 cm` ribbon placement with `5.1–5.4 kHz` Bessel roll-off, `-5.5` / `-5.6 dB` direct level, and `0.43–0.44` `336 m³` wood-room send placed lead vocalists *inside* the club rather than in a separate booth.
7. **Colloquial & regional G2P normalization (`vocal_prosody.py`):** Normalizing `"Mm-hmm"` and local Crescent City `"New Orleans" -> "New Orlins"` prevented literal `espeak-ng` spelling and stiff pronunciation.
8. **D Dorian `Em7phryg` modal purity & bare-triad vs. 4-voice rootless disambiguation (`harmony_viterbi.py`, `verify-harmony.ts`):** Requiring `>= 4` pitch classes on rootless jazz voicings in `matchesJazzCompingVoicing` prevents a bare `C` triad (`C-E-G`) from passing as a rootless `Am7` while admitting genuine 4-voice Bill Evans Type A/B grips.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-14-mathematical-jazz-improvisation-and-musical-prosody.md`.
- `dogfood-lab/dogfood-jazz-sessions`: [`v0.2.0`](https://github.com/dogfood-lab/dogfood-jazz-sessions/releases/tag/v0.2.0) (`5ec4b6c`, PRs [`#1`](https://github.com/dogfood-lab/dogfood-jazz-sessions/pull/1)–[`#8`](https://github.com/dogfood-lab/dogfood-jazz-sessions/pull/8), npm OIDC `@dogfood-lab/dogfood-jazz-sessions@0.2.0` shasum `1ea4f6fb5d792e32a5a88eb0f2f05bb765187da6` Rekor `4411129407`, SLSA Rekor `4411129689`, `60/60` `pytest`, Sessions `001`–`008`).
- `mcp-tool-shop-org/ai-jam-sessions`: [`v2.12.0`](https://github.com/mcp-tool-shop-org/ai-jam-sessions/releases/tag/v2.12.0) (`e4bf027f`, PR [`#150`](https://github.com/mcp-tool-shop-org/ai-jam-sessions/pull/150), `288`-chord `voiceChord` round-trip matrix, 7 church modes, and `voicingStyle: "jazz"` `verifyHarmony` mode).
- `mcp-tool-shop-org/mcp-voice-soundboard`: [`v2.5.11`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/releases/tag/v2.5.11) (`c42772c`, PRs [`#58`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/pull/58)–[`#59`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/pull/59), `425/425` tests, npm OIDC `core@1.3.0` Rekor `4404115520` & `mcp@1.4.0` Rekor `4404116650`, PyPI OIDC [`voice-soundboard==2.5.11`](https://pypi.org/project/voice-soundboard/2.5.11/)).
