---
id: 2027-01-01-stitch-verification-and-runtime-fixes
title: "What changed after the WS10 reruns and 14 runtime and tooling fixes"
date: 2027-01-01
kind: finding
relevance: act
fields: [ci-cd, engineering-discipline, studio-tooling]
tags: [stitch, ws10, accessibility, performance, audio, verification]
---

## Count resolved issues separately from priority changes

The WS10 accessibility and performance reruns reduced the combined number of active P1 issues from 16 to 8. Six issues were resolved. Two accessibility issues remain open at P2. No new P1 appeared. The eight remaining P1 issues belong to the security review, which was outside this pass.

| WS10 review | Active P1 before | Active P1 after | Resolved | Moved to P2 |
|---|---:|---:|---:|---:|
| Accessibility | 4 | 0 | 2 | 2 |
| Performance | 4 | 0 | 4 | 0 |

Compare complete workspace exports by finding ID after each run. Count each ID once across overlapping reviews. Keep the original priority beside the latest status so a lower priority cannot be mistaken for a fix.

## Merged changes in seven other repositories

These 14 pull requests merged independently of the WS10 reruns. Use the linked tests to check each change. Only a fresh review of the affected workspace can establish how many findings closed.

| Repository and pull requests | Change |
|---|---|
| world-forge [#133](https://github.com/mcp-tool-shop-org/world-forge/pull/133), [#134](https://github.com/mcp-tool-shop-org/world-forge/pull/134), [#135](https://github.com/mcp-tool-shop-org/world-forge/pull/135), [#136](https://github.com/mcp-tool-shop-org/world-forge/pull/136) | The editor supports high zoom, announces toast messages and allows grid placement and panning without dragging. Exported worlds honor player starts without an NPC override. |
| storyboard-os [#115](https://github.com/mcp-tool-shop-org/storyboard-os/pull/115), [#116](https://github.com/mcp-tool-shop-org/storyboard-os/pull/116) | The board offers keyboard and pointer alternatives to dragging. Four apps received label, contrast and keyboard navigation fixes. |
| repomesh [#207](https://github.com/mcp-tool-shop-org/repomesh/pull/207) | Both audited dependency trees received the ws update. |
| attestia [#62](https://github.com/mcp-tool-shop-org/attestia/pull/62), [#63](https://github.com/mcp-tool-shop-org/attestia/pull/63) | The documentation and runtime dependency trees were refreshed separately. SDK responses and funding actors now match the node contracts. |
| cognate [#40](https://github.com/mcp-tool-shop-org/cognate/pull/40), [#41](https://github.com/mcp-tool-shop-org/cognate/pull/41), [#42](https://github.com/mcp-tool-shop-org/cognate/pull/42) | An injected clock tests rate limits and refills. Relaxed deployment checks preserve RepoMesh errors, and lookups run outside the tenant mutation lock. |
| audiobooker [#82](https://github.com/mcp-tool-shop-org/audiobooker/pull/82) | Stereo output retains its duration when turns use different sample rates. |
| vocal-synth-engine [#79](https://github.com/mcp-tool-shop-org/vocal-synth-engine/pull/79) | A failed server smoke scenario now fails the dogfood job. |

The WS10 counts come from internal Stitch exports after accessibility run `ce4aedbc` and performance run `e688edf4` on 2027-01-01.

## Sources

- [primary] [World Forge editor and player start checks](https://github.com/mcp-tool-shop-org/world-forge/actions/runs/53097462221) and [Storyboard OS checks](https://github.com/mcp-tool-shop-org/storyboard-os/actions/runs/53098599587).
- [primary] [RepoMesh ledger checks](https://github.com/mcp-tool-shop-org/repomesh/actions/runs/53097070474), [Attestia checks](https://github.com/mcp-tool-shop-org/attestia/actions/runs/53098293137) and [Cognate checks](https://github.com/mcp-tool-shop-org/cognate/actions/runs/53098592603).
- [primary] [Audiobooker checks](https://github.com/mcp-tool-shop-org/audiobooker/actions/runs/53100247278) and [Vocal Synth Engine smoke scenario](https://github.com/mcp-tool-shop-org/vocal-synth-engine/actions/runs/53100277911).
- [aggregator] [Earlier fleet results](https://github.com/mcp-tool-shop-org/rnd/pull/443) cover the initial WS10 work and related maintenance.
