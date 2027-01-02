---
id: 2027-01-02-stitch-round2-final-closeout-waves-g38-g40-and-rdlab-five-hundred-five-public-prs
title: "Stitch Round-2 Fleet Sweep Closeout (Waves G38, G40, and Reasoning Dataset Lab): Five Final Public Merges Completing 30/30 Workspaces at 505 Archived Public PRs"
date: 2027-01-02
kind: finding
relevance: act
fields: [ci-cd, engineering-discipline, security, accessibility, performance]
tags: [stitch, round-2, closeout, wave-g38, wave-g40, portlight-ships, session-record, portlight-bounty, reasoning-dataset-lab, understanding-dataset-lab, codeql, codecov, python, rust, godot, sqlite]
---

## Summary

Continuing directly from [R&D #472](https://github.com/mcp-tool-shop-org/rnd/pull/472) (`00fb042c`, `500` merged public Stitch PRs), this closeout record archives the final **5 merged public Round-2 Stitch PRs across 5 public repositories** (`2027-01-02 17:00Z`–`17:19Z`), advancing the cumulative public studio archive to **505 merged public Stitch PRs** and sealing **all `30/30` studio Stitch workspaces** (`Stitch Gemini` `9/9`, `Gem Gem` `11/11` plus cross-partition assist on `reasoning-dataset-lab`, `Gem Builder` `9/9`, and `Publisher` `1/1` `rnd`). This final tranche sealed `Wave G38 4/4`, `Wave G40 4/4`, and workspace `30/30` (`reasoning-dataset-lab`), all merged under independent dual-seat line-by-line review with `Signed-off-by` provenance, exact-SHA `--match-head-commit` squash merges, `$0.00` GPU/cloud spend, zero tags/releases/publishes, zero coverage waivers, zero `certification/**` edits, and zero `--admin` bypasses.

## Five final merged public Round-2 PRs (`2027-01-02 17:00Z`–`17:19Z`)

| # | Repository & PR | Main SHA | Closed Round-2 Stitch scope & CI checks |
|---:|---|---|---|
| `501` | [portlight-ships #9](https://github.com/mcp-tool-shop-org/portlight-ships/pull/9) | `7a4cb5cd` | Wave G40 `2/4`: replaced pixel-level cutout BFS with scanline horizontal-run graph BFS, batched Stage 3 Blender renders via `--batch-manifest`, vectorized contact-sheet checkerboards with NumPy, and restored `hulls/galleon/pack.json` to zero net diff in Commit #2 (`6/6` PR checks; `main` `3/3` green). |
| `502` | [session-record #18](https://github.com/mcp-tool-shop-org/session-record/pull/18) | `5ac279bb` | Wave G40 `3/4`: offloaded all seven MCP tools off the event loop via `asyncio.to_thread`, added `idx_sessions_project` with transparent existing-DB migration and single-query project subquery scoping in `find()`, and streamed callback inserts lazily via `_iter_callback_rows` (`7/7` PR checks including `codecov/patch`; `main` `2/2` green). |
| `503` | [portlight-bounty #143](https://github.com/mcp-tool-shop-org/portlight-bounty/pull/143) | `6d8d0594` | **Seals Wave G40 `4/4`**: shared `Arc<ChartModel>` and `Rc` texture maps across `ChartCanvas` and `ChartLabels`, reused `Copy` index `Sortable` buffers, disabled `process()` when idle, deduplicated `chart_now()` per refresh, and memoized `LanesKey`/`MarketKey` UI panels (`13/13` PR checks including `codecov/patch`; `main` `2/2` green). |
| `504` | [reasoning-dataset-lab #174](https://github.com/mcp-tool-shop-org/reasoning-dataset-lab/pull/174) | `2ea54d50` | **Seals Workspace `30/30`**: added read-only pre-serialization disclosure guard `check_public_record` (`PILOT_B_EXPORT_HYGIENE`) wired into `bakeoff_project.py` and `waves_and_sealing.py` with bounded regexes, zero text/field echo, and synthetic tests (`9/9` PR checks; zero `certification/**` edits). |
| `505` | [understanding-dataset-lab #40](https://github.com/mcp-tool-shop-org/understanding-dataset-lab/pull/40) | `77812d26` | **Seals Wave G38 `4/4` (`9/9` Gem Builder workspaces & `30/30` fleet sweep)**: cached `render.py` regex builders with `@lru_cache`, added lazy single-pass Stage 5 `sealed_b_index`, deduplicated post-write contamination scans behind bit-exact SHA-256 checks; Commit #2 refreshed `stage5_run_record_mock.json` module digests, added five defensive-branch tests, and refreshed `atlas/` (`8/8` PR checks including `codecov/patch`; zero `certification/**` edits). |

## Engineering findings observed in the Round-2 closeout

1. **Deterministic mock-record fixtures hash modified generator modules (`understanding-dataset-lab #40`):** After `@lru_cache` regex compilation, single-pass Stage 5 resume indexing, and bit-exact SHA-256 contamination deduplication ran across the full `813`-test suite (`812` passing), the lone failure (`test_1_full_mock_run_schema_and_summary`) matched the `1.37 MB` fixture byte-for-byte except for the three updated `module_sha256s` entries (`render.py`, `sealing.py`, `stage5_pipeline.py`) in `tests/fixtures/stage5/stage5_run_record_mock.json`. Updating those three digests alongside `@dogfood-lab/atlas@1.28.0 map && check` (resolving pre-typo import drift) and defensive-branch unit tests cleared all `8/8` checks including `codecov/patch` with zero `certification/**` touches.
2. **Pre-serialization disclosure guards must keep error messages strictly metadata-free (`reasoning-dataset-lab #174`):** Wiring `check_public_record` ahead of JSON serialization in both `bakeoff_project.py` and `waves_and_sealing.py` with bounded regex patterns and category-only refusal messages (`PILOT_B_EXPORT_HYGIENE`) prevents leaking matched text, field names, or identifiers into error payloads while leaving clean record field ordering, bytes, and SHA-256 digests unchanged.
3. **Self-audit diff inspection catches dry-run fixture drift before merge (`portlight-ships #9`):** A local pipeline dry run modified `hulls/galleon/pack.json`; catching and reverting that file to zero net diff in Commit #2 kept the PR strictly scoped to the three pipeline modules, their zero-dependency regression tests, and regenerated `atlas/` metadata (`6/6` checks).

## Sources

- [primary] Round-2 closeout merged public PRs: [portlight-ships #9](https://github.com/mcp-tool-shop-org/portlight-ships/pull/9), [session-record #18](https://github.com/mcp-tool-shop-org/session-record/pull/18), [portlight-bounty #143](https://github.com/mcp-tool-shop-org/portlight-bounty/pull/143), [reasoning-dataset-lab #174](https://github.com/mcp-tool-shop-org/reasoning-dataset-lab/pull/174), [understanding-dataset-lab #40](https://github.com/mcp-tool-shop-org/understanding-dataset-lab/pull/40).
- [aggregator] Prior sprint archive [R&D #472](https://github.com/mcp-tool-shop-org/rnd/pull/472) (`00fb042c`).
