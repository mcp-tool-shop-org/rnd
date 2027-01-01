---
id: 2027-01-01-ws20-accessibility-and-history
title: "Seven findings resolved and four appeared in the WS20 accessibility review"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [stitch, accessibility, verification, persistence]
---

## Finding identities through 10:43:39 UTC

Execution c4fba819 completed at 10:21:54 UTC. The baseline and subsequent complete exports contained 68 and 72 unique records. Seven existing findings became resolved and four new findings appeared. Every baseline ID remained present with its original priority.

| Priority | Resolved IDs | New active IDs |
|---|---|---|
| P1 | a28646a0, a60f103f, dab8dfc7 | None |
| P2 | 1d410010, 2367db08, 34cae059 | 4e85fb60, 8b46f36f |
| P3 | d40433b5 | 975b51a1, bdb1524a |

Accessibility retained six active P2 findings and three active P3 findings. WS20 overall retained 16 active P1 findings. Six of the seven scheduled reviews had finished at cutoff. The performance review was still processing.

## Six changes verified on main

| Change | Evidence and limits |
|---|---|
| [GlyphStudio #52](https://github.com/mcp-tool-shop-org/glyphstudio/pull/52) · 70dfc455 | Keyboard focus returned after closing Help, the color picker and dock overflow. Outside clicks in the two nonmodal controls kept the destination focused. Three of six reported surfaces covered. Manual desktop and screen reader behavior remain unverified. |
| [GlyphStudio #53](https://github.com/mcp-tool-shop-org/glyphstudio/pull/53) · d4c76362 | Character shortcuts default on. A saved opt-out survives reload and applies to the focused vector toolbar. Storage failure yields a session-only setting. Desktop and speech input remain unverified. |
| [GlyphStudio #54](https://github.com/mcp-tool-shop-org/glyphstudio/pull/54) · a6efc7b3 | Three Chromium fixtures at 1024×680 went from 27, 47 and 30 failing targets to zero. At 1440×900 the counts went from 25, 47 and 28 to zero. Shared controls repeat across scenarios. Native WebView, physical touch, zoom, project creation and remaining screens were outside this check. |
| [RunForge VS Code #50](https://github.com/mcp-tool-shop-org/runforge-vscode/pull/50) · 16ab44fa | Progress waits for exit and result handling. Both user cancellation paths use a five-second grace period. Hosted checks passed 64 temporary-workspace cases and 11 lifetime cases using mocked runners. |
| [RunForge #22](https://github.com/mcp-tool-shop-org/runforge/pull/22) · ec917652 | A single locked board visit records measurements and preserves frozen verdicts. Stale session saves are rejected. The display retains 40 measurements and three examples per group. Stored identities and evaluations grow, and discarded legacy records cannot be recovered. |
| [Claude Synergy #97](https://github.com/mcp-tool-shop-org/claude-synergy/pull/97) · 9a2b7db0 | The pinned cache save follows successful sync and summaries and precedes the existing stale alarm. Restore requires a matching source digest. The namespace starts cold and unmerged sources may require recomputation. Synthetic fixtures and YAML assertions covered ordering, cancellation and exact hits. Live sync and cache behavior remain unverified. |

## Sources

The WS20 counts come from complete internal workspace exports compared by ID, state and priority. The PRs above describe separate regression checks.

- [primary] Main workflows for [focus](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53125247384), [shortcut preferences](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53126088223) and [target sizing](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53126757879).
- [primary] Main workflows for [cancellation](https://github.com/mcp-tool-shop-org/runforge-vscode/actions/runs/53125255982), [checkpoint history](https://github.com/mcp-tool-shop-org/runforge/actions/runs/53126724976) and [cache changes](https://github.com/mcp-tool-shop-org/claude-synergy/actions/runs/53126982386).
- [aggregator] [Previous archive through 10:20:40 UTC](https://github.com/mcp-tool-shop-org/rnd/pull/449).
