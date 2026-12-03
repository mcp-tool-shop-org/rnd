---
id: 2026-12-03-compact-context-window-cabinet-seed-72
title: "COMPACT! pre-code cognitive science, deterministic 60 Hz sim, and 2,000-seed bot calibration (seed 72)"
date: 2026-12-03
kind: finding
relevance: act
fields: [game-design, architecture, evaluation]
tags: [compact, mcp-arcade-cabinets, cognitive-science, determinism, web-audio, deep-research]
---

## Summary

Deep Research seed 72 (`2026-12-03`) audited a retro AI context-window action-puzzler (`COMPACT!`) for
`mcp-tool-shop-org/mcp-arcade-cabinets` before code was written. The central finding is a hard verb-budget cut:
combining fast falling-block spatial stacking (`75–250 ms` epistemic rotations) with a separate in-flight "Airlock /
Purge" inspection button triggers serial conjunction search (`20–40 ms/item`) and a Psychological Refractory Period
(`100–293 ms`), overflowing human reaction budgets above `1G` and inducing hesitation paralysis at `20G`. Cutting the
standalone purge verb, rooting three Protected Anchor Cores in the floor (`10×16` visible well over `4` hidden spawn
rows), and folding Hazard neutralization into **Signal-Framed Containment** plus a single **Compact** button unified
the game onto a crisp single-action arcade grammar. Implemented in `mcp-tool-shop-org/mcp-arcade-cabinets` PR `#21`
(`3909320e`, `packages/compact` + `/play/#compact`), the zero-float integer simulation passed a `2,000`-seed four-bot
fairness sweep on all four quantitative bands.

## Key points

- **Verb-budget cut (cognitive science, `[primary]`).**
  - Kirsh & Maglio (1994) and Lindstedt & Gray (2015, 2019, `N = 240`) establish that skilled falling-block players
    rotate pieces physically at `75–250 ms` intervals as epistemic actions rather than completing mental rotation first.
  - Treisman & Gelade (1980), Wolfe (`Guided Search 2.0` 1994; `6.0` 2021), and Ware (2004/2012) distinguish parallel
    preattentive pop-out (`< 200 ms`) from serial conjunction search (`20–40 ms/item`), while Welford (1952), Pashler
    (1994), and Jentzsch et al. (2007) quantify dual-task PRP bottlenecks (`100–293 ms`).
  - **Architectural cut:** remove standalone Airlock/Purge; root three floor Anchor Cores at row `19`, columns `[1, 4, 8]`
    (`2 -> 1 -> 0 HP`, Row `19` conductivity, one-time `3×3` shatter relief blast); neutralize disguised Hazards via
    Signal-framed chamber compaction or a 2-piece post-landing quarantine window.
- **Zero-float deterministic engine and launcher isolation (`[rig]`, `mcp-arcade-cabinets#21` `3909320e`).**
  - `packages/compact/src/sim/` runs at fixed `60 Hz` over `Uint16Array(200)` with `1/65536 G` sub-row integer gravity,
    integer `xmur3` + `mulberry32`, 3-word hyphenated replay codes over a `1,024`-word gated dictionary, `Uint8` RLE
    input streams, and 60-tick rolling state hashes. ESLint enforces zero floating-point `Math.*`, zero `/`, zero
    `Math.random()`, and zero `.sort()` inside `packages/compact/src/sim/**/*.ts`.
  - Browser shell (`apps/cabinets/src/compact.ts`, `compact-audio.ts`) pairs a rational integer accumulator, offscreen
    `<canvas>` bloom atlas (`phosphor` / `crisp` / `calm`), opaque pause/blur curtain with non-numeric 3-ring resume
    countdown, `Uint8` touch controls, and a `25 ms / 100 ms` Web Audio lookahead scheduler synced via
    `AudioContext.getOutputTimestamp()`. Rollup `HAS_COMPACT` constant-folding keeps both published npm launchers
    (`@mcptoolshop/ghost-on-the-menu`, `@mcptoolshop/vibe-typer`) byte-isolated.
- **Real `2,000`-seed four-bot fairness calibration (`[rig]`).**
  - `node packages/compact/scripts/sweep-band.mjs --seeds 2000` (`tier 0`, `177.88s`, `0` overruns across `8,000` runs):
    - `naive` (Dellacherie 6-feature baseline, never compacts): median `123.0` pieces (`p10=112`, `p99=145`), `0.0%` Epoch `5+`.
    - `greedy` (compacts first `>= 4`-cell chamber, ignores Semantic Drift): median `176.0` pieces (`-61.1%` vs `tactical`), `100.0%` Drift top-outs.
    - `tactical` (1-preview + 4 context terms, cadence + `>=1G` hazard miss rate): median `453.0` pieces (`3.68×` `naive`, `15.7` pieces/compact, `1.9%` Drift, `99.0%` Epoch `5+`).
    - `oracle` (multi-preview beam probe): `0.0%` dead boards before Piece `250`, median `528.0` pieces, `p99=648` pieces (terminates cleanly under `20G + 16f` lock compression).
  - **Open balance note:** in the initial `v0.13.3` landing, `tactical` top-outs split `97.5%` Overflow / `0.5%` Anchor Loss / `1.9%` Drift (Anchor Loss below seed 72's `~30%` target), flagged for follow-on dogfood swarm review.

## Studio relevance

`act`: shipped to `mcp-tool-shop-org/mcp-arcade-cabinets` `main` (`3909320e`, `PR #21`), now entering full dogfood
swarm and `v0.14.0` release treatment; establishes the studio pattern for ESLint-enforced zero-float TypeScript sims
and multi-bot fairness sweeps.

## Claims

- [verified] [c-93b7d4d6] Cutting an in-flight inspection-and-purge button in favor of Signal-framed containment plus a single
  `Compact` button avoids dual-task PRP and serial conjunction search bottlenecks above `1G`, and produced a playable
  `10×16` zero-float cabinet passing all `1,492` workspace tests (`91.81%` V8 line coverage in `packages/compact`) and
  both npm launcher isolation gates in `mcp-tool-shop-org/mcp-arcade-cabinets` PR `#21`. (via: `mcp-arcade-cabinets`
  `3909320e`, `pnpm verify`, `pnpm build:launcher`, and CI run `47177327803`, 2026-12-03)
- [verified] [c-1f2a2bd6] Across `2,000` deterministic seeds (`packages/compact/scripts/sweep-band.mjs --seeds 2000`), `naive`
  recorded median `123.0` pieces (`0.0%` Epoch `5+`), `greedy` recorded `176.0` (`61.1%` below `tactical`, `100.0%`
  Drift), `tactical` recorded `453.0` (`3.68×` `naive`, `15.7` pieces/compact, `1.9%` Drift), and `oracle` recorded
  `0.0%` dead boards before Piece `250` with `p99=648` and `0` overruns. (via: `sweep-band.mjs --seeds 2000` on
  `mcp-arcade-cabinets` `2a285dc` / `3909320e`, 2026-12-03)
- [unverified] [c-59589c47] Tuning `COMPACT!` Hazard/quarantine pressure so `tactical` Anchor-Loss top-outs approach seed 72's `~30%`
  mix without breaking the `380–550` survival band or `oracle` `0.0%` dead-board gate has not yet been re-measured.

## Sources

- [primary] https://doi.org/10.1207/s15516709cog1804_1 — Kirsh & Maglio (1994), *On Distinguishing Epistemic from Pragmatic Action*, Cognitive Science 18(4).
- [primary] https://doi.org/10.1016/0010-0285(80)90005-5 — Treisman & Gelade (1980), *A Feature-Integration Theory of Attention*, Cognitive Psychology 12(1).
- [primary] https://doi.org/10.1037/0033-2909.116.2.220 — Pashler (1994), *Dual-Task Interference in Simple Tasks*, Psychological Bulletin 116(2).
- [primary] https://www.w3.org/TR/webaudio/ — W3C Web Audio API specification (`AudioContext.getOutputTimestamp()`, `outputLatency`, `"interrupted"` state).
- [rig] https://github.com/mcp-tool-shop-org/mcp-arcade-cabinets/pull/21 — `COMPACT!` implementation, `docs/compact.dispatch.md`, `sweep-band.mjs` 2,000-seed sweep, and green CI run `47177327803` (`3909320e`, 2026-12-03).
- [aggregator] https://share.gemini.google/Lgh63RJAp74S — Gemini Deep Research seed 72 report (*Pre-Code Design Critique & Systems Engineering Specification*, collected and audited 2026-12-03).
