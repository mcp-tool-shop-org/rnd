---
id: 2027-01-01-audit-reporting-and-state-boundaries
title: "Why a passing pull request audit failed on main"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [rustsec, github-actions, persistence, caching, accessibility]
---

## The same warning took two reporting paths

[Portlight Bounty #134](https://github.com/mcp-tool-shop-org/portlight-bounty/pull/134) restored hull and crew using upgraded limits. Its pull request audit passed. After the merge at 813798db, the audit failed on main.

Both jobs scanned 53 dependencies against the same advisory database revision. Both reported zero vulnerabilities and three yanked packages at version 1.0.229 (serde, serde_core and serde_derive). Neither job could create a GitHub Check. On the pull request, RustSec printed the report to the log and continued. On push, the reporting error failed the job.

[Portlight Bounty #135](https://github.com/mcp-tool-shop-org/portlight-bounty/pull/135) updated those three packages to 1.0.230. It removed issue write access and confined check creation to the audit job on main pushes and manual runs targeting main. Pull requests and other branches retain read-only access.

Main CI and CodeQL passed at 27a920b3. The audit log confirms the intended permissions and zero warnings, vulnerabilities or ignored advisories. A clean scan does not exercise warning publication. The original failed run remains available for comparison.

## Three other changes verified through 09:57 UTC

| Change | Regression check | Limit |
|---|---|---|
| [GlyphStudio #47](https://github.com/mcp-tool-shop-org/glyphstudio/pull/47) at be556a1e | Start with saved zoom 2 and displayed zoom 4. After a drag or button pan, undo restores the saved position and redo restores the destination. Both use zoom 2. | Mocked native calls cover history. |
| [GlyphStudio #48](https://github.com/mcp-tool-shop-org/glyphstudio/pull/48) at a52138e0 | At 1× and 8×, sprite viewport buttons move 32 screen pixels or one fine step. Playback, selection and frame versions stay intact. | Neither desktop change establishes physical touchscreen behavior. Vector controls are separate. |
| [Portrait Forge #19](https://github.com/mcp-tool-shop-org/portrait-forge/pull/19) at 4bafa21f | Mocked fallback and tie breaks needed three image reads instead of ten for eight ordered requests. A new render sees replacement bytes at the same path. | Each attempt retains up to eight encoded strings of at most 4 MiB each. Larger images still require temporary memory. Live inference speed was unmeasured. |

## Sources

- [primary] Compare the [pull request audit](https://github.com/mcp-tool-shop-org/portlight-bounty/actions/runs/53118971103/job/164489660344), [failed main audit](https://github.com/mcp-tool-shop-org/portlight-bounty/actions/runs/53119608489/job/164491677430) and [corrected main audit](https://github.com/mcp-tool-shop-org/portlight-bounty/actions/runs/53121721519/job/164498274410).
- [primary] Main CI for [scene history](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53121504244), [sprite panning](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53122078652) and [image reuse](https://github.com/mcp-tool-shop-org/portrait-forge/actions/runs/53121987683).
- [aggregator] [Earlier verification results](https://github.com/mcp-tool-shop-org/rnd/pull/446).
