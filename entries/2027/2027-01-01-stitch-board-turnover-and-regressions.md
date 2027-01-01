---
id: 2027-01-01-stitch-board-turnover-and-regressions
title: "Why a cleared priority column still needs another Stitch pass"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [stitch, ws11, ws19, verification, accessibility, persistence]
---

## What the reruns revealed

The three WS11 loops reached zero active P1s in their respective reviews. They still showed 30 active P2s combined, including 11 IDs absent from the initial workspace export. The workspace retained 19 P1s in other loops.

| Completed review | Active P1 before → after | Resolved P1 | Moved to P2 | New P2 IDs first seen in this export |
|---|---:|---:|---:|---:|
| WS11 accessibility | 7 → 0 | 5 | 2 | 3 |
| WS11 rendering and asset pipeline | 6 → 0 | 5 | 1 | 3 |
| WS11 system performance | 2 → 0 | 2 | 0 | 5 |

Across WS11, active P1s fell from 34 to 19. The total number of active findings fell only from 81 to 75. WS19 accessibility showed the same pattern. Two P1s were resolved and one changed priority. Workspace P1s fell from 20 to 17 while the overall active count stayed at 69.

A loop can surface up to 12 insights in a pass. Capture a complete, uncached workspace export before and after each run. Compare stable IDs, count shared items once and distinguish newly surfaced issues from reopened ones. Keep missing IDs separate from explicit resolutions. After a board clears and the fixes reach main, rerun the same loop to uncover work that did not fit in the previous pass.

## Regression checks worth keeping

These eleven merged pull requests are implementation evidence. Several landed after the reviews above, so those reviews cannot verify the later changes.

| Change | What to check |
|---|---|
| glyphstudio [#42](https://github.com/mcp-tool-shop-org/glyphstudio/pull/42), [#43](https://github.com/mcp-tool-shop-org/glyphstudio/pull/43), [#44](https://github.com/mcp-tool-shop-org/glyphstudio/pull/44), [#45](https://github.com/mcp-tool-shop-org/glyphstudio/pull/45) | Verify focus and accessible names during updates. In a playback mock, five frame switches plus initial load reduced trail and comparison calls from six each to one each. Slice and neighbor refreshes remained at six each. The click alternative covers moving a sprite selection. Six other drag paths still need review. |
| asset-forge [#15](https://github.com/mcp-tool-shop-org/asset-forge/pull/15) | Inspect the built HTML. A successful build had produced a blank heading and seven empty paragraphs because the config and theme used different property names. Check the heading, hero summary, six feature descriptions and both navigation targets. |
| prompt-craft [#26](https://github.com/mcp-tool-shop-org/prompt-craft/pull/26) | Compare ordered palette values exactly, including ties and incomplete PNG rows. The bounded histogram and per-call reuse matched 160 reference cases. |
| portrait-forge [#18](https://github.com/mcp-tool-shop-org/portrait-forge/pull/18) | Check that unused weights stay unread. When a portrait needs a digest, stream the file again even when its size and timestamps match a previous input. |
| runforge [#20](https://github.com/mcp-tool-shop-org/runforge/pull/20) | Lock across the full read, change and replacement. Inject a failed replacement and malformed input. Both must leave the original bytes intact. |
| chips [#4](https://github.com/mcp-tool-shop-org/chips/pull/4) | Exercise concurrent processes. JSONL and Markdown are replaced individually. If the projection fails after the JSONL commit, report the partial commit and rebuild Markdown on the next mutation. |
| ai-jam-sessions [#162](https://github.com/mcp-tool-shop-org/ai-jam-sessions/pull/162) | Play a source buffer on a context with a different sample rate and check its duration. The live synthesizer follows the negotiated device rate. |
| vocal-synth-engine [#80](https://github.com/mcp-tool-shop-org/vocal-synth-engine/pull/80) | Count frames separately from interleaved samples. Compare decoded audio when checking compatibility. The corrected WAV metadata changes encoded file hashes. |

The desktop checks used mocked native calls. They do not establish how a physical touchscreen or a screen reader behaves.

## Sources

Internal Stitch workspace exports on January 1 after WS11 executions `e66f1ceb`, `ed8d38e7`, `5497e0a2` and WS19 execution `f9580083` supplied the counts.

- [primary] [GlyphStudio regression checks](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53116985181) cover the selection change.
- [primary] [RunForge tests and dependency audit](https://github.com/mcp-tool-shop-org/runforge/actions/runs/53116454520) and [Prompt Craft verification](https://github.com/mcp-tool-shop-org/prompt-craft/actions/runs/53115957253).
- [aggregator] [Earlier WS10 results and related fixes](https://github.com/mcp-tool-shop-org/rnd/pull/444).
