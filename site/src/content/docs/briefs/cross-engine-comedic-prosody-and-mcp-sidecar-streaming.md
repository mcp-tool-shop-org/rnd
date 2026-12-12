---
title: "Cross-engine comedic prosody, -18 LUFS stem mastering, and 513 ms CPU Time-To-First-Audio via MCP sidecar streaming"
description: "Why VITS and Kokoro inverted comedic pacing out of the box, why Mandarin irony cannot use English F0 lowering, and how direct 2-chunk MCP sidecar pipelining cut spoken comedy latency by 72.7% on pure CPU."
date: 2026-12-12
status: measured
shelf: shipped in voice-soundboard v1.2.0 / v2.5.9 & sensor-humor v1.6.0
---

## The problem: good jokes delivered with inverted timing

When an LLM comedy sidekick (`@mcptoolshop/sensor-humor`) hands a line to a local neural TTS engine (`@mcptoolshop/voice-soundboard-mcp`), text quality is only half the joke. Timing, pitch restraint, speaker distinctiveness, loudness consistency, and conversational latency decide whether the line actually lands.

Auditing both repositories side by side surfaced five concrete acoustic and architectural mismatches:

1. **Inverted tempo polarity across engines:** Piper ONNX (VITS) parameterizes duration via `length_scale` (`> 1.0` stretches phonemes *slower*), whereas Kokoro-82M parameterizes `speed` (`> 1.0` speaks *faster*). Passing a deadpan `cynic` `length_scale` directly or dropping prosody envelopes turned dry slow-burns into rushed chatter and dragged manic `chaotic` escalations.
2. **Speaker collisions and stale voice IDs:** Two pairs of characters shared identical Piper checkpoints (`dry` and `cynic` both used `en_GB-alan-medium`; `chaotic` and `zoomer` both used `en_US-lessac-high`), `VOICES` missed six clean Kokoro v1.0 checkpoints (`af_alloy`, `af_nova`, `af_river`, `am_echo`, `bf_lily`, `bm_daniel`), and listed `jf_nezuko` instead of `voices-v1.0.bin`'s actual checkpoint key `jf_nezumi`.
3. **Cross-linguistic pitch blindness:** English sarcasm and deadpan reliably lower mean fundamental frequency (`-1.5` to `-2.5` semitones) and compress F0 variance. Applying that same blind negative F0 shift to a tonal language like Mandarin (`zf_*` / `zm_*`) warps lexical tones.
4. **8 dB vocal stem swings beneath procedural SFX:** Stitching `-14 dBFS` procedural `[ding]`, `[pop]`, or `[tada]` cues onto unnormalized neural speech stems made sound effects drown out quiet `cynic` voices or vanish behind loud `zoomer` lines.
5. **The `~850 ms` host-LLM relay tax:** In a standard 2-server MCP setup (`Pattern A`), `sensor-humor` returns JSON to the host LLM, which spends `~850 ms` decoding tokens and emitting a second `voice_speak` tool call before synthesis even begins—pushing CPU Time-To-First-Audio (TTFA) close to `1.9 seconds`.

## What we built and measured

### 1. Zero-collision 6-character voice matrix & `-18.0 LUFS` stem mastering

We introduced a zero-dependency contract (`ComedicVoiceDirective` v2, `schemaVersion: "comedic-voice-directive/v2"`) in `@mcptoolshop/voice-soundboard-core@1.2.0` carrying reciprocal VITS ↔ Kokoro rate conversion (`speed = clamp(round3(1 / lengthScale), 0.5, 2.0)`), setup → punchline rate envelopes, VITS liquid-consonant clarity bounds (`noise_scale ∈ [0.35, 0.78]`, `noise_w ∈ [0.40, 0.90]`), tonal-language adaptation (`adaptProsodyForLanguage`, neutralizing mean-F0 shifts to `0 st` on `zh` while preserving pause/contour contrast), and a pure-TypeScript ITU-R BS.1770-4 K-weighted `-18.0 LUFS` (`-1.0 dBFS` peak ceiling) WAV normalizer.

Synthesizing the canonical two-clause line `"The deployment passed every check, naturally production is down."` end-to-end across all 6 characters on 24 kHz CPU Kokoro v1.0 ONNX (`kokoro-onnx 0.6.1`, `$0.00` GPU spend) produced `6/6` distinct voices, strictly monotonic speaking rates, and uniform broadcast loudness:

| Character | Piper ONNX Voice | Kokoro v1.0 Voice | Live VITS `length_scale` | Live Kokoro `speed` (`setup → punch`) | Synthesized Duration | Integrated Loudness | Sample Peak |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| **`cynic`** | `en_US-norman-medium` | `am_michael` | `1.24` | `0.806x` (`0.90 → 0.84`) | `6,390 ms` | `-18.95 LUFS` | **`-1.00 dBFS`** *(ceiling)* |
| **`dry`** | `en_GB-alan-medium` | `bm_george` | `1.18` | `0.847x` (`0.94 → 0.88`) | `6,796 ms` | **`-17.88 LUFS`** | `-1.95 dBFS` |
| **`roast`** | `en_US-ryan-high` | `am_fenrir` | `0.96` | `1.042x` (`1.02 → 0.92`) | `4,009 ms` | `-18.56 LUFS` | **`-1.00 dBFS`** *(ceiling)* |
| **`cheeky`** | `en_GB-cori-high` | `bf_emma` *(Grade B-)* | `0.95` | `1.053x` (`1.05 → 0.96`) | `3,974 ms` | **`-18.09 LUFS`** | `-2.33 dBFS` |
| **`zoomer`** | `en_US-kristin-medium` | `af_heart` *(Grade A)* | `0.82` | `1.220x` (`1.22 → 1.08`) | `3,475 ms` | `-18.81 LUFS` | **`-1.00 dBFS`** *(ceiling)* |
| **`chaotic`** | `en_US-lessac-high` | `af_bella` *(Grade A-)* | `0.80` | `1.250x` (`1.18 → 1.28`) | `2,723 ms` | **`-17.89 LUFS`** | `-3.06 dBFS` |

Notice the real broadcast acoustics in the right two columns: voices with moderate crest factor (`dry`, `cheeky`, `chaotic`) land within `0.12 LU` of `-18.00 LUFS`, while high-crest-factor voices (`cynic`, `roast`, `zoomer`, sharp plosive transients `> 17.5 dB` above RMS) ride the exact **`-1.00 dBFS`** true-peak limiter ceiling so positive gain never clips a consonant.

### 2. Cutting CPU Time-To-First-Audio from `1,879 ms` to `513 ms` (`-72.7%`)

To bypass the host-LLM relay turn without coupling `sensor-humor` to Python or ONNX binaries, `src/voice/sidecar-bridge.ts` streams validated `ComedicVoiceDirective` v2 payloads directly over loopback MCP Streamable HTTP (`SENSOR_HUMOR_SOUNDBOARD_URL=http://127.0.0.1:11435/mcp`) and splits multi-clause lines at their primary syntactic pivot (`;`, `—`, `.`, or `,` inside the `32%–84%` turn window):

| Delivery Architecture (`111`-char `the-tell` utterance, CPU Kokoro v1.0 ONNX) | Median TTFA | 3 Warm Trials (`ms`) | Total Wall (`ms`) | TTFA Delta vs Pattern A |
| :--- | ---: | :---: | ---: | ---: |
| **Pattern A:** 2-turn Host-LLM MCP relay (`+850 ms` LLM tool-dispatch hop) | `1,879 ms` | — | `1,879 ms` | Baseline |
| **Pattern B:** Direct localhost MCP sidecar (`1-chunk` full utterance) | `1,029 ms` | `1029, 1230, 999` | `1,029 ms` | **`-45.2%`** |
| **Pattern C:** Direct localhost MCP sidecar (`2-chunk` setup → punchline streaming) | **`513 ms`** | **`518, 500, 513`** | `1,009 ms` | **`-72.7%`** *(`-50.1%` vs 1-chunk)* |

Because chunk 1 (the setup clause, `~2.1 s` of spoken audio) arrives on disk in **`513 ms`**, audio playback starts well inside the `< 900 ms` interactive floor while chunk 2 (the pre-punchline `<break>` + rate-shifted punchline) finishes synthesizing `~496 ms` later—more than `1.5 seconds` before chunk 1 finishes playing. Meanwhile, covert `sidekick_react.subtext` routes directly to `voice_inner_monologue` when `--ambient` is enabled.

## Four real-boundary catches unit mocks missed

Running the live multi-process chain (`sensor-humor` → Streamable HTTP `/mcp` → `voice-soundboard-mcp` → NDJSON stdio → Python `kokoro-onnx`) caught four genuine bugs before release:

1. **`{emotion}` spans inside `<speak>` hijacked SSML-lite parsing:** Our first draft of `ssml-compiler.ts` wrapped `<speak>` bodies in `{deadpan}...{/deadpan}`. In `voiceSpeak.ts`, `hasEmotionTags()` runs *before* `parseSsmlLite()`—so `{deadpan}` routed the request into `runEmotionPlan`, overwriting all 6 character voices with `EMOTION_MAP` defaults (`voiceUsed: "emotion-mapped"`) and feeding literal `<speak>` / `<break>` XML tags into TTS! Keeping `<speak>` pure SSML-lite immediately restored `6/6` distinct character voices and silent-PCM `<break>` execution.
2. **`Promise.all` HTTP dispatch race against a single-stdin Python bridge:** Initially, `sidecar-bridge.ts` fired `chunk 1` and `chunk 2` via `Promise.all([chunk1, chunk2])`. Over loopback TCP, `chunk 2`'s HTTP POST occasionally reached `soundboard_bridge`'s single `for line in sys.stdin:` loop first, yielding `[999, 1007, 510] ms` TTFA! Sequencing `chunk 1` ahead of `chunk 2` locked TTFA to **`[518, 500, 513] ms`** with identical `1,009 ms` total wall time and zero `--max-concurrent=2` requirement.
3. **News-anchor affect restraint slowing `chaotic` below `zoomer`:** `chaotic.json` marks high `affect` suppression ("reporting controlled derailment as settled fact"). A generic `suppressedAffect >= 0.7` irony-drag rule added `+0.03` to `chaotic`'s `length_scale`, nudging `chaotic` (`1.205x`) slightly slower than `zoomer` (`1.220x`). Scoping duration drag strictly to `dry`/`cynic` preserved `chaotic`'s pitch restraint while restoring strict monotonic speed ordering (`0.806x` → `1.250x`).
4. **Child-process env stripping, W3C `%` rates & registry tombstones:** `pythonBackend.ts` previously stripped `VOICE_SOUNDBOARD_DISABLE_AUTO_PIP` and `VOICE_SOUNDBOARD_DISABLE_AUTO_DOWNLOAD` from its child `env` whitelist (now forwarded alongside PID-atomic `.part` model downloads); `parseProsodyRate("91%")` previously used `parseFloat("91%") -> 91 -> 2.0x` instead of `0.91x`; and `npm.yml` now queries `npm view <pkg> time --json` to detect historically unpublished version tombstones (`1.1.0`/`1.1.1` on npm, `2.6.0` on PyPI) before packing.

## Security & seawalls

- **Markup injection neutralization:** Untrusted caller and LLM strings pass through `escapeVoiceMarkup()` (`<`, `>`, `&` XML-escaped; `{`, `}`, `[`, `]` mapped to `(`, `)` with optional single-line collapse), blocking `<break time="99999ms"/>` DoS (`10,000 ms` cumulative break cap), `{manic}` voice hijacking, `[boing]` SFX injection, and `\nSpeaker:` dialogue spoofing.
- **Transport & persistence parity:** `voice-soundboard-mcp` HTTP mode now defaults to `127.0.0.1`, enforces a DNS-rebinding `Host` guard + explicit `VOICE_SOUNDBOARD_ALLOWED_ORIGINS` CORS allowlist + timing-safe Bearer auth, and requires `https://` whenever `VOICE_SOUNDBOARD_TTS_TOKEN` or `SENSOR_HUMOR_SOUNDBOARD_TOKEN` targets an off-loopback host. `sensor-humor` scrubs persisted `~/.sensor-humor/session.json` snapshots via `redactSensitive` + Bearer/JWT patterns and enforces a sliding-window `SENSOR_HUMOR_MAX_CALLS_PER_MIN` (`60`/min default) guard on LLM generation tools.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-12-cross-engine-comedic-prosody-and-mcp-sidecar-streaming.md`.
- `mcp-tool-shop-org/mcp-voice-soundboard`: [`v2.5.9`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/releases/tag/v2.5.9) (`73d7553`, PRs [`#55`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/pull/55)–[`#56`](https://github.com/mcp-tool-shop-org/mcp-voice-soundboard/pull/56)), npm OIDC `@mcptoolshop/voice-soundboard-core@1.2.0` (`788c4d5bc42fd51dcc55b9e856ab9fdb84d666c3`) & `@mcptoolshop/voice-soundboard-mcp@1.2.0` (`dd9e5ba3e478a0d32569f6cf159cdda3c5229dbb`, Rekor `4372146043`), PyPI OIDC [`voice-soundboard==2.5.9`](https://pypi.org/project/voice-soundboard/2.5.9/).
- `mcp-tool-shop-org/sensor-humor`: [`v1.6.0`](https://github.com/mcp-tool-shop-org/sensor-humor/releases/tag/v1.6.0) (`7a573b8`, PR [`#40`](https://github.com/mcp-tool-shop-org/sensor-humor/pull/40), `741/741` tests, `183.3 KiB <= 200 KiB` tarball gate, Handbook [Voice Integration & Prosody v2](https://mcp-tool-shop-org.github.io/sensor-humor/handbook/voice/)).
