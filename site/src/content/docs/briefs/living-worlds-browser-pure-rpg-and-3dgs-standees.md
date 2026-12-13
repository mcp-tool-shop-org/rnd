---
title: "Living Worlds on static hosting: browser-pure 4-runtime RPG determinism, bucket-interleaved 3DGS standees, and 2-sigma Gaussian clearance"
description: "How we turned static .spz 3D Gaussian Splatting rooms into a zero-backend RPG with characters, dice, quests, tactical encounters, and portable CW1. saves—while keeping pure walkthroughs at 26.71 KiB gzip and locking byte-exact stateHash parity across Node, V8, SpiderMonkey, and WebKit."
date: 2026-12-13
status: measured
shelf: shipped in charter-worlds v0.10.0–v0.12.0 (@latest) & soaking in v1.0.0-rc.1 (@next)
---

## The design tension: living 3DGS towns without bloating a `26.7 KiB` player or requiring a backend

Once [`MapAnything-Apache` + `pycolmap` global bundle adjustment](../mapanything-pycolmap-ba-360-sharpness/) gave `charter-worlds v0.8.0` crisp `1.74–2.56 cm` 360° Gaussian Splatting rooms and walkable `WalkGrid` collision maps (`v0.9.0`), the next architectural question was deceptive:

**Can a static `.spz` walkthrough export—hosted on GitHub Pages, itch.io, or inside an opaque `sandbox="allow-scripts"` iframe with zero backend server—become an actual playable RPG with 3D characters, branching dialogue, visible dice rolls, inventory, multi-state props, quests, tactical encounters, faction memory, and portable save codes, *without* penalizing pure architectural walkthroughs by a single byte?**

Over Waves 0 and Phases 10–13 (`@mcptoolshop/roll@2.1.7`, `32`-package `@ai-rpg-engine/*@4.1.0`, `charter-worlds v0.10.0` → `v0.12.0`, and `v1.0.0-rc.1` now soaking on `@next` at `$0.00` GPU/cloud spend), building and testing that stack across four JavaScript engines and three real browser WebGL2 stacks exposed ten engineering lessons that synthetic unit mocks never touch.

## What we built and measured

### 1. Wave 0 browser purity and the three-chunk lazy boundary

Before `charter-worlds` could run deterministic RPG simulation inside a browser tab, two subtle Node-isms had to be excised upstream:

1. **`@mcptoolshop/roll@2.1.7` (`f6fdd13`):** Replaced `node:crypto` `randomInt` with an unbiased rejection-sampled `crypto.getRandomValues` reader over `globalThis.crypto`.
2. **`@ai-rpg-engine/*@4.1.0` (`51f8884`, `32` OIDC packages):** Replaced `node:crypto` `createHash('sha256')` in `@ai-rpg-engine/core`'s `state-hash.ts` with a zero-dependency `TextEncoder` + `Uint8Array` FIPS 180-4 SHA-256 implementation, split `node:fs` YAML/file loaders out of `@ai-rpg-engine/content-schema` via conditional `"browser"` package exports, and marked `"sideEffects": false` across the workspace graph. *(Property fuzzing `state-hash.ts` with `fast-check` immediately caught an IEEE-754 edge case: `-5e-324` quantized to `-0`, which serialized differently across paths until normalized via `Object.is(quantized, -0) ? 0 : quantized`.)*

Inside `charter-worlds`, `compileContentPack(project)` acts as a compile-time gate so static walkthroughs pay zero simulation tax while interactive towns load a single self-contained RPG chunk (avoiding mid-ambush dynamic `import()` network stalls on `10 Hz` proximity checks):

| Player Artifact (`charter-worlds@1.0.0-rc.1`, `63b2564`) | Raw Size | `gzip -9` Size | CI Budget Gate | Loaded When |
| :--- | ---: | ---: | ---: | :--- |
| **`index-*.js`** *(core WebGL2 `.spz` player, `WalkGrid`, portals, HUD)* | `84.8 KiB` | **`26.71 KiB`** (`27,346 B`) | `<= 27.50 KiB` | Always (`0 B` RPG code; `0` storage getter touches on pure walkthroughs) |
| **`standee-pass-*.js`** *(WebGL2 `TEXTURE_2D_ARRAY` 1/4/8-dir standees & `prop-strip`)* | `15.4 KiB` | **`5.20 KiB`** (`5,325 B`) | — | Lazy-loaded only when a room declares `standee` or `prop-strip` anchors |
| **`rpg-engine-*.js`** *(8 `@ai-rpg-engine/*` pkgs + `roll` + 4-tier saves + audio + 6 WCAG drawers)* | `434.1 KiB` | **`122.05 KiB`** (`124,976 B`) | `<= 125.00 KiB` | Lazy-loaded once when `compileContentPack(project) !== null` |

### 2. Interleaving 2D painterly standees inside a depth-sorted 3D Gaussian cloud

Standard 3DGS renderers sort translucent Gaussians back-to-front on the CPU or GPU and draw them with depth writes disabled (`gl.depthMask(false)`). If you draw character billboards *after* the splat pass, characters shine through foreground pillars; if you rely solely on a hardware depth pre-pass, soft Gaussian fringes halo awkwardly against hard alpha cutouts.

Instead, `StandeeRenderPass` (`src/player/standee-pass.ts`) piggybacks directly on the 3DGS sorter's existing **`4096` CPU counting-sort depth buckets** (`z_view = -cam.z`):

- **Zero-allocation `O(1)` bucket splitting:** Because the CPU counting sort already computes a 4,096-entry prefix-sum histogram over view-space depth `[near, far]`, finding the exact splat index boundary in front of and behind `K` sorted standees takes `O(K)` array lookups (`K <= 64`) with zero per-frame typed-array allocations—issuing sliced `gl.drawArrays(gl.TRIANGLES, firstSplat * 6, sliceCount * 6)` calls interleaved with standee quads.
- **Steep-stair pitch bias:** Looking sharply downward (`pitch < 0`) tilts a y-locked vertical billboard backward in view-space Z relative to the floor splats around its feet. Shifting the split depth forward by $d_{\text{split}} = d_{\text{foot}} - 0.15 - \max(0, -H \sin \phi)$ keeps floor Gaussians from creeping up the lower hem of tall sprites on stairs.
- **Straight-RGBA `1 px` border dilation & premultiplied fog shadows:** Sprite sheets decode with `premultipliedAlpha: false`, dilate RGB into `alpha === 0` neighbor texels by `1 px` so bilinear filtering never samples black fringes, and composite procedural contact shadows using `(1 - fogFactor) * shadowAlpha` so ground shadows darken stone floors at `fogDensity = 0` and fade cleanly into dense atmospheric fog.

### 3. Why two `/demo/` props floated and sliced at oblique angles: `footY` vs. `2σ` Gaussian clearance

When we first overlaid interactive `prop-strip` sprites (*Courtyard Brazier* and *Lantern Pedestal*) onto the real baked `.spz` rooms on `/demo/`, live walkthrough inspection immediately caught two visual defects unit tests had passed: the brazier floated ~`0.95 m` in the air, and the lantern pedestal tore diagonally across blurred streaks from most camera angles.

Both came down to explicit 3DGS coordinate math:

1. **Pin center `Y` vs. standee `footY`:** Legacy Phase 6 room pins placed floating HUD chips at chest height (`Y = 0.95–1.58 m`). `StandeeRenderPass` anchors vertical quads by their **base** (`footY = anchor.position[1]`), while `buildHotspotItems` (`src/player/main.ts`, `useBakedSplatViewport.ts`) projected interaction chips directly at `anchor.position` without adding `+ worldHeightMeters + 0.12`. Dropping all ground props and NPCs to `footY = 0.00 m` (matching `WalkGrid.floorY`), painting flush-bottom `512×256` 2-frame sprites (`0 px` transparent bottom margin), and offsetting HUD chips to `footY + worldHeightMeters + 0.12` snapped every base onto the stone flagstones.
2. **The `2σ` Gaussian splat intrusion zone:** Even with `footY = 0.00 m`, placing a camera-rotating billboard of width $W$ right up against a 3DGS wall niche (`[3.25, 0, -1.60]` in `cloister-courtyard.spz`) or stone altar (`[0.00, 0, -3.72]` in `chapel-nave.spz`) meant its rotating quad swept through thousands of anisotropic wall and lantern Gaussians. Any foreground Gaussian whose center sorted closer to the camera than $d_{\text{split}}$ rendered *in front* of half the rotating sprite!

Measuring `2σ` horizontal Gaussian clearance ($r_{\text{clear}} = \|p_{xz} - \mu_{xz}\|_2 - 2\sigma_{\max,xz}$) directly against both `.spz` clouds quantified the exact intrusion and verified the relocated open-floor anchors:

| Prop Anchor (`.spz` Cloud Audit) | Legacy Position | Intruding Gaussians (`< 0.85 m`) | Legacy `2σ` `edgeClear` | Relocated Open-Floor Position | Relocated Intruding (`< 0.85 m`) | Relocated `2σ` `edgeClear` |
| :--- | :---: | ---: | ---: | :---: | ---: | ---: |
| **`courtyard-brazier`** (`cloister-courtyard.spz`, `77,449` splats) | `[1.85, 0.95, -1.40]` *(floating)* | `142` | `+0.18 m` | **`[1.45, 0.00, -2.10]`** | **`0`** | **`+0.93 m`** |
| **`lantern-pedestal`** (`cloister-courtyard.spz`, `77,449` splats) | `[3.25, 1.35, -1.60]` *(wall niche)* | **`1,728`** | **`-0.56 m`** | **`[-1.35, 0.00, -1.55]`** | **`0`** | **`+1.78 m`** |
| **`sanctuary-reliquary`** (`chapel-nave.spz`, `93,477` splats) | `[0.00, 1.12, -3.72]` *(inside altar)* | **`1,127`** | **`-0.40 m`** | **`[0.95, 0.00, -1.95]`** | **`0`** | **`+1.30 m`** |

**Rule of thumb for 3DGS + billboard hybrids:** keep `2σ` horizontal Gaussian clearance `>= +0.85 m` (at least `halfWidth + 0.50 m`) around any camera-facing y-billboard so anisotropic wall splats never straddle the billboard's depth-split plane.

## Eight real-boundary catches across 4 JS runtimes and 3 browser engines

Running the full *Chapel Threshold* playthrough—dialogue, `2d6` skill checks, proximity/dialogue encounters, item equipping, multi-state props, witness rumors, audio cues, and `CW1.` save/restore—across **Node 22/24, Chromium V8, Linux Firefox SpiderMonkey, and macOS WebKit JavaScriptCore** surfaced eight concrete catches:

1. **15 `localeCompare` calls silently risked cross-runtime `stateHash` drift:** `String.prototype.localeCompare` consults the host ICU collation locale, which is not guaranteed identical across minimal Docker Node images, Linux Firefox, and macOS WebKit. Replacing all `15` calls across `charter-worlds` with deterministic code-unit comparison (`a < b ? -1 : a > b ? 1 : 0`) locked the multi-room playthrough `stateHash` byte-for-byte (**`c3476d44d86812678a092cc38241a94b` → `af7e27f6ca964a9869a31204126d6609`**) across all four runtimes.
2. **WebKit Apple `libz` vs. Chromium V8 SIMD `zlib` on `CW1.` save codes:** `CW1.<base64url>` portable save codes compress canonical snapshot JSON via standard `CompressionStream('deflate-raw')` (capped at `<= 262,144 B` encoded and `<= 524,288 B` decompressed chunked-reader DoS ceiling). Even on identical UTF-8 input bytes, macOS WebKit's system `libz` chooses different LZ77 match lengths than Chromium/Node's SIMD `zlib`—producing *different* valid `CW1.` strings that decompress to the *exact same* JSON and `stateHash`. We verify `CW1.` portability via **bidirectional cross-decode `stateHash` equivalence** plus a Split-Run metamorphic fuzz suite (`seed` steps `1..k` → export `CW1.` → fresh engine import → steps `k+1..N` must match uninterrupted `1..N` `stateHash`).
3. **WebGL2 `ARRAY_BUFFER` binding clobber & Safari `texSubImage3D` double-premultiply:** Drawing standee quads rebound `gl.ARRAY_BUFFER` to `quadVbo`; on the next frame's splat pass, calling `gl.vertexAttribIPointer(1, ...)` without explicitly re-binding `indexVbo` bound the `4-float` quad buffer to integer attribute 1 (`GL_INVALID_OPERATION` black screen). Separately, leaving `UNPACK_PREMULTIPLY_ALPHA_WEBGL = true` during `texSubImage3D` caused Safari/WebKit to premultiply alpha a second time, darkening painterly sprite silhouettes.
4. **Three opaque `<iframe sandbox="allow-scripts">` (`window.origin === 'null'`) traps:**itch.io and locked-down embeds run inside opaque origins where `localStorage` and `indexedDB` throw `SecurityError` even on property *getters*:
   - `standee-pass.ts`: `HTMLImageElement` decoding of `blob:` URLs inside a null-origin iframe taints the 2D canvas unless `img.crossOrigin = 'anonymous'` is set prior to `.src` (backed by a `try/catch` around `ctx.getImageData`).
   - `splat-worker-cache.ts`: Firefox `moz-nullprincipal` rejects `new Worker(blobUrl)` inside opaque sandboxes; probing worker availability and falling back synchronously to main-thread `.spz` decode prevented startup stalls.
   - `rpg-engine.ts` & `save-manager.ts`: `SaveSlotManager` cascades cleanly across 4 tiers (`IndexedDB` → `localStorage` → in-memory session → `CW1.` manual copy modal) and checks `window.origin !== 'null'` before calling `navigator.clipboard.writeText`.
5. **`equipment-core` inventory splicing & pre-deserialize `+maxHp` clamping:** `@ai-rpg-engine/equipment` removes an equipped item from `actor.inventory` and moves it into `actor.equipment[slot]`. Gating quest completion on `actor.inventory.includes(id)` broke quests whenever a player actually wore the reward relic! Splitting `hasItemPossessed` (`carried ∪ equipped`, used for `hasItem`/`lacksItem` dialogue & quest predicates) from `hasItemSpendable` (`carried` only, used for `takeItem` consumption) fixed the paradox—while pre-populating `engine.statusRegistry` *before* `engine.deserialize()` prevented `+4 maxHp` armor bonuses from clamping saved `16/16` HP down to `12/16` on reload.
6. **`cognition-core` ally friendly-fire & peaceful-NPC aggro:** Upstream `aggressiveProfile.selectAction` filtered targets via `!t.tags.includes('enemy')`—which made `"enemy"` actors attack allied companions lacking the `'enemy'` tag—while `affiliationOf()` defaulted untagged peaceful townsfolk into a hostile `'wild'` bucket. Introducing `isCombatHostileTo(actor, candidate)` (and dropping `pacified` guardians to `WalkGrid` `solid: false` while hiding `defeated` foes) made mixed guardian/companion encounters behave cleanly.
7. **Dual-bounded witness memory & float64 attitude thresholds:** Bounding only `CampaignJournal` (`<= 250` records) left per-NPC `NpcMemoryBank` arrays unbounded for `'follower'` companions who witness every room's events; adding a `128`-entry FIFO cap per witness plus `1e-4` attitude threshold quantization (`0.7 - 0.4 = 0.29999999999999993` in IEEE-754) stabilized both long-campaign RAM and faction hostility flips.
8. **`AudioDirector` tick-vs-millisecond clock & dual-source ambient ducking:** `@ai-rpg-engine/audio-director` evaluates `cooldownMs` against the timestamp passed to `planAudio()`, whereas `engine.tick` increments by `1` per turn (`1` vs `2500 ms` muted repeated stingers forever!). Feeding a monotonic `Math.floor(performance.now())` clock, staggering multi-actor combat-round stingers by `+180 ms`, and coordinating room-ambient gain via `AmbientDuckCoordinator` (`Math.min` across `director: 0.55` and `-18.0 LUFS` baked Kokoro `VoiceStemPlayer: 0.28`) eliminated audio race conditions.

## Mechanical `v1.0.0-rc.1` gates: `< 5 ms` polynomial audit, anti-drift 14-page handbook & 7-day soak

To freeze the `1.x` contract honestly rather than relying on manual spot-checks, `charter-worlds@1.0.0-rc.1` enforces three automated gates across CI and daily `soak.yml` runs:

- **30-code `< 5 ms` polynomial `town-audit.ts`:** Validates standee/prop bindings, `WalkGrid` bounds, dialogue cycles/dead-ends, Tarjan SCC + topological quest ordering, a **Bounded `k = 4` Quest & Flag Witness Solver** (proving every quest objective has a reachable non-contradictory dialogue/item/prop/encounter witness chain without exponential SAT blowup), encounter action/flee reachability, and optional voice-stem integrity in under `5 ms`.
- **Forward-tolerant `1.x` schema & clean-room `.d.ts` consumer gate:** Unknown future `1.x` minor fields survive round-trip loads via prototype-safe `stripDangerousKeys()` (`__proto__`, `constructor`, `prototype` stripped; `<= 64 KiB` / depth `<= 12` cap), and CI compiles external Browser (`DOM` + `Bundler`) and `NodeNext` TypeScript fixtures against packed `dist/*.d.ts` with **`skipLibCheck: false`**.
- **Anti-drift 14-page Starlight Handbook (`144.8 KiB`) & `5/5` daily soak:** `scripts/verify-site-docs.mjs` cross-checks `832` internal links, `403` `#fragment` headings, all `30/30` `TownAuditFindingCode` docs, `11` CLI subcommands (`41` flags), and live GLB/`world.cw.json` serializer keys (using a linear `O(n)` `scanHtmlTags()` tokenizer with `0` CodeQL alerts), paired with **`80/80` dual-theme (`dark` + `light`) Playwright `axe-core` WCAG 2.1 AA audits**, **`1,000/1,000` adversarial parser rejections in `156.24 ms`**, and **`+0.25 MiB` (`< 32 MiB` cap) post-GC heap delta across `500` consecutive RPG sessions**.

## Receipts

- `mcp-tool-shop-org/rnd`: `entries/2026/2026-12-13-living-worlds-browser-pure-rpg-and-3dgs-standees.md`.
- `charter-worlds/charter-worlds`:
  - [`v0.12.0` (`@latest`)](https://github.com/charter-worlds/charter-worlds/releases/tag/v0.12.0) (`7a25e10`, Phases 10–12 Living Worlds runtime, PRs [`#39`](https://github.com/charter-worlds/charter-worlds/pull/39)–[`#50`](https://github.com/charter-worlds/charter-worlds/pull/50), npm OIDC `ba01f5a4f22c6d8bd3f712860c483b6f0b6a8c31`, Rekor `4374925841`).
  - [`v1.0.0-rc.1` (`@next`)](https://github.com/charter-worlds/charter-worlds/releases/tag/v1.0.0-rc.1) (`63b2564`, Phase 13 RC freeze, PRs [`#51`](https://github.com/charter-worlds/charter-worlds/pull/51)–[`#53`](https://github.com/charter-worlds/charter-worlds/pull/53), npm OIDC `4c8beb89c93c2c0d20c6b07e2194fc62f324f064`, Rekor `4378180065` & SLSA `4378157971`, `0` lines `src/` diff in RC cut).
  - 7-Day Soak Tracker: [Issue `#54`](https://github.com/charter-worlds/charter-worlds/issues/54) & Day 1 `soak.yml` run [`#49125350040`](https://github.com/charter-worlds/charter-worlds/actions/runs/49125350040) (`5/5` green across Node 22, Node 24, Chromium, Firefox, and macOS WebKit).
- Upstream Wave 0 browser-pure releases: [`@mcptoolshop/roll@2.1.7`](https://github.com/mcp-tool-shop-org/roll/releases/tag/v2.1.7) (`f6fdd13`) and [`@ai-rpg-engine/*@4.1.0`](https://github.com/mcp-tool-shop-org/ai-rpg-engine/releases/tag/v4.1.0) (`51f8884`, `32` packages).
- Live surfaces (`HTTP 200`): [*The Chapel Threshold* `/demo/`](https://charter-worlds.github.io/charter-worlds/demo/) and the [14-page Starlight `/handbook/`](https://charter-worlds.github.io/charter-worlds/handbook/).
