---
title: Architecture
description: Files as the source of truth, a rebuildable index, and all mcptoolshop_rnd modules.
sidebar:
  order: 5
---

## Files are the truth; the index is disposable

Everything people and agents write is a plain file in git: Markdown entries,
open questions, changelog fragments, instrument files, licence records,
catalogue reviews, data-pack specs, and experiment folders. `rnd.db` is a
SQLite FTS5 index built from those files. It is gitignored and can be deleted
at any time.

```
entries/YYYY/*.md  ─┐
questions/*.md     ─┤
instruments/*.md   ─┼─► model.py / questions.py ─► store.py ─► rnd.db (FTS5)
catalogs/*/        ─┘                                               │
                                                                    ▼
  cli.py ◄── search · show · list · claims · similar · digest · sync · check · sql
    ├──► readouts.py ──► readouts KBs (read-only)
    ├──► probe.py / watch.py ──► upstream APIs (GitHub, HF, PyPI, npm, feeds)
    └──► runs.py / collect.py / datapack.py / rawdata.py / abmine.py / release.py
```

All modules live in `mcptoolshop_rnd/`; `rnd/` is a compatibility alias that
re-exports them.

## Modules

| module | job |
|---|---|
| `mcptoolshop_rnd/frontmatter.py` | small YAML-subset parser (scalars, wrapped scalars, inline and block lists, lists of maps, block scalars) with zero third-party dependencies |
| `mcptoolshop_rnd/model.py` | vocabularies (kinds, source tiers, claim confidence, relation links), claim ID assignment, link reconciliation, and entry validation |
| `mcptoolshop_rnd/questions.py` | open/investigating/answered/parked research question files under `questions/` and `answered_by` claim-ID validation |
| `mcptoolshop_rnd/numbers.py` | `rnd sync` bound-number markers (`<!-- rnd:experiments/<id>/results.json#key:fmt -->`) and unbound-number warnings |
| `mcptoolshop_rnd/store.py` | SQLite FTS5 schema (`entries`, `claims`, `claims_fts`, `sources`, `questions`, `catalogs`), automatic rebuild detection, search, and local miss logging (`rnd.misses.jsonl`) |
| `mcptoolshop_rnd/similar.py` | read-only BM25 similarity search over `claims_fts` to spot overlapping, contradicted, or superseded claims before reconciling |
| `mcptoolshop_rnd/digest.py` | in-memory git-object diff (`rnd digest --since <ref\|date>`) summarizing added entries, claim state changes, and question transitions without touching the working tree |
| `mcptoolshop_rnd/release.py` | `changes/*.md` changelog fragments (`rnd change`) and atomic five-segment version bumps (`rnd bump`) |
| `mcptoolshop_rnd/catalog.py` | external catalogue sync via `gh` GraphQL, lane/family summaries, and studio fit review validation |
| `mcptoolshop_rnd/readouts.py` | federated, read-only search over each readouts knowledge base's FTS table |
| `mcptoolshop_rnd/probe.py` | upstream tool/model pre-trial checks across GitHub, Hugging Face, PyPI, npm, and local `rnd` exact search |
| `mcptoolshop_rnd/watch.py` | deterministic upstream watchlist checker (`docs/watchlist.json`) with external state file (`~/.rnd/watch-state.json`) |
| `mcptoolshop_rnd/runs.py` | experiment run records (`rnd runs`) and per-unit budget accounting (`rnd ledger`) |
| `mcptoolshop_rnd/collect.py` | pinned-commit record extraction (`rnd collect`) from sibling tool repositories via `git show` with SHA-256 verification and public-safety checks |
| `mcptoolshop_rnd/datapack.py` | data-pack manifest generation and SHA-256 + licence coverage verification (`rnd datapack`) |
| `mcptoolshop_rnd/rawdata.py` | raw run ingestion into public/private stores and read-only content-addressed blob storage (`rnd raw`, `rnd where`) |
| `mcptoolshop_rnd/abmine.py` | `ab_dataminer` greedy logprob divergence, fork, drift, and tie-break analysis on CPU (`rnd abmine`) |
| `mcptoolshop_rnd/layout.py` | repository layout/size baseline verification (`docs/layout.json`, `rnd layout`) |
| `mcptoolshop_rnd/cli.py` | argparse front end, library discovery (`--library` / `$RND_ROOT` / ancestor walk), structured errors, and exit codes |

## Index lifecycle

- **Change detection.** A fingerprint over every input file (file count plus
  newest modification time) is stored in the index. Any read command compares
  it and rebuilds when it differs.
- **Safe rebuild.** The build writes a temporary database (`.db.tmp`) and swaps
  it in only when every file validates. A file with errors leaves the last good
  index in place, and readers are told so.
- **Read-only readers.** Queries open the index with `mode=ro`, so `rnd sql`
  cannot change it. `rnd similar` and `rnd digest` operate read-only in memory
  and write no files.

## Licences, catalogues, and instruments

- **Licence registry (`licences/registry.json`):** one source-audited record per
  model, dataset, service, or code dependency, quoting exact clauses and checked
  against live pages or saved copies by `licences/snapshot.py` (snapshots live
  outside the repo).
- **Catalogues (`catalogs/<name>/`):** `source.json` (upstream origin),
  `catalog.json` (commit-pinned snapshot generated by `rnd catalog sync`), and
  `review.json` (human-maintained studio fit: `direct`, `adjacent`, `general`).
- **Instruments (`instruments/*.md`):** entries with `kind: instrument` plus
  `instrument_status`, `invoke`, `when`, and `where`, edited only in reviewed
  diffs.

## Readouts federation

`rnd readouts` finds each knowledge base by its folder layout, opens its SQLite
database read-only, and queries its own full-text table. Words are prefix-matched
and ANDed, or ORed with `--any`. It never writes to readouts. The two stores stay
independent, so the bench can be messy without touching the shelf.
