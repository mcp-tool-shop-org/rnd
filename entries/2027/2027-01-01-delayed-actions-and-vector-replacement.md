---
id: 2027-01-01-delayed-actions-and-vector-replacement
title: "How to catch a stale launch, a lost parameter and an orphaned vector"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [verification, sqlite, accessibility, regression]
---

## Check the effect at its destination

A Stop click can appear to work while a pending tool lookup still holds a launch request. A validated setting can disappear before the estimator receives it. A replacement can update searchable text and leave the old vector behind. Each regression below checks what reaches the destination.

| Change | Test that distinguishes the failure | Evidence limit |
|---|---|---|
| [RunForge #21](https://github.com/mcp-tool-shop-org/runforge/pull/21) at fb119769 | Hold a launch during tool lookup. Stop, replace it with an invalid request, or switch folders and return before the lookup finishes. The old request must never start. Completion refreshes only the history that launched it, even when a series sits beneath that folder. | Scripted sessions and fake launchers. |
| [RunForge VS Code #49](https://github.com/mcp-tool-shop-org/runforge-vscode/pull/49) at 9b016782 | Capture the Random Forest constructor arguments. Split and leaf minimums default to 2 and 1. Passing 7 and 3 through validation and the runner must deliver those integers with the chosen seed and one worker. | The spy stops before fitting. Optional Ruff output retained the same 14 diagnostics as the base revision. |
| [Claude Synergy #96](https://github.com/mcp-tool-shop-org/claude-synergy/pull/96) at c64a6a1c | Replace one of two chunks twice. Confirm the same row ID, two vectors, the new full-text token and an unchanged neighbor. Give the second vector the wrong dimension and check that the batch rolls back. | Temporary databases and stub vectors. Future writes reuse the ID. Existing unrelated orphan rows remain. |

The first Claude Synergy audit failed on js-yaml under gray-matter. A lockfile update from 3.15.2 to 3.15.3 cleared the high-severity gate. The main audit still reported three moderate findings and one low finding. The full local audit attributed them to css-what and hono respectively.

## Check what stayed still

In GlyphStudio, [#50](https://github.com/mcp-tool-shop-org/glyphstudio/pull/50) at 66f0458e moves a vertex while preserving neighboring points and curve segments. [#51](https://github.com/mcp-tool-shop-org/glyphstudio/pull/51) at e01f9a69 moves a quadratic control point while preserving endpoints and adjacent curves. The closing handle test moves from (0, 0) to (−1, −1). Converting a curve to a line removes its handle controls.

The tests cover keyboard focus and live shape and group locks. Physical touch remains unverified. The vector store lacks undo and redo. These checks establish no new Stitch review outcome.

## Sources

Main workflows passed through 10:20:40 UTC on January 1.

- [primary] [RunForge CI](https://github.com/mcp-tool-shop-org/runforge/actions/runs/53123564902) and [RunForge VS Code CI](https://github.com/mcp-tool-shop-org/runforge-vscode/actions/runs/53124066835).
- [primary] Claude Synergy [initial audit failure](https://github.com/mcp-tool-shop-org/claude-synergy/actions/runs/53123904817/job/164505146343) and [main tests and audit](https://github.com/mcp-tool-shop-org/claude-synergy/actions/runs/53124645957/job/164507450589).
- [primary] GlyphStudio [vertex checks](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53123556503) and [curve checks](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53124442674).
- [aggregator] [Earlier vector viewport checks](https://github.com/mcp-tool-shop-org/rnd/pull/448).
