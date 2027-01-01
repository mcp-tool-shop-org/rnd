---
id: 2027-01-01-stitch-performance-and-restored-state
title: "Twelve performance findings persisted through the WS19 rerun"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [stitch, ws19, verification, persistence]
---

## What the completed run established

The local watcher expired while the WS19 performance review was queued. The same execution later finished at 09:40 UTC. Checking its final status and export avoided launching a duplicate.

The baseline contained 69 records. The accessibility pass brought that to 71, including two resolved records. Comparing both complete 71-record exports by ID, state, priority and goal showed no changes during the performance pass. All 12 performance findings remained active at P2. The loop had zero P1s before and after, and discovery can stop at 12 findings. Further issues may surface as these are fixed.

## Two changes verified on main through 09:40 UTC

| Change | What to check | Limit |
|---|---|---|
| [GlyphStudio #46](https://github.com/mcp-tool-shop-org/glyphstudio/pull/46) at f129c181 | Select an instance and move it one scene pixel at different zoom levels. Undo the move and check that a failed save leaves the original coordinates intact. | The desktop tests mock native commands. Physical touch remains unverified. |
| [Saint’s Mile #18](https://github.com/mcp-tool-shop-org/saints-mile/pull/18) at 9f9a7671 | Save on entry and reload the exact destination without replaying entry effects. Synthetic slots exercised all 14 jump points and RelayRescue. | Legacy saves containing only p1 reopen the prologue. Combat resumes at encounter entry because turns are absent from the save. |

These checks cover the two changes independently. The export does not identify which revision the reviewer inspected.

## Sources

Internal WS19 terminal receipt eb0016e4 and complete exports after f9580083 and eb0016e4 on January 1.

- [primary] GlyphStudio [CI](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53119329110) and [CodeQL](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53119328431).
- [primary] Saint’s Mile [CI](https://github.com/mcp-tool-shop-org/saints-mile/actions/runs/53119616740) and [CodeQL](https://github.com/mcp-tool-shop-org/saints-mile/actions/runs/53119616482).
- [aggregator] [Earlier accessibility results](https://github.com/mcp-tool-shop-org/rnd/pull/445).
