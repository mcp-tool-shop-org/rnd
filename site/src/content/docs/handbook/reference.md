---
title: Command reference
description: Every rnd command, flag, exit code and error shape.
sidebar:
  order: 4
---

```
python -m rnd [--library DIR] [--db PATH] [--self-check] [--json] [--debug] [--version] <command> [options]
```

| global flag | effect |
|---|---|
| `--library DIR` | the library checkout. Default: `$RND_ROOT`, else the nearest folder at or above the current one holding `entries/` and `instruments/` (else the source checkout when running directly from a clone) |
| `--db PATH` | index path. Default: `rnd.db` in the library, or `$RND_DB` |
| `--self-check` | read-only environment and index diagnostic (Python, SQLite/FTS5, git, library paths, optional `readouts` root, and existing `rnd.db` schema/counts without writing; pair with `--json` for machine-readable output) |
| `--debug` | print the full traceback on an unexpected error |
| `--version` | print the version and exit |

Listing commands take `--json` for machine-readable output.

## Reading

### `search <words…>`

Full-text search over entries and catalogue items (FTS5, Porter stemming).

| option | effect |
|---|---|
| `--limit N` | results (default 10) |
| `--kind KIND` | entries of one kind |
| `--relevance LEVEL` | entries matching `act`, `watch`, or `reference` (skips questions and catalogues) |
| `--field FIELD` | entries and questions in one research field |
| `--tag TAG` | entries and questions carrying one topic tag |
| `--since YYYY-MM-DD` | entries and questions dated on or after `YYYY-MM-DD` |
| `--until YYYY-MM-DD` | entries and questions dated on or before `YYYY-MM-DD` |
| `--entries-only` / `--catalog-only` | search one side (`--catalog-only` cannot be combined with entry/question filters) |
| `--exact` | exact case-sensitive whole-word match, no stemming (`PAIR` finds the product, not `pairs`; incompatible with `--raw`) |
| `--raw` | pass the query to FTS5 unquoted (`AND`, `OR`, `NEAR`, `prefix*`) |

### `show <id>`

One entry with its sources, claims and backlinks. `show <catalog>:<item>` shows a
catalogue item instead. An unknown id suggests near matches. A `superseded` or
`disputed` claim is marked, with the id of the claim that replaced or contradicted
it. `search` marks them the same way, and both also return question files.

### `list`

Entries, newest first. Filters: `--kind`, `--relevance act|watch|reference`,
`--status active|draft|superseded`, `--field`, `--tag`, `--since YYYY-MM-DD`,
`--until YYYY-MM-DD`, `--limit N`.

### `tools`

The instrument registry: each studio tool's status, how to invoke it, when to use
it and where it lives. `--status shipped|planned|retired` filters.

### `stats`

Counts by kind, relevance, field, source tier and claim confidence, plus each
catalogue's pinned commit and sync time. `--usage` adds the count of searches
that found nothing and the most frequent missed queries, read from the local miss
log (see [Security and trust](../security/)).

### `claims [list|assign <entry>]`

`claims` (or `claims list`) lists indexed claims with their id, state and
relations; `--state verified|unverified|disputed|wrong|superseded`, `--entry ID`,
`--field FIELD`, `--unlinked`, `--since YYYY-MM-DD`, `--until YYYY-MM-DD`, and
`--limit N` filter, and `--json` prints machine-readable output. `claims assign <entry>` adds a stable
`c-<hex>` id to each claim of one entry that has none, refusing
(`MULTIPLE_CLAIMS_HEADINGS`) without writing if the entry has more than one real
`## Claims` heading. Ids are never renumbered, and existing entries are not
rewritten in bulk.

### `similar [<entry> | --text "<claim>"]`

Read-only FTS5 lookup of the closest claims in other entries for each claim in
`<entry>` (id or path), or for a candidate sentence via `--text "<claim>"` before
an entry file exists on disk. Options: `--claim ID_OR_ORD` (target one claim in
`<entry>`), `--state STATE` (repeatable), `--field FIELD` (repeatable),
`--limit N` (default `5`), `--json`. Shows
each hit's claim id (or `entry#position` when unassigned), state, entry, date,
BM25 score and text, marks `superseded` / `disputed` hits with what replaced or
contradicted them, and prints `(supersedes: …)`, `(contradicts: …)`,
`(supports: …)` and `rnd reconcile <entry>`. Never writes `rnd.db` or
any Markdown file, and exits `0` on any readable entry or query text.

```bash
python -m rnd similar 2026-10-07-cuda-graphs --limit 3
python -m rnd similar --text "CUDA graphs lower launch overhead on short kernels" --state verified
```

### `digest --since <ref|YYYY-MM-DD> [--until <ref|YYYY-MM-DD>]`

Read-only summary of entries added, claims added, claims removed, claim state
changes (with what replaced or contradicted them), and questions opened, answered
(with answering claim ids) or parked since `<ref>` (git tag, branch, commit SHA)
or `<YYYY-MM-DD>`, compared against the working tree or an optional `--until
<ref|YYYY-MM-DD>` snapshot. Repeatable `--field FIELD` and `--kind KIND` filter
the scope. A `<YYYY-MM-DD>` date resolves to the latest commit along the
first-parent line of the current branch (`HEAD`) whose committer date is on or
before that day. Parses historical commit blobs from git in memory without
writing temporary files or touching the working tree, git index or `rnd.db`.
Claims match by `id` when both sides have one, otherwise by `(entry, exact text)`,
so a reworded claim without an id appears as one claim removed and one claim
added, never as a state change. Supports `--json`; unknown refs and dates
before branch history exit `2` (with a `git fetch` hint on shallow or tagless
clones), and running outside a git repository exits `3` (`GIT_FAILED`).

```bash
python -m rnd digest --since v1.1.24.0.14
python -m rnd digest --since 2026-11-20 --until 2026-12-03 --field gpu-computing
```

### `questions`

Lists the question files under `questions/`. Filters: `--status
open|investigating|answered|parked`, `--field`, `--tag`, `--since YYYY-MM-DD`,
`--until YYYY-MM-DD`, `--limit N`. `--json` for machine-readable output.

### `readouts [words…]`

Read-only search across the readouts knowledge bases, through each one's own
full-text table, with prefix matching (`listener` also finds `listeners`).

| option | effect |
|---|---|
| `--any` | match any word instead of all of them |
| `--kb NAME` | one knowledge base, e.g. `vocology-knowledge` |
| `--limit N` | results per knowledge base (default 5) |
| `--list` | list the knowledge bases |
| `--show KB:SLUG` | show the full entry for `<kb>:<slug>` (read-only; suggests close matches when not found) |
| `--root PATH` | readouts checkout (overrides `$RND_READOUTS`) |

### `sql "<query>"`

A read-only SQL query against the index (`--limit N` caps rows, default `1000`, max `5000`; `--header` prints column names; `--json` returns objects). Tables: `entries`, `entry_fields`,
`entry_tags`, `sources`, `claims`, `claim_relations`, `links`, `questions`,
`question_fields`, `question_tags`, `catalogs`, `catalog_items`, `experiments`, `runs`, `budgets`,
`files`, `manifest_files`, `copies`, `meta`, plus the FTS tables
`entries_fts`, `claims_fts`, `questions_fts` and `catalog_fts`.

```bash
python -m rnd sql "SELECT confidence, count(*) FROM claims GROUP BY confidence"
python -m rnd sql "SELECT entry_id, text FROM claims WHERE confidence = 'disputed'"
```

### `abmine analyze <record>`

ab_dataminer: where and how much the arms of an A/B run of one model differ, from a JSON-lines record of greedy generations with top-K logprobs. No GPU, no server, and no library needed. See [Mining an A/B run](../ab-dataminer/).

| option | effect |
|---|---|
| `--arm A` | limit to these arms, in this order (repeatable); the first is the reference of each pair |
| `--reference R` | an arm to break ties at the other arms' forks, and the chosen-token MAE against it |
| `--log ARM=PATH` | an arm's `OLLAMA_DEBUG` server log (repeatable) |
| `--json` | machine-readable output |

Errors: `ABMINE_RECORD` (unreadable or not JSON lines), `ABMINE_EMPTY` (no result rows), `ABMINE_LOG`, `ABMINE_ARM` (an arm not in the record).

### `probe <url…>`

Inspect a GitHub repository, Hugging Face model, PyPI project, or npm package
against upstream metadata and `rnd.db` (rebuilding the index if a source file
changed). Reports licence, licence link, latest release, release/update dates,
archived/gated status, GitHub code hits for `telemetry`, and matching entries or
catalogue items. Supports `--json`. Errors: `PROBE_UNSUPPORTED_URL`,
`PROBE_GH_FAILED`.

```bash
python -m rnd probe https://github.com/NVIDIA/NeMo-Relay
```

### `watch`

Check the watchlist's upstream sources (releases, commits, models, feeds, pages)
for items new since the last run.

| option | effect |
|---|---|
| `--list PATH` | watchlist JSON (default: `docs/watchlist.json` in the library) |
| `--state PATH` | seen-items state file (default: `$RND_WATCH_STATE`, else `~/.rnd/watch-state.json`) |
| `--only ID` | check one source id (repeatable) |
| `--since YYYY-MM-DD` | include items published on or after `YYYY-MM-DD` (or ISO-8601 timestamp), even on a stateless first run without prior state |
| `--no-save` | report without saving updated state |
| `--json` | machine-readable output |

State writes atomically through a `.tmp` file beside `--state`, and refuses if
that path sits under `instruments/` (`INSTRUMENTS_PROTECTED`). Errors:
`WATCH_UNKNOWN_SOURCE`, `WATCH_SINCE`, `WATCHLIST_UNREADABLE`, `WATCHLIST_INVALID`,
`WATCH_STATE_UNREADABLE`.

### `ledger <experiment>`

Report an experiment's spending per cost unit (`cap`, `left`, `by_basis`,
`reconciled`, `outside_cap`, and `phases`), computed from its recorded runs in
`rnd.db`. Supports `--json`. Exits `2` (`NO_EXPERIMENT`) if no experiment record
matches `<experiment>`.

### `where <sha256-or-path>`

Look up where a file's bytes live across `rnd.db` (`files`, `manifest_files`,
`copies`) by 8+ hex SHA-256 prefix or by path inside a manifest or
`experiments/`. Reports byte size, tier, licence, manifest names, and store copy
locations. Supports `--json`; exits `2` (`NOT_FOUND`) when nothing matches.

### `bench export`

Export the full Research Bench dataset (entries, claims, tiered sources,
experiments, SHA-256 charts, instruments, and mirrored catalogue items) from
`rnd.db` as JSON. Prints JSON to stdout by default, or writes atomically via a
`.tmp` file beside `--out PATH` (refusing paths under `instruments/` with
`INSTRUMENTS_PROTECTED`). Pair `--out` with `--json` for a structured summary.

```bash
python -m rnd bench export --out bench.json --json
```

### `serve`

Start a zero-dependency, read-only local Research Bench HTTP server backed by
live SQLite FTS5 (`/` self-contained UI, `/health`, `/api/bench.json`,
`/api/search?q=…&limit=…`, `/api/entry/<id>`, and startup-enumerated
`/charts/<name>`).

| option | effect |
|---|---|
| `--host HOST` | loopback interface to bind (`127.0.0.1` default; only `127.0.0.1`, `localhost`, and `::1` are allowed — non-loopback hosts exit `2` with `BENCH_HOST_REFUSED`) |
| `--port PORT` | TCP port `0..65535` (default `8765`; invalid ports exit `2` with `BENCH_BAD_PORT`, bind failures exit `3` with `BENCH_BIND`) |
| `--no-open` | do not open the local URL in the default web browser on startup |

```bash
python -m rnd serve --port 8765 --no-open
```

## Writing

### `new "<title>"`

Scaffold `entries/<year>/<date>-<slug>.md` from the template and print its path.
Options: `--kind` (default `finding`), `--relevance` (default `reference`),
`--field` and `--tag` (repeatable), `--id`, `--date`. It refuses to overwrite an
existing file.

### `new-question "<title>"`

Scaffold one file under `questions/` and print its path. Options: `--field` and
`--tag` (repeatable), `--id`, `--date`, `--status open|investigating|answered|parked`
(default `open`) and `--answered-by CLAIM_ID` (repeatable). `--status answered`
needs at least one `--answered-by` naming a claim id that exists; otherwise the
command refuses and writes nothing.

### `change "<text>"`

Record one update as a changelog fragment under `changes/`, without touching the
version or `CHANGELOG.md`. `--level major|minor|patch|micro|nano` (default
`nano`). Fragment file names carry a random part, so two branches never collide.

### `sync [paths…]`

Rewrite every bound number in the given files or folders (default: entries,
questions, briefs and experiment notes) from the `experiments/<id>/results.json`
it names. `--check` changes nothing and exits 1 if any bound number differs.
See [Filing research](../filing-research/#binding-a-number-to-a-results-file).

### `reconcile <entry>`

For each `supersedes`, `contradicts` or `supports` relation in the entry's claims,
mark the older claim in its own file: `superseded-by` and state `superseded`,
`contradicted-by` and state `disputed` (unless already `superseded` or `wrong`,
keeping `[wrong]` as `[wrong]`), or `supported-by`, adding an id if the older
claim has none. It changes nothing else on that line and no other line, and
running it twice changes nothing. It refuses without writing if any file to read
or update has more than one real `## Claims` heading (`MULTIPLE_CLAIMS_HEADINGS`),
or if the line it is about to change is not the claim it read (`CLAIM_MISMATCH`).

### `check`

Validate every entry, question, changelog fragment, instrument and catalogue file
without touching the index. Options: `--errors-only` (suppress warnings), `--json`
(`{ok, entries, datapacks, errors, warnings, problems}`). Exits 1 on any error. See
[Filing research](../filing-research/) for the rules.

### `build`

Rebuild `rnd.db` from `entries/`, `questions/`, `instruments/`, `catalogs/`,
`experiments/`, and `datapacks/`. If any file has an error, the build halts and
the previous index is kept. Searches rebuild automatically when files change, so
you rarely need this.

### `bump [level]`

Raise the version and add a CHANGELOG section. With fragments under `changes/`
(written by `rnd change`), `bump` takes the highest level among them, moves the
version once, lists every fragment's text in one CHANGELOG section and deletes the
fragments: updates add a fragment, and the version moves once, in a release pull
request. With no fragments it works as described below. Versions have five
segments, `MAJOR.MINOR.PATCH.MICRO.NANO`:

| level | for |
|---|---|
| `major`, `minor`, `patch` | the `rnd` tool itself (semver meaning) |
| `micro` | a structural library change: a new experiment, catalogue or instrument family |
| `nano` (default) | an ordinary library update: entries filed or revised, results added |

A bump resets the segments after the one it raises (`1.0.0.0.9` → `micro` →
`1.0.0.1.0`). The CHANGELOG section lists the entries, instruments, experiments and
catalogues changed since the last `v*` tag, including uncommitted and untracked
files, plus any `--note` lines. `--dry-run` prints it without writing. Both
`mcptoolshop_rnd/__init__.py` and `CHANGELOG.md` are staged through temp files
in the same folder and swapped with `os.replace`, rolling back `__init__.py` if
the `CHANGELOG.md` swap fails; if a crash leaves `__init__.py` ahead of
`CHANGELOG.md`, re-running at the matching level completes it and re-running at
any other level refuses with `BAD_CHANGELOG` instead of creating a duplicate
bump. If a crash or unlink failure leaves `changes/*.md` fragments on disk after
both `__init__.py` and `CHANGELOG.md` have been updated, re-running `rnd bump`
sees that `__init__.py` matches the top released `CHANGELOG.md` section and
that the section already holds every fragment bullet, removes the leftover
fragments (or reports what would be removed under `--dry-run`), and exits
cleanly without creating a duplicate version bump. The command prints the
commit, tag and push to run next.

```bash
python -m rnd bump --note "Kev measured against hosted Jev"
python -m rnd bump micro --dry-run
```

### `catalog list|lanes|families|sync [name]`

Work with a mirrored catalogue (default `nvidia-skills`).

| action | effect |
|---|---|
| `list` | items, filterable by `--fit direct\|adjacent\|general`, `--family`, `--lane` |
| `lanes` | items grouped by upstream lane, with studio fit |
| `families` | items grouped by family |
| `sync` | re-pin the snapshot from upstream through your `gh` CLI login (short-circuits when the upstream commit SHA is unchanged unless `--force` is passed; reports `+added / -removed / ~changed` and stale `review.json` items) |

`catalog.json` is generated. Edit `review.json` to change fit or notes.

### `new-experiment <name>`

Scaffold `experiments/<name>/` with `README.md`, `experiment.json`, `data/`,
`results/`, `scripts/`, and a gitignored `staging/` folder. Options: `--title`
(defaults to `<name>`) and `--template` (a handbook page name, e.g.
`model-comparisons`). Exits `2` (`NEW_EXPERIMENT`) if the name is invalid, the
folder already exists, or the template is unknown.

### `runs [list|record]`

List recorded runs from `rnd.db`, or record one from a window's `outcome.json`
into `experiments/<name>/experiment.json` (see [Where data lives](../data-layout/)).

| action / option | effect |
|---|---|
| `list` (default) | filter with `--experiment`, `--venue rig\|colab\|runpod\|api`, `--cost-unit`, `--outcome`, `--pin SUBSTR` (repeatable), `--json` |
| `record` | requires `--experiment NAME` and `--from OUTCOME_JSON`; optional `--venue`, `--cost-unit`, `--date YYYY-MM-DD`, `--id`, `--projected-cost`, `--raw-manifest`, `--pin KEY=VALUE` (repeatable), `--replace` |

Errors: `RUNS_USAGE`, `OUTCOME_UNREADABLE` (exit `2`); `OUTCOME_SHAPE`,
`OUTCOME_CONFLICT`, `OUTCOME_MISSING`, `NO_RECORD`, `RECORD_INVALID`,
`RUN_EXISTS` (exit `1`).

### `collect [name]`

List collected experiments (`experiments/<name>/collect.json`) when `<name>` is
omitted, or run `experiments/<name>/extract.py` (or the module named in
`collect.json`) against pinned commits in a source clone (`--clone`, default
`../<sibling>`) to write trimmed public records under `experiments/<name>/`.
Pass `--check` to recompute without writing and exit `1` on drift, or `--json`
for machine-readable output. Errors: `COLLECT_NO_SPEC`, `COLLECT_BAD_SPEC`,
`COLLECT_NO_MODULE`, `COLLECT_NOT_PUBLIC`, `COLLECT_SOURCE_UNREADABLE`,
`COLLECT_SOURCE_CHANGED`, `COLLECT_NO_FUNCTION`, `COLLECT_TRIM_REFUSED`,
`COLLECT_NO_PROVENANCE`, `COLLECT_BAD_NAME`, `COLLECT_NO_CLONE`.

### `datapack list|build|verify [name]`

Work with bulk data packs hosted outside the library clone.

| action | effect |
|---|---|
| `list` | list data packs from `datapacks/<name>/datapack.json` (plus `hosted.json` if present); supports `--json` |
| `build <name> --source DIR` | read `datapacks/<name>/spec.json`, hash matching files under `--source`, and write `datapacks/<name>/datapack.json` |
| `verify <name> --copy DIR` | verify a downloaded copy at `--copy` against `datapacks/<name>/datapack.json`; exits `1` on mismatch; supports `--json` |

Errors: `USAGE`, `BAD_NAME`, `NO_SOURCE`, `NO_FILES`, `INVALID`, `UNREADABLE`.

### `raw ingest|private|verify|relicense [source]`

Manage external raw-data stores (`--public`, default `$RND_DATA` or `../rnd-data`;
`--private`, default `$RND_DATA_PRIVATE` or `../rnd-data-private`).

| action | effect |
|---|---|
| `ingest <folder> --prefix PREFIX` | ingest run outputs into `rnd-data` and `rnd-data-private` (files over 256 KB go to `blobs/` in `$RND_DATA_STORE_D` / `store.local.json`) |
| `private <folder> --as NAME` | ingest private files under `private/<NAME>` in `rnd-data-private` |
| `verify` | verify manifests and stores (`--run ID`, `--deep`, `--public-only`, `--json`); exits `1` if problems are found |
| `relicense --rules FILE --prefix PREFIX` | reapply `--rules` licence rules to existing manifests |

Additional options: `--reasons FILE`, `--rules FILE`, `--exclude GLOB`
(repeatable), `--link` (hard-link blobs; marks linked source files read-only),
`--update` (replace an already-ingested run whose source changed), and
`--dry-run` (plan and count without writing). Errors: `RAW_USAGE`,
`REASONS_SHAPE` (exit `2`); `STORE_LOCAL`, `NO_STORE_ROOT`, `RULES_*`,
`BLOB_CLASH`, `NO_HARDLINK`, `COPY_HASH`, `NOT_A_STORE`, `BAD_REASON`,
`RUN_CHANGED`, `PRIVATE_EXISTS`, `NO_RUNS`, `RAW_IO` (exit `1`).

### `layout baseline`

Write `docs/layout.json` recording files and experiment folders over the size
limits, experiments without `experiment.json`, and `private_allow` entries
(keeping existing reasons). Pass `--allow-growth` when intentionally expanding
the baseline in a reviewed change. Exits `1` on `BASELINE_INVALID` or
`BASELINE_GROWS`.

## Exit codes

| code | meaning |
|---|---|
| `0` | ok |
| `1` | invalid library files or check failure (`check`, `build`, `sync --check`, `collect --check`, `datapack verify`, `raw`, `runs record`, `layout baseline`) |
| `2` | usage error, or the thing asked for was not found |
| `3` | runtime failure: an external tool failed, or an unexpected error |

## Error shape

Errors go to stderr as a stable code, a message and a hint:

```
error: NOT_FOUND: no entry 'cuda-graph'
  hint: did you mean: 2026-10-07-cuda-graphs
```

| area | codes |
|---|---|
| library, index & CLI | `NO_LIBRARY`, `NOT_FOUND`, `EXISTS`, `BAD_ID`, `INDEX_INVALID`, `SQL_ERROR`, `UNREADABLE`, `INSTRUMENTS_PROTECTED` (a command that summarises outside content or writes state was pointed at `instruments/`), `MISSING_EXTRA` (an optional package is not installed), `INTERNAL`, `INTERRUPTED` |
| readouts | `READOUTS_MISSING`, `READOUTS_INDEX_INVALID`, `READOUTS_UNKNOWN_KB`, `READOUTS_NOT_FOUND`, `READOUTS_UNREADABLE` |
| release & changelog fragments | `BAD_VERSION`, `BAD_LEVEL`, `BAD_CHANGELOG`, `BAD_CHANGE`, `BAD_FRAGMENT` |
| git, `similar` & `digest` | `GIT_FAILED`, `UNKNOWN_REF`, `BAD_SINCE` |
| bound numbers (`sync`) | `BAD_BINDING`, `BAD_RESULTS`, `MISSING_KEY`, `BAD_FORMAT`, `BAD_VALUE`, `SYNC_MISMATCH` |
| claims & questions | `CLAIM_NOT_FOUND`, `CLAIM_MISMATCH`, `DUPLICATE_CLAIM_ID`, `MULTIPLE_CLAIMS_HEADINGS`, `SELF_RELATION`, `BAD_STATUS`, `BAD_ANSWERED_BY` |
| catalogues, `probe` & `watch` | catalogue sync codes, `PROBE_*`, `WATCH*` |
| `abmine` | `ABMINE_RECORD`, `ABMINE_EMPTY`, `ABMINE_LOG`, `ABMINE_ARM` |
| experiments, `runs` & `collect` | `NEW_EXPERIMENT`, `BASELINE_INVALID`, `BASELINE_GROWS`, `RUNS_USAGE`, `OUTCOME_*`, `NO_RECORD`, `RECORD_INVALID`, `RUN_EXISTS`, `NO_EXPERIMENT`, `COLLECT_*` |
| `datapack` & `raw` stores | `BAD_NAME`, `NO_SOURCE`, `NO_FILES`, `INVALID`, `RAW_*`, `REASONS_SHAPE`, `STORE_LOCAL`, `NO_STORE_ROOT`, `BLOB_CLASH`, `NO_HARDLINK`, `COPY_HASH`, `NOT_A_STORE`, `BAD_REASON`, `RUN_CHANGED`, `PRIVATE_EXISTS`, `NO_RUNS` |
| `bench` & `serve` | `BENCH_HOST_REFUSED`, `BENCH_BAD_PORT`, `BENCH_BIND` |
