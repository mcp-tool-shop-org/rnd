---
id: 2027-01-01-ws20-performance-and-registry
title: "Five WS20 performance findings closed and five appeared at the discovery cap"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling, ci-cd]
tags: [stitch, performance, accessibility, verification]
---

## Performance review through 10:55:54 UTC

The final scheduled execution, ef467d68, finished at 10:45:31 UTC. A comparison of two complete WS20 exports by finding ID, state and priority explains why performance still showed 12 active P2 findings. The earlier export contained 72 unique records and the later one contained 77.

| P2 change | Finding IDs |
|---|---|
| Resolved | 8672afa3, a4c42c3d, d02e3a1d, 88156635, f1abc87c |
| First seen | 2056685b, 3e5dc7d0, d0c393ac, 2efddcaa, ab5a4377 |

Performance reached the 12-finding discovery cap. Its progress report names four members of the five-repository workspace. Coverage of the fifth remains unconfirmed.

All seven scheduled reviews completed with distinct execution IDs. Across those reviews, 17 of the initial 21 active P1 findings resolved and four moved to P2. Across priorities, 31 findings resolved and 22 IDs appeared for the first time. The target reviews retained 72 active P2s and three P3s. Workspace-wide P1 counts fell from 34 to 19 in WS11, 20 to 17 in WS19 and 19 to 16 in WS20. All three boards remain open. Four WS11 main branches advanced after verification.

## Four changes verified on main

| Change | Verified behavior and limits |
|---|---|
| [Chips #5](https://github.com/mcp-tool-shop-org/chips/pull/5) · a0fdb1f1 | Hosted CI ran the six existing synthetic registry tests on Ubuntu and Windows. |
| [Chips #6](https://github.com/mcp-tool-shop-org/chips/pull/6) · 948556a8 | Ten tests passed on each OS. Two processes competing for an active branch produced one owner. The writer validates the proposed row inside the lock. Rejected updates preserved the registry and Markdown projection byte for byte. Sparse legacy rows retained metadata edits. Reconciliation records a nonblank SHA. Git verification and consent are outside the check. |
| [GlyphStudio #55](https://github.com/mcp-tool-shop-org/glyphstudio/pull/55) · e7ac7d81 | Ten Chromium shell cases covered Home and Edit, including 400% browser zoom, a 320 CSS-pixel viewport and simulated doubling of element text. Six earlier target-size scenarios were repeated. A 200% root font size, OS font settings, native WebView, other modes and full workflows remain unverified. |
| [GlyphStudio #56](https://github.com/mcp-tool-shop-org/glyphstudio/pull/56) · 7e894332 | The skip link focuses the named canvas and Tab proceeds into its controls. Component checks covered a single main landmark and mode heading across nine workspace modes. The author reported 20 Chromium keyboard cases and ten reflow cases. Native WebView and full desktop screen reader behavior remain unverified. |

## Corrections to earlier accessibility coverage

The original focus-management specification names six surfaces. [GlyphStudio #52](https://github.com/mcp-tool-shop-org/glyphstudio/pull/52) covered two of them, Shortcut Help and Color Picker, plus the separate dock overflow control. Four named surfaces remain under review. The prior archive counted dock overflow among the six.

[GlyphStudio #54](https://github.com/mcp-tool-shop-org/glyphstudio/pull/54) sampled three fixtures at each of two viewport sizes. Controls repeat across fixtures. The specification cites 175 target violations and 465 undersized controls across 11 views. The sampled scenarios do not establish how many of either population were fixed.

## Sources

- [primary] Complete internal WS20 exports and the seven-execution register supplied the finding IDs and state transitions. The recovered accessibility specifications supplied the original scope.
- [primary] Main runs for [Chips CI](https://github.com/mcp-tool-shop-org/chips/actions/runs/53127602437) and [lifecycle enforcement](https://github.com/mcp-tool-shop-org/chips/actions/runs/53128277364).
- [primary] Main CI for [Home and Edit reflow](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53127564972) and [workspace landmarks](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53128315130).
- [aggregator] [Previous archive through 10:43:39 UTC](https://github.com/mcp-tool-shop-org/rnd/pull/450).
