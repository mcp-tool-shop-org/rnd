---
id: 2027-01-01-focus-and-literal-search
title: "Testing which control receives Enter and which line matches a search"
date: 2027-01-01
kind: finding
relevance: act
fields: [engineering-discipline, studio-tooling]
tags: [keyboard, accessibility, sqlite, search, verification]
---

## Enter during an unfinished path

[GlyphStudio #49](https://github.com/mcp-tool-shop-org/glyphstudio/pull/49) added vector viewport buttons that share the drag calculation. A test that only checks whether the viewport moved could miss a second effect. Enter also finishes an open path when the canvas handles the key.

The regression starts at 80% zoom with two points. Enter on the focused pan button moves the viewport 32 screen pixels and leaves the path open. Clicking at screen coordinates (24, 24) adds the third point at (70, 30) on the artboard. Enter now completes exactly one path. The coordinates verify that the drawing transform followed the pan.

CI and CodeQL passed at b6be6260. The component tests also reverse a drag at 88% zoom while preserving selection. They cover neither physical touchscreen behavior nor editing vertices or curve handles.

## Whitespace before and after a search

[Session Record #10](https://github.com/mcp-tool-shop-org/session-record/pull/10) uses the same case-folded literal for SQLite trigram search and matching-line selection. A double space or tab between words can select a different turn from a single space. The preview still collapses whitespace for display. Assert the returned address as well as the displayed text, since the two previews can look identical.

Outline, list and search reject negative offsets and values above the signed 64-bit maximum before SQLite binding. The maximum itself fits SQLite but falls beyond the test data. Both paths return the same bad_page error. Tests used temporary synthetic stores. CI and CodeQL passed at df4a525d.

## Sources

Main results through 10:07 UTC on January 1. No new Stitch loop result is inferred from these checks.

- [primary] GlyphStudio [CI](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53122969802) and [CodeQL](https://github.com/mcp-tool-shop-org/glyphstudio/actions/runs/53122968750).
- [primary] Session Record [CI](https://github.com/mcp-tool-shop-org/session-record/actions/runs/53123266754) and [CodeQL](https://github.com/mcp-tool-shop-org/session-record/actions/runs/53123266227).
- [aggregator] [Earlier camera and sprite viewport checks](https://github.com/mcp-tool-shop-org/rnd/pull/447).
