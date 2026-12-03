---
title: "Why COMPACT! cut its airlock button before a line of code was written"
description: "Cognitive science on epistemic rotation, conjunction search, and dual-task PRP unified a falling-block context-window game onto one action verb — verified over 2,000 seeds."
date: 2026-12-03
status: measured
shelf: not yet (just landed on mcp-arcade-cabinets main; dogfood swarm in flight)
---

## The question

Before implementing **COMPACT!** (seed 72) as the third browser-mounted cabinet in `mcp-tool-shop-org/mcp-arcade-cabinets`, we audited its core three-verb draft: (1) real-time stacking of Signal polyominoes and oversized Noise slabs, (2) active stack compaction, and (3) an in-flight **Airlock / Purge** button to inspect and eject disguised Hazards under an Anchor-destruction false-positive penalty. Does that third verb survive above `1G` gravity?

## What we found

- **No — in-flight purging collides with epistemic rotation and dual-task PRP.**
  - Skilled falling-block players execute physical rotations every `75–250 ms` to uncover geometry on screen (`Kirsh & Maglio, 1994`; `Lindstedt & Gray, 2015/2019`, `N = 240`).
  - Spotting a subtle disguised block sharing hue and shape with normal blocks requires serial conjunction search (`20–40 ms/item`; `Treisman & Gelade, 1980`; `Wolfe, 1994/2021`), while firing a second speeded motor decision triggers a Psychological Refractory Period bottleneck (`100–293 ms`; `Pashler, 1994`; `Jentzsch et al., 2007`).
  - Above `1G` — and especially under `20G` lock windows (`266–500 ms`) — auditing a spinning piece in-flight exceeds human reaction budgets and creates hesitation paralysis.
- **Unifying onto one active verb (`Compact`) + rooted floor Anchors held up in a 2,000-seed four-bot calibration.**
  - Three Protected Anchor Cores sit permanently on floor row `19` (`cols [1, 4, 8]`, `2 -> 1 -> 0 HP`, firing a `3×3` relief blast on shatter instead of snowball garbage). Disguised Hazards carry redundant preattentive cues (off-beat `2 px` horizontal glitch-shear, static `45°` corner bite-notch + stipple for Reduced Motion, and a `NEXT` FM chirp) and are neutralized by sealing them inside Signal-framed Noise chambers and pressing **Compact** (or clearing a 2-piece post-landing quarantine).
  - Across `2,000` deterministic seeds in `packages/compact/scripts/sweep-band.mjs --seeds 2000` (`tier 0`, `0` overruns):
    - `naive` (Dellacherie 6-feature stacker, never compacts): median **`123.0`** pieces, **`0.0%`** Epoch `5+`.
    - `greedy` (spams `Compact` on first `>= 4`-cell chamber): median **`176.0`** pieces (**`-61.1%`** vs `tactical`), **`100.0%`** Semantic Drift `SLAG` top-outs.
    - `tactical` (1-preview + 4 context terms, cadence + `>= 1G` hazard miss rate): median **`453.0`** pieces (**`3.68×`** `naive`), **`15.7`** pieces per compact, **`1.9%`** Drift.
    - `oracle` (beam probe): **`0.0%`** dead boards before Piece `250`, median **`528.0`** pieces, `p99 = 648` (terminates cleanly under `20G + 16f` lock compression).

## What changed because of it

- Built `@mcp-arcade-cabinets/compact` (`packages/compact` + `/play/#compact`, `mcp-arcade-cabinets#21` `3909320e`) with ESLint-enforced zero floats / zero `/` / zero `.sort()` / zero `Math.random()` inside `src/sim/`, `1/65536 G` integer physics, `1,024`-word 3-word replay codes, `25 ms / 100 ms` Web Audio lookahead synced via `AudioContext.getOutputTimestamp()`, and Rollup `HAS_COMPACT` isolation so both published npm launchers remain untouched.
- Passed all `1,492` workspace tests (`91.81%` V8 line coverage in `packages/compact`), `Catalog` multi-arch Docker smoke, `Site` Astro build, and `CodeQL`.

## Caveats

- **Initial Anchor-Loss ratio is low on `tactical`:** in the first `2,000`-seed landing, `tactical` top-outs split `97.5%` Overflow / `0.5%` Anchor Loss / `1.9%` Drift (below seed 72's `~30%` Anchor-Loss heuristic). Flagged for evaluation during the active `mcp-arcade-cabinets` dogfood swarm.
- **Human playtest pending:** all `2,000`-seed measurements are automated bot telemetry; live human feel tuning follows on `/play/#compact`.

## Receipts

`mcp-tool-shop-org/rnd`:
- `entries/2026/2026-12-03-compact-context-window-cabinet-seed-72.md`

`mcp-tool-shop-org/mcp-arcade-cabinets`:
- PR `#21` (`3909320e`), `docs/compact.dispatch.md`, `packages/compact/scripts/sweep-band.mjs`, CI run `47177327803`.
