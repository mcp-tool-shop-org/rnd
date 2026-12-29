"""rnd — the R&D seat's command line.

Exit codes: 0 ok · 1 invalid library files · 2 usage or not found ·
3 runtime failure (an external tool, or an unexpected error; --debug shows the traceback).
"""

import argparse
from collections import Counter
import contextlib
import difflib
import importlib
import inspect
import json
import os
import platform
import re
import sqlite3
import subprocess
import sys
import traceback
from datetime import date
from pathlib import Path

from . import __version__, abmine, bench, catalog, collect, datapack, digest, frontmatter, layout, model, numbers, probe, questions, rawdata, readouts, release, runs, similar, store, watch

SOURCE_ROOT = Path(__file__).resolve().parent.parent
SQL_DEFAULT_LIMIT = 1000
SQL_MAX_LIMIT = 5000


def is_library(path):
    """A library is a folder holding entries/ and instruments/."""
    return (path / "entries").is_dir() and (path / "instruments").is_dir()


def find_root(override=None, cwd=None):
    """--library, then $RND_ROOT, then the nearest library at or above cwd, then the source checkout."""
    explicit = override or os.environ.get("RND_ROOT")
    if explicit:
        return Path(explicit).resolve()
    here = Path(cwd or Path.cwd()).resolve()
    for d in (here, *here.parents):
        if is_library(d):
            return d
    return SOURCE_ROOT if is_library(SOURCE_ROOT) else None


ROOT = find_root()


def fail(code, message, hint="", exit_code=2):
    print(f"error: {code}: {message}", file=sys.stderr)
    if hint:
        print(f"  hint: {hint}", file=sys.stderr)
    return exit_code


def report(problems, quiet_warnings=False):
    for p in problems:
        if p.level == "error" or not quiet_warnings:
            print(str(p), file=sys.stderr)


class MissingExtraError(Exception):
    def __init__(self, module, extra):
        super().__init__(f"optional dependency {module!r} is not installed")
        self.code = "MISSING_EXTRA"
        self.hint = f'install the opt-in extra: pip install "mcptoolshop-rnd[{extra}]"'


def require_extra(module, extra):
    """Lazily import an opt-in extra's module, or fail with MISSING_EXTRA and an install hint."""
    try:
        return importlib.import_module(module)
    except ImportError as exc:
        raise MissingExtraError(module, extra) from exc


def _in_instruments(path):
    if ROOT is None or path is None:
        return False
    return Path(path).resolve().is_relative_to((ROOT / "instruments").resolve())


def _escape_like(value):
    return str(value).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _unique_sql_cols(cols):
    out = []
    used = set()
    remaining = Counter(cols)
    for col in cols:
        remaining[col] -= 1
        if col not in used:
            name = col
        else:
            n = 2
            while f"{col}_{n}" in used or remaining.get(f"{col}_{n}", 0) > 0:
                n += 1
            name = f"{col}_{n}"
        used.add(name)
        out.append(name)
    return out


def _validate_datapack_dir(target):
    if not isinstance(target, str) or not layout.NAME_RE.match(target):
        return None, fail(
            "BAD_NAME",
            f"data pack name {target!r} is not valid",
            "use lower-case letters, digits, '.', '_' and '-' (no path separators or '..')",
        )
    packs_root = (ROOT / datapack.DIR).resolve()
    pack_dir = (packs_root / target).resolve()
    if pack_dir.parent != packs_root:
        return None, fail(
            "BAD_NAME",
            f"data pack name {target!r} escapes {datapack.DIR}/",
            f"pass a pack folder name under {datapack.DIR}/",
        )
    return pack_dir, 0


def _is_db_corruption_error(exc):
    if not isinstance(exc, sqlite3.DatabaseError):
        return False
    msg = str(exc).lower()
    return (
        "malformed" in msg
        or "corrupt" in msg
        or "not a database" in msg
        or "no such table" in msg
        or "no such module" in msg
    )


def _fail_db_error(target, exc, *, write=False):
    if store.is_locked_error(exc):
        return fail(
            "DB_LOCKED",
            f"index {target} is locked or busy: {exc}",
            "wait for the other process to finish or close it, or pass a different path with --db / $RND_DB",
            3,
        )
    if _is_db_corruption_error(exc):
        return fail(
            "INDEX_INVALID",
            f"index {target} is corrupt or unreadable: {exc}",
            "run `rnd build` to rebuild the index",
            1,
        )
    verb = "cannot write index" if write else "cannot open or read index"
    if isinstance(exc, OSError):
        hint = "pass a writable file path to --db or $RND_DB (not a directory)"
    else:
        hint = "check file permissions and disk health, or run `rnd build` (or pass --db / $RND_DB)"
    return fail("DB_ERROR", f"{verb} {target}: {exc}", hint, 2)


@contextlib.contextmanager
def open_db(args):
    target = args.db or store.default_db(ROOT)
    if _in_instruments(target):
        sys.exit(fail("INSTRUMENTS_PROTECTED", f"refusing to write index under instruments/: {target}",
                      "instrument files are edited only by the R&D seat in a reviewed diff"))
    try:
        con, problems = store.connect(ROOT, args.db)
    except (sqlite3.Error, OSError) as exc:
        sys.exit(_fail_db_error(target, exc))
    report(problems, quiet_warnings=True)
    if con is None:
        sys.exit(fail("INDEX_INVALID", "the index could not be built", "run `rnd check` to see every problem", 1))
    if any(p.level == "error" for p in problems):
        print("warning: files have errors; showing the last good index (run `rnd check`)", file=sys.stderr)
    try:
        yield con
    except sqlite3.Error as exc:
        sys.exit(_fail_db_error(target, exc))
    finally:
        con.close()


def _wants_json(args):
    return bool(getattr(args, "json", False) or getattr(args, "top_json", False))


def emit(args, data, text_fn):
    if _wants_json(args):
        print(json.dumps(data, indent=1, ensure_ascii=False, default=str))
    else:
        text_fn(data)


def _col_width(rows, key, *, default=0, ceiling=80):
    return min(ceiling, max((len(str(r.get(key) or "")) for r in rows), default=default))


def _wrap_items(prefix, items, width=80, indent="  "):
    if not items:
        return prefix.rstrip()
    lines = []
    line = prefix
    for idx, item in enumerate(items):
        piece = item if idx == len(items) - 1 else f"{item},"
        sep = " " if not line.endswith(" ") else ""
        if len(line) + len(sep) + len(piece) > width and line.strip() != prefix.strip():
            lines.append(line.rstrip())
            line = f"{indent}{piece}"
        else:
            line = f"{line}{sep}{piece}"
    if line.strip():
        lines.append(line.rstrip())
    return "\n".join(lines)


def _print_fields_tags(d):
    parts = []
    if d.get("fields"):
        parts.append(f"fields: {', '.join(d['fields'])}")
    if d.get("tags"):
        parts.append(f"tags: {', '.join(d['tags'])}")
    if parts:
        print("   ".join(parts))


def _format_fits(fits):
    order = {k: i for i, k in enumerate(catalog.FITS)}
    parts = [
        f"{'unreviewed' if k == '-' else k} {n}"
        for k, n in sorted(
            fits.items(),
            key=lambda kv: (order.get(kv[0], len(order) + (1 if kv[0] == "-" else 0)), kv[0]),
        )
    ]
    return ", ".join(parts) or "-"


# ---------------------------------------------------------------- commands

_ENV_KEYS = (
    "RND_ROOT",
    "RND_DB",
    "RND_NO_USAGE",
    "RND_DATA",
    "RND_DATA_PRIVATE",
    "RND_READOUTS",
    "RND_WATCH_STATE",
)


def _probe_git():
    try:
        proc = subprocess.run(
            ["git", "--version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return False, None
    out = (proc.stdout or "").strip()
    if proc.returncode == 0 and out:
        return True, out
    return False, None


def self_check_report(library_override=None, db_override=None, cwd=None):
    """Read-only environment, library, and SQLite/FTS5 index health probe (never writes to disk)."""
    py_ver = platform.python_version()
    py_ok = sys.version_info >= (3, 10)
    fts5_ok = store.probe_fts5()
    git_ok, git_ver = _probe_git()

    if library_override:
        explicit_source = "--library"
        lib_root = find_root(library_override)
    elif os.environ.get("RND_ROOT"):
        explicit_source = "$RND_ROOT"
        lib_root = Path(os.environ["RND_ROOT"]).resolve()
    else:
        explicit_source = None
        lib_root = find_root(cwd=cwd) if cwd is not None else ROOT

    lib_valid = lib_root is not None and is_library(lib_root)
    library_info = {
        "path": str(lib_root) if lib_root is not None else None,
        "valid": lib_valid,
        "source": explicit_source or ("auto" if lib_root is not None else None),
    }

    explicit_db = db_override or os.environ.get("RND_DB")
    if explicit_db:
        index_info = store.inspect_db(lib_root if lib_valid else None, explicit_db)
    elif lib_valid:
        index_info = store.inspect_db(lib_root)
    else:
        index_info = store.inspect_db(None, None)

    rnd_data_path = (
        runs.rnd_data_root(lib_root)
        if lib_valid
        else (Path(os.environ["RND_DATA"]) if os.environ.get("RND_DATA") else None)
    )
    rnd_private_path = (
        layout.private_root(lib_root)
        if lib_valid
        else (Path(os.environ["RND_DATA_PRIVATE"]) if os.environ.get("RND_DATA_PRIVATE") else None)
    )
    readouts_path = readouts.root_dir()
    watch_state_path = Path(os.environ.get("RND_WATCH_STATE") or Path.home() / ".rnd" / "watch-state.json")

    siblings = {
        "rnd_data": {
            "path": str(rnd_data_path) if rnd_data_path is not None else None,
            "exists": rnd_data_path.is_dir() if rnd_data_path is not None else False,
        },
        "rnd_data_private": {
            "path": str(rnd_private_path) if rnd_private_path is not None else None,
            "exists": rnd_private_path.is_dir() if rnd_private_path is not None else False,
        },
        "readouts": {
            "path": str(readouts_path),
            "exists": readouts_path.is_dir(),
        },
        "watch_state": {
            "path": str(watch_state_path),
            "exists": watch_state_path.is_file(),
        },
    }
    env = {k: os.environ.get(k) for k in _ENV_KEYS}

    issues = []
    if not py_ok:
        issues.append(f"Python >= 3.10 required (found {py_ver})")
    if not fts5_ok:
        issues.append("SQLite FTS5 extension is unavailable")
    if explicit_source is not None and not lib_valid:
        issues.append(f"invalid library path from {explicit_source}: {lib_root}")
    if index_info["locked"]:
        issues.append(f"index is locked or busy: {index_info['path']}")
    elif index_info["exists"] and not index_info["valid"]:
        issues.append(f"index is corrupt or invalid: {index_info['path']}")

    return {
        "tool": "rnd",
        "version": __version__,
        "python_version": py_ver,
        "sqlite_version": sqlite3.sqlite_version,
        "fts5_available": fts5_ok,
        "git_available": git_ok,
        "git_version": git_ver,
        "library": library_info,
        "index": index_info,
        "siblings": siblings,
        "env": env,
        "issues": issues,
        "ok": not issues,
    }


def cmd_self_check(args):
    rep = self_check_report(library_override=args.library, db_override=args.db)

    def text(d):
        status = "OK" if d["ok"] else "FAIL"
        print(f"{d['tool']} {d['version']} self-check: {status}")
        print(f"  python:   {d['python_version']}")
        fts_txt = "fts5 ok" if d["fts5_available"] else "fts5 MISSING"
        print(f"  sqlite:   {d['sqlite_version']} ({fts_txt})")
        git_txt = d["git_version"] if d["git_available"] else "not found"
        print(f"  git:      {git_txt}")
        lib = d["library"]
        if lib["path"]:
            lib_state = "valid" if lib["valid"] else "INVALID"
            print(f"  library:  {lib['path']} ({lib_state}, {lib['source']})")
        else:
            print("  library:  none (outside library)")
        idx = d["index"]
        if idx["path"]:
            if idx["locked"]:
                idx_state = "LOCKED"
            elif not idx["exists"]:
                idx_state = "missing (not built yet)"
            elif not idx["valid"]:
                idx_state = "CORRUPT"
            elif idx.get("schema_outdated"):
                idx_state = "stale (schema outdated; run `rnd build`)"
            elif idx["fresh"] is True:
                idx_state = "valid, fresh"
            elif idx["fresh"] is False:
                idx_state = "valid, stale"
            else:
                idx_state = "valid"
            print(f"  index:    {idx['path']} ({idx_state})")
        else:
            print("  index:    none")
        for name, info in d["siblings"].items():
            mark = "present" if info["exists"] else "absent"
            print(f"  sibling:  {name:<16} {info['path'] or '-'} ({mark})")
        for issue in d["issues"]:
            print(f"  issue:    {issue}")

    emit(args, rep, text)
    return 0 if rep["ok"] else 1


def _build_index(args):
    target = args.db or store.default_db(ROOT)
    if _in_instruments(target):
        return None, fail("INSTRUMENTS_PROTECTED", f"refusing to write index under instruments/: {target}",
                          "instrument files are edited only by the R&D seat in a reviewed diff")
    try:
        counts, problems = store.build(ROOT, args.db)
    except (sqlite3.Error, OSError) as exc:
        return None, _fail_db_error(target, exc, write=True)
    report(problems)
    if counts is None:
        return None, fail("INDEX_INVALID", "build halted on errors; the previous index was kept",
                          "fix the files named above, then rebuild", 1)
    warnings = sum(p.level == "warning" for p in problems)
    return (counts, warnings), 0


def _build_summary(counts, warnings):
    return (f"built rnd.db: {counts['entries']} entries, {counts['questions']} questions, {counts['catalogs']} catalogues "
            f"({counts['catalog_items']} items), {counts['experiments']} experiment records, {counts['runs']} runs, "
            f"{counts['files']} files, {warnings} warnings")


def cmd_build(args):
    res, code = _build_index(args)
    if res is None:
        return code
    counts, warnings = res
    print(_build_summary(counts, warnings))
    return 0


def cmd_check(args):
    entries, problems = model.load_all(ROOT)
    _, frag_problems = release.load_fragments(ROOT)
    problems.extend(model.Problem("error", where, msg) for where, msg in frag_problems)
    problems.extend(numbers.check_all(ROOT, entries))
    known_claim_ids = {c["id"] for e in entries for c in e.claims if c["id"]}
    _, q_problems = questions.load_all(ROOT, known_claim_ids=known_claim_ids)
    problems.extend(q_problems)
    for d in catalog.catalog_dirs(ROOT):
        _, _, cat_problems = catalog.load(d)
        problems.extend(model.Problem("warning" if "no catalog.json" in p else "error", d.name, p)
                        for p in cat_problems)
    problems.extend(model.Problem("error", f"datapacks/{name}", msg) for name, msg in datapack.check_all(ROOT))
    require_private = bool(getattr(args, "require_private", False))
    problems.extend(model.Problem(level, where, msg)
                    for level, where, msg in layout.check(
                        ROOT, registry_ids=layout.registry_ids(ROOT), require_private=require_private))
    errors = sum(p.level == "error" for p in problems)
    warnings = len(problems) - errors
    packs = len(datapack.manifests(ROOT))
    errors_only = bool(getattr(args, "errors_only", False))
    shown_problems = [p for p in problems if p.level == "error"] if errors_only else problems
    payload = {
        "ok": errors == 0,
        "entries": len(entries),
        "datapacks": packs,
        "errors": errors,
        "warnings": warnings,
        "problems": [{"level": p.level, "path": p.path, "message": p.message} for p in shown_problems],
    }

    def text(d):
        report(shown_problems)
        packs_txt = f" and {d['datapacks']} data packs" if d["datapacks"] else ""
        print(f"checked {d['entries']} entries{packs_txt}: {d['errors']} errors, {d['warnings']} warnings")

    emit(args, payload, text)
    return 1 if errors else 0


def cmd_search(args):
    if args.limit < 1:
        return fail("USAGE", "--limit must be at least 1", "pass a positive integer, e.g. --limit 10")
    if args.entries_only and args.catalog_only:
        return fail("USAGE", "--entries-only and --catalog-only cannot be used together",
                    "pass at most one of --entries-only or --catalog-only")
    if args.catalog_only and (
        args.kind or args.field or args.relevance or args.tag or args.since or args.until
    ):
        return fail(
            "USAGE",
            "--catalog-only cannot be combined with --kind, --field, --relevance, --tag, --since, or --until",
            "drop --catalog-only, or use `rnd catalog list` with --family/--fit/--lane",
        )
    if args.raw and args.exact:
        return fail("USAGE", "--exact and --raw cannot be used together",
                    "drop --raw for exact case-sensitive whole-word matching, or drop --exact for raw FTS5 syntax")
    since, until, _, rc = _parse_query_filters(args)
    if rc:
        return rc
    query_str = " ".join(args.query)
    include_questions = not args.catalog_only and not args.relevance and args.kind in (None, "question")
    with open_db(args) as con:
        try:
            ents, items = store.search(
                con,
                query_str,
                limit=args.limit,
                raw=args.raw,
                kind=args.kind,
                field=args.field,
                catalogs=not args.entries_only,
                entries=not args.catalog_only,
                exact=args.exact,
                relevance=args.relevance,
                tag=args.tag,
                since=since,
                until=until,
            )
            qs = (
                store.search_questions(
                    con,
                    query_str,
                    limit=args.limit,
                    raw=args.raw,
                    field=args.field,
                    exact=args.exact,
                    tag=args.tag,
                    since=since,
                    until=until,
                )
                if include_questions
                else []
            )
        except sqlite3.OperationalError as exc:
            msg = str(exc).lower()
            if store.is_locked_error(exc) or "disk i/o" in msg:
                raise
            if (not args.raw or "malformed" in msg or "corrupt" in msg
                    or "not a database" in msg or "no such table" in msg or "no such module" in msg):
                return fail("INDEX_INVALID", str(exc), "run `rnd build` to rebuild the index", 1)
            return fail(
                "QUERY_INVALID",
                str(exc),
                'quote terms with hyphens or colons (e.g. "cuda-graphs"), or drop --raw to search plain words',
            )
        except sqlite3.DatabaseError as exc:
            return fail("INDEX_INVALID", str(exc), "run `rnd build` to rebuild the index", 1)

    for r in ents + items + qs:
        r["snip"] = " ".join(r["snip"].replace("#", " ").split())
    if not ents and not items and not qs:
        store.record_search_miss(ROOT, query_str, args.db)

    def text(_):
        if ents:
            print(f"Entries ({len(ents)})")
            for r in ents:
                print(f"  {r['id']}  [{r['kind']}/{r['relevance']}] {r['title']}")
                print(f"      {r['snip'].strip()}")
                for fc in r.get("flagged_claims", []):
                    by_txt = ", ".join(
                        f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"] for b in fc["by"]
                    )
                    cid = fc["id"] or "claim"
                    fc_text = model.truncate_text(model.strip_binding_comments(fc["text"]), 90)
                    if fc["state"] == "superseded":
                        print(f"      ! [superseded] {cid}: {fc_text} — replaced by {by_txt or 'unlinked'}")
                    else:
                        tail = f" — contradicted by {by_txt}" if by_txt else ""
                        print(f"      ! [disputed] {cid}: {fc_text}{tail}")
        if qs:
            print(f"Questions ({len(qs)})")
            for q_row in qs:
                ans = f" (answered by {', '.join(q_row['answered_by'])})" if q_row["answered_by"] else ""
                print(f"  {q_row['id']}  [question/{q_row['status']}] {q_row['title']}{ans}")
                print(f"      {q_row['snip'].strip()}")
        if items:
            print(f"Catalogue items ({len(items)})")
            for r in items:
                fit = f" fit:{r['fit']}" if r["fit"] else ""
                print(f"  {r['catalog']}:{r['name']}  ({r['family']}{fit})")
                print(f"      {r['snip'].strip()}")
        if not ents and not items and not qs:
            print("no matches")
    emit(args, {"entries": ents, "catalog_items": items, "questions": qs}, text)
    return 0


def _read_markdown_body(path, fallback_body=""):
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return (fallback_body or "").strip()
    try:
        _, body = frontmatter.split(raw)
    except frontmatter.FrontmatterError:
        return (fallback_body or "").strip()
    return body.strip()


def cmd_show(args):
    with open_db(args) as con:
        row = con.execute("SELECT * FROM entries WHERE id = ?", (args.id,)).fetchone()
        if row is None:
            item = None
            if ":" in args.id:
                cat, name = args.id.split(":", 1)
                item = con.execute("SELECT * FROM catalog_items WHERE catalog=? AND name=?", (cat, name)).fetchone()
            if item is not None:
                data = dict(item)

                def cat_item_text(d):
                    pairs = [
                        (k, f"{v:,}" if k == "bytes" and isinstance(v, int) and not isinstance(v, bool) else str(v))
                        for k, v in d.items()
                        if v is not None and v != ""
                    ]
                    key_w = max((len(k) for k, _ in pairs), default=0)
                    print("\n".join(f"{k:>{key_w}}: {v}" for k, v in pairs))

                emit(args, data, cat_item_text)
                return 0
            qrow = con.execute("SELECT * FROM questions WHERE id = ?", (args.id,)).fetchone()
            if qrow is not None:
                qdata = dict(qrow)
                qdata["fields"] = json.loads(qdata["fields"] or "[]")
                qdata["tags"] = json.loads(qdata["tags"] or "[]")
                qdata["answered_by"] = json.loads(qdata["answered_by"] or "[]")

                def qtext(d):
                    print(f"{d['title']}\n{d['id']} · question · status:{d['status']} · {d['date']} · {d['path']}")
                    _print_fields_tags(d)
                    if d["answered_by"]:
                        print(f"answered_by: {', '.join(d['answered_by'])}")
                    print()
                    print(_read_markdown_body(ROOT / d["path"], d.get("body", "")))
                emit(args, qdata, qtext)
                return 0
            esc_id = _escape_like(args.id)
            if ":" in args.id:
                cat, name = args.id.split(":", 1)
                esc_name = _escape_like(name)
                hits = [r[0] for r in con.execute(
                    "SELECT catalog || ':' || name FROM catalog_items "
                    "WHERE (catalog || ':' || name) LIKE ? ESCAPE '\\' "
                    "ORDER BY catalog, name LIMIT 5",
                    (f"%{esc_id}%",))]
                if len(hits) < 5 and name:
                    for r in con.execute(
                        "SELECT catalog || ':' || name FROM catalog_items "
                        "WHERE catalog = ? AND name LIKE ? ESCAPE '\\' "
                        "ORDER BY name LIMIT 5",
                        (cat, f"%{esc_name}%"),
                    ):
                        if r[0] not in hits:
                            hits.append(r[0])
                        if len(hits) >= 5:
                            break
                if not hits:
                    cat_candidates = [r[0] for r in con.execute(
                        "SELECT catalog || ':' || name FROM catalog_items ORDER BY catalog, name")]
                    hits = difflib.get_close_matches(args.id, cat_candidates, n=5, cutoff=0.6)
                fallback = f"try `rnd catalog list {cat}` or `rnd search <words>`" if cat else "try `rnd search <words>`"
                return fail("NOT_FOUND", f"no catalogue item {args.id!r}",
                            f"did you mean: {', '.join(hits)}" if hits else fallback)
            hits = [r[0] for r in con.execute(
                "SELECT id FROM entries WHERE id LIKE ? ESCAPE '\\' "
                "UNION SELECT id FROM questions WHERE id LIKE ? ESCAPE '\\' "
                "UNION SELECT catalog || ':' || name FROM catalog_items "
                "WHERE (catalog || ':' || name) LIKE ? ESCAPE '\\' LIMIT 5",
                (f"%{esc_id}%", f"%{esc_id}%", f"%{esc_id}%"))]
            if not hits:
                candidates = [r[0] for r in con.execute(
                    "SELECT id FROM entries "
                    "UNION SELECT id FROM questions "
                    "UNION SELECT catalog || ':' || name FROM catalog_items")]
                hits = difflib.get_close_matches(args.id, candidates, n=5, cutoff=0.6)
            return fail("NOT_FOUND", f"no entry {args.id!r}",
                        f"did you mean: {', '.join(hits)}" if hits else "try `rnd search <words>`")
        data = dict(row)
        data["fields"], data["tags"] = json.loads(data["fields"]), json.loads(data["tags"])
        data["extra"] = json.loads(data["extra"])
        data["sources"] = [dict(r) for r in con.execute(
            "SELECT tier, url, label FROM sources WHERE entry_id=? ORDER BY ord", (args.id,))]
        claims = []
        for r in con.execute("SELECT id, state, confidence, text, via, relations FROM claims WHERE entry_id=? ORDER BY ord",
                             (args.id,)):
            cd = dict(r)
            rels = json.loads(cd["relations"] or "{}")
            cd["relations"] = rels
            if cd["state"] == "superseded":
                cd["replaced_by"] = [
                    {"id": tid, "entry_id": (con.execute("SELECT entry_id FROM claims WHERE id=?", (tid,)).fetchone() or [""])[0]}
                    for tid in rels.get("superseded-by", [])
                ]
            if cd["state"] == "disputed":
                cd["contradicted_by"] = [
                    {"id": tid, "entry_id": (con.execute("SELECT entry_id FROM claims WHERE id=?", (tid,)).fetchone() or [""])[0]}
                    for tid in rels.get("contradicted-by", [])
                ]
            claims.append(cd)
        data["claims"] = claims
        data["linked_from"] = [r[0] for r in con.execute("SELECT src FROM links WHERE dst=?", (args.id,))]

    def text(d):
        print(f"{d['title']}\n{d['id']} · {d['kind']} · relevance:{d['relevance']} · {d['date']} · {d['path']}")
        _print_fields_tags(d)
        if d["linked_from"]:
            print(f"linked from: {', '.join(d['linked_from'])}")
        for c in d["claims"]:
            cid = c["id"] or "claim"
            claim_text = model.strip_binding_comments(c["text"])
            if c["state"] == "superseded":
                by_txt = ", ".join(
                    f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"]
                    for b in c.get("replaced_by", [])
                )
                print(f"! [superseded] {cid}: {claim_text} — replaced by {by_txt or 'unlinked'}")
            elif c["state"] == "disputed":
                by_txt = ", ".join(
                    f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"]
                    for b in c.get("contradicted_by", [])
                )
                tail = f" — contradicted by {by_txt}" if by_txt else ""
                print(f"! [disputed] {cid}: {claim_text}{tail}")
        print()
        print(_read_markdown_body(ROOT / d["path"], d.get("body", "")))
    emit(args, data, text)
    return 0


def _parse_query_filters(args):
    since = getattr(args, "since", None)
    until = getattr(args, "until", None)
    limit = getattr(args, "limit", None)
    for flag, val in (("--since", since), ("--until", until)):
        if val is None:
            continue
        if not model.DATE_RE.match(val):
            return None, None, None, fail(
                "BAD_DATE",
                f"{flag} {val!r} must be YYYY-MM-DD",
                f"pass {flag} as YYYY-MM-DD, e.g. 2026-02-03",
            )
        try:
            date.fromisoformat(val)
        except ValueError:
            return None, None, None, fail(
                "BAD_DATE",
                f"{flag} {val!r} is not a valid calendar date",
                f"pass a valid YYYY-MM-DD calendar date for {flag}",
            )
    if since is not None and until is not None and since > until:
        return None, None, None, fail(
            "BAD_DATE",
            f"--since ({since}) must be on or before --until ({until})",
            "adjust --since and --until so --since <= --until",
        )
    if limit is not None and limit < 1:
        return None, None, None, fail(
            "BAD_LIMIT",
            "--limit must be at least 1",
            "pass a positive integer, e.g. --limit 20",
        )
    return since, until, limit, 0


def cmd_list(args):
    since, until, limit, rc = _parse_query_filters(args)
    if rc:
        return rc
    sql, params = "SELECT id, title, kind, relevance, date, status FROM entries WHERE 1=1", []
    for col, val in (("kind", args.kind), ("relevance", args.relevance), ("status", args.status)):
        if val:
            sql += f" AND {col} = ?"
            params.append(val)
    if args.field:
        sql += " AND id IN (SELECT entry_id FROM entry_fields WHERE field = ?)"
        params.append(args.field)
    if args.tag:
        sql += " AND id IN (SELECT entry_id FROM entry_tags WHERE tag = ?)"
        params.append(args.tag)
    if since is not None:
        sql += " AND date >= ?"
        params.append(since)
    if until is not None:
        sql += " AND date <= ?"
        params.append(until)
    sql += " ORDER BY date DESC, id"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    with open_db(args) as con:
        rows = [dict(r) for r in con.execute(sql, params)]

    def text(rs):
        id_w = max((len(str(r.get("id") or "")) for r in rs), default=44)
        for r in rs:
            print(f"{r['date']}  {r['id']:<{id_w}} [{r['kind']}/{r['relevance']}] {r['title']}")
        print(f"{len(rs)} entries")
    emit(args, rows, text)
    return 0


def cmd_tools(args):
    rows = []
    with open_db(args) as con:
        for r in con.execute("SELECT id, title, extra, relevance_note FROM entries WHERE kind='instrument' ORDER BY id"):
            extra = json.loads(r["extra"])
            if args.status and extra.get("instrument_status") != args.status:
                continue
            rows.append({"id": r["id"], "title": r["title"], **extra})

    def text(rs):
        for r in rs:
            print(f"{r['id']:<22} {r.get('instrument_status', ''):<8} {r['title']}")
            print(f"    invoke: {r.get('invoke', '')}")
            if r.get("when"):
                print(f"    when:   {r['when']}")
        print(f"{len(rs)} instruments")
    emit(args, rows, text)
    return 0


def cmd_stats(args):
    with open_db(args) as con:
        def q(sql):
            return [tuple(r) for r in con.execute(sql)]
        built_rows = q("SELECT value FROM meta WHERE key='built_at'")
        data = {
            "built_at": built_rows[0][0] if built_rows else "unknown",
            "entries": q("SELECT count(*) FROM entries")[0][0],
            "questions": q("SELECT count(*) FROM questions")[0][0],
            "by_kind": q("SELECT kind, count(*) FROM entries GROUP BY kind ORDER BY 2 DESC"),
            "by_relevance": q("SELECT relevance, count(*) FROM entries GROUP BY relevance ORDER BY 2 DESC"),
            "by_field": q("SELECT field, count(*) FROM entry_fields GROUP BY field ORDER BY 2 DESC, 1"),
            "sources_by_tier": q("SELECT tier, count(*) FROM sources GROUP BY tier ORDER BY 2 DESC"),
            "claims_by_confidence": q("SELECT confidence, count(*) FROM claims GROUP BY confidence ORDER BY 2 DESC"),
            "catalogs": q("SELECT name, count, substr(ref,1,12), synced_at FROM catalogs"),
        }
    if getattr(args, "usage", False):
        data["usage"] = store.read_search_misses(ROOT, args.db)

    def text(d):
        print(f"index built {d['built_at']} · {d['entries']} entries · {d['questions']} questions")
        for key in ("by_kind", "by_relevance", "by_field", "sources_by_tier", "claims_by_confidence"):
            print(_wrap_items(f"{key}: ", [f"{k} {n}" for k, n in d[key]]))
        for name, count, ref, synced in d["catalogs"]:
            print(f"catalogue {name}: {count} items @ {ref} (synced {synced})")
        if "usage" in d:
            u = d["usage"]
            print(f"search misses ({u['path']}): {u['misses']}")
            for m in u["top_misses"]:
                print(f"  {m['count']:>4}  {m['query']}")
    emit(args, data, text)
    return 0


def slugify(text):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", text.lower())).strip("-")[:60]


def cmd_new(args):
    today = args.date if args.date is not None else date.today().isoformat()
    if not model.DATE_RE.match(today):
        return fail("BAD_DATE", f"date {today!r} must be YYYY-MM-DD", "pass a valid date like 2026-02-03")
    try:
        date.fromisoformat(today)
    except ValueError:
        return fail("BAD_DATE", f"date {today!r} is not a valid calendar date", "pass a valid YYYY-MM-DD date")
    title_clean = " ".join((args.title or "").strip().splitlines()).strip()
    if not title_clean:
        return fail("BAD_TITLE", "title must not be empty", 'rnd new "Entry title"')
    slug = args.id or f"{today}-{slugify(title_clean) or 'entry'}"
    if not model.ID_RE.match(slug):
        return fail("BAD_ID", f"id {slug!r} is not valid", "use lower-case letters, digits and '-'")
    root_res = ROOT.resolve()
    folder = (root_res / ("instruments" if args.kind == "instrument" else f"entries/{today[:4]}")).resolve()
    path = (folder / f"{slug}.md").resolve()
    if path.parent != folder or not path.is_relative_to(folder):
        return fail("BAD_ID", f"id {slug!r} escapes target directory", "use lower-case letters, digits and '-'")
    if path.exists():
        return fail("EXISTS", f"{path.relative_to(root_res).as_posix()} already exists", "pick another title or --id")
    field_list = [str(f).strip() for f in (args.field or ["general"]) if str(f).strip()] or ["general"]
    tag_list = [str(t).strip() for t in (args.tag or []) if str(t).strip()]
    tpl_path = root_res / "entries" / "_template.md"
    try:
        template = tpl_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return fail("TEMPLATE_MISSING", "missing entries/_template.md",
                    "restore entries/_template.md in the library checkout", exit_code=1)
    except (OSError, UnicodeDecodeError) as exc:
        return fail("TEMPLATE_MISSING", f"cannot read entries/_template.md: {exc}",
                    "check permissions and UTF-8 encoding on entries/_template.md", exit_code=1)
    subs = {
        "{{id}}": slug,
        "{{title}}": questions._yaml_scalar(title_clean),
        "{{date}}": today,
        "{{kind}}": args.kind,
        "{{relevance}}": args.relevance,
        "{{fields}}": ", ".join(questions._yaml_inline_scalar(f) for f in field_list),
        "{{tags}}": ", ".join(questions._yaml_inline_scalar(t) for t in tag_list),
    }
    text = re.sub("|".join(re.escape(k) for k in subs), lambda m: subs[m.group(0)], template)
    folder.mkdir(parents=True, exist_ok=True)
    release._atomic_write_bytes(path, text.encode("utf-8"))
    print(path.relative_to(root_res).as_posix())
    return 0


def cmd_new_experiment(args):
    try:
        written = layout.new_experiment(ROOT, args.name, args.title or args.name, args.template)
    except ValueError as exc:
        return fail("NEW_EXPERIMENT", str(exc), "pick another name, or a template from `ls site/src/content/docs/handbook`")
    for path in written:
        print(path)
    print(f"experiments/{args.name}/staging/ (gitignored: build data packs from here)")
    return 0


def cmd_layout(args):
    """Write the baseline: every file and folder over the limits today, every folder without a record, and every
    published file whose name looks private. Reasons already given in private_allow are kept."""
    old, problems = layout.load_baseline(ROOT)
    problems = [m for m in problems if "needs a reason" not in m]  # filling reasons in is what a rerun is for
    if problems:
        report([model.Problem("error", layout.BASELINE, m) for m in problems])
        return fail("BASELINE_INVALID", f"{layout.BASELINE} can't be read", "fix or remove it, then rerun", 1)
    try:
        new = layout.baseline(ROOT)
    except layout.LayoutError as exc:
        return fail("GIT_FAILED", str(exc), "fix the git repository state before updating the layout baseline", 3)
    for path in new["private_allow"]:
        old_why = old["private_allow"].get(path, "")
        new["private_allow"][path] = old_why if isinstance(old_why, str) else ""
    # Entries added by hand (a page that documents the tag) stay while their file exists.
    for path, why in old["private_allow"].items():
        if path not in new["private_allow"] and isinstance(why, str) and (ROOT / path).is_file():
            new["private_allow"][path] = why
    new["private_allow"] = dict(sorted(new["private_allow"].items()))
    grew = [
        p for p, n in new["files"].items()
        if p not in old["files"]
        or not isinstance(old["files"][p], int)
        or isinstance(old["files"][p], bool)
        or n > old["files"][p]
    ]
    grew += [
        e for e, n in new["experiments"].items()
        if e not in old["experiments"]
        or not isinstance(old["experiments"][e], int)
        or isinstance(old["experiments"][e], bool)
        or n > old["experiments"][e]
    ]
    if old["files"] or old["experiments"]:
        if grew and not args.allow_growth:
            return fail("BASELINE_GROWS", f"the baseline would grow: {', '.join(grew[:5])}{' ...' if len(grew) > 5 else ''}",
                        "move the data out, or pass --allow-growth and give the reason in the PR", 1)
    target = ROOT / layout.BASELINE
    target.parent.mkdir(parents=True, exist_ok=True)
    release._atomic_write_bytes(target, (json.dumps(new, indent=1, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))
    unreasoned = [p for p, why in new["private_allow"].items() if not why]
    print(f"wrote {layout.BASELINE}: {len(new['files'])} files and {len(new['experiments'])} experiments over the "
          f"limits, {len(new['no_record'])} experiments without a record, {len(new['private_allow'])} private-looking "
          f"names ({len(unreasoned)} still need a reason)")
    return 0


def cmd_catalog(args):
    if args.action == "sync":
        log_fn = (lambda msg: print(msg, file=sys.stderr)) if _wants_json(args) else print
        old_snap = None
        review_doc = None
        if hasattr(catalog, "diff_snapshots"):
            cat_dir = ROOT / "catalogs" / args.name
            for fname, target_name in (("catalog.json", "snap"), ("review.json", "review")):
                fpath = cat_dir / fname
                if fpath.is_file():
                    with contextlib.suppress(OSError, UnicodeDecodeError, json.JSONDecodeError):
                        loaded = json.loads(fpath.read_text(encoding="utf-8"))
                        if isinstance(loaded, dict):
                            if target_name == "snap":
                                old_snap = loaded
                            else:
                                review_doc = loaded
        sync_kwargs = {"log": log_fn}
        if getattr(args, "force", False) and "force" in inspect.signature(catalog.sync).parameters:
            sync_kwargs["force"] = True
        try:
            snap = catalog.sync(ROOT, args.name, **sync_kwargs)
        except catalog.CatalogError as exc:
            return fail(exc.code, str(exc), exc.hint, 3)
        res, code = _build_index(args)
        if res is None:
            return code
        counts, warnings = res
        payload = {
            "catalog": args.name,
            "ref": snap.get("ref", ""),
            "items": len(snap.get("items", [])),
            "unparsed": len(snap.get("unparsed", [])),
            "counts": counts,
            "warnings": warnings,
        }
        diff_info = snap.get("diff") if isinstance(snap.get("diff"), dict) else None
        if diff_info is None:
            direct_diff = {
                k: snap[k]
                for k in ("old_ref", "new_ref", "unchanged", "added", "removed", "changed",
                          "stale_reviews", "unreviewed_added")
                if k in snap
            }
            if direct_diff:
                diff_info = direct_diff
            elif hasattr(catalog, "diff_snapshots"):
                try:
                    diff_info = catalog.diff_snapshots(old_snap, snap, review_doc)
                except TypeError:
                    diff_info = catalog.diff_snapshots(old_snap, snap)
        if diff_info is not None:
            payload["diff"] = diff_info

        def sync_text(d):
            diff = d.get("diff")
            if isinstance(diff, dict):
                if diff.get("unchanged"):
                    print(f"catalog {d['catalog']}: unchanged @ {d['ref'][:12]}")
                elif any(k in diff for k in ("added", "removed", "changed")):
                    a = len(diff.get("added") or ())
                    r = len(diff.get("removed") or ())
                    c = len(diff.get("changed") or ())
                    line = f"catalog {d['catalog']} diff: +{a} / -{r} / ~{c}"
                    stale = diff.get("stale_reviews") or ()
                    if stale:
                        line += f" (stale reviews: {', '.join(str(x) for x in stale)})"
                    print(line)
            print(_build_summary(counts, warnings))

        emit(args, payload, sync_text)
        return 0
    with open_db(args) as con:
        if not con.execute("SELECT 1 FROM catalogs WHERE name = ?", (args.name,)).fetchone():
            avail = [r[0] for r in con.execute("SELECT name FROM catalogs ORDER BY name")]
            hint = (f"available catalogues: {', '.join(avail)}"
                    if avail else "no catalogues synced yet; check catalogs/ or run `rnd catalog sync <name>`")
            return fail("NO_CATALOG", f"no catalogue named {args.name!r}", hint)
        if args.action == "lanes":
            row = con.execute("SELECT lanes FROM catalogs WHERE name=?", (args.name,)).fetchone()
            lanes = json.loads(row[0]) if row and row[0] else []
            for lane in lanes:
                esc_lane = _escape_like(lane["title"])
                lane["fits"] = dict(con.execute(
                    "SELECT coalesce(nullif(fit,''),'-'), count(*) FROM catalog_items WHERE catalog=? "
                    "AND (' | ' || lanes || ' | ') LIKE ? ESCAPE '\\' GROUP BY 1",
                    (args.name, f"% | {esc_lane} | %")).fetchall())

            def lanes_text(ls):
                title_w = _col_width(ls, "title", ceiling=40)
                for l in ls:
                    print(f"{l['count']:>4}  {l['title']:<{title_w}}  {_format_fits(l['fits'])}")

            emit(args, lanes, lanes_text)
            return 0
        if args.action == "families":
            rows = [dict(r) for r in con.execute(
                "SELECT family, count(*) AS n, max(fit) AS fit, max(family_note) AS note FROM catalog_items "
                "WHERE catalog=? GROUP BY family ORDER BY n DESC, family", (args.name,))]

            def families_text(rs):
                fam_w = _col_width(rs, "family", ceiling=36)
                for r in rs:
                    print(f"{r['n']:>4}  {r['family']:<{fam_w}}  {r['fit'] or '-':<9} {r['note'] or ''}")

            emit(args, rows, families_text)
            return 0
        sql, params = "SELECT name, family, lanes, fit, note, description FROM catalog_items WHERE catalog=?", [args.name]
        if args.fit:
            sql += " AND fit=?"
            params.append(args.fit)
        if args.family:
            sql += " AND family=?"
            params.append(args.family)
        if args.lane:
            sql += " AND (' | ' || lanes || ' | ') LIKE ? ESCAPE '\\'"
            params.append(f"% | {_escape_like(args.lane)} | %")
        rows = [dict(r) for r in con.execute(sql + " ORDER BY family, name", params)]

    def text(rs):
        name_w = _col_width(rs, "name", ceiling=64)
        fit_w = max((len(r["fit"] or "-") for r in rs), default=0)
        for r in rs:
            desc = model.truncate_text(r["note"] or r["description"] or "", 110)
            print(f"{r['name']:<{name_w}}  {r['fit'] or '-':<{fit_w}}  {desc}")
        print(f"{len(rs)} items")
    emit(args, rows, text)
    return 0


def cmd_readouts(args):
    root = readouts.root_dir(args.root)
    show_spec = getattr(args, "show", None)
    if show_spec is not None:
        if args.list or args.query:
            return fail(
                "USAGE",
                "--show cannot be combined with --list or search query terms",
                "run `rnd readouts --show <kb>:<slug>` on its own",
            )
        kb_name, sep, slug = show_spec.partition(":")
        kb_name, slug = kb_name.strip(), slug.strip()
        if not sep or not kb_name or not slug:
            return fail(
                "USAGE",
                f"--show {show_spec!r} must be in KB:SLUG format",
                "for example: rnd readouts --show vocology-knowledge:mushra",
            )
        if not hasattr(readouts, "show"):
            return fail("UNSUPPORTED", "--show is not supported by this readouts module", "update readouts.py")
        try:
            item = readouts.show(root, kb_name, slug)
        except readouts.ReadoutsError as exc:
            return fail(exc.code, str(exc), exc.hint)

        def show_text(d):
            title = d.get("name") or d.get("slug") or slug
            noun = f" ({d['noun']})" if d.get("noun") else ""
            print(title)
            print(f"{d.get('kb', kb_name)}:{d.get('slug', slug)}{noun}")
            fields = d.get("fields") or {}
            pairs = [
                (k, str(v))
                for k, v in fields.items()
                if k not in ("slug", "name") and v is not None and str(v) != ""
            ]
            key_w = max((len(k) for k, _ in pairs), default=0)
            for k, v in pairs:
                print(f"{k:>{key_w}}: {v}")

        emit(args, item, show_text)
        return 0
    try:
        if args.list or not args.query:
            kbs = readouts.knowledge_bases(root)

            def text(rows):
                for k in rows:
                    what = model.truncate_text(k.get("what") or "", 80)
                    print(f"{k.get('entries', ''):>5} {k.get('noun', ''):<12} {k['name']:<26} {what}")
                print(f"{len(rows)} knowledge bases in {root.as_posix()}")
            emit(args, kbs, text)
            return 0
        rows, problems = readouts.search(root, " ".join(args.query), limit=args.limit, kb=args.kb,
                                         any_word=args.any)
    except readouts.ReadoutsError as exc:
        return fail(exc.code, str(exc), exc.hint)
    for p in problems:
        print(f"warning: {p}", file=sys.stderr)

    def text(rs):
        current = None
        for r in rs:
            if r["kb"] != current:
                current = r["kb"]
                print(f"{current} ({r['noun']})")
            print(f"  {r['slug']}  {r['name']}")
            print(f"      {r['snip']}")
        if not rs:
            print("no matches")
    emit(args, rows, text)
    return 0


def cmd_change(args):
    try:
        rel = release.add_fragment(ROOT, args.text, level=args.level)
    except release.ReleaseError as exc:
        return fail(exc.code, str(exc), exc.hint)
    print(rel)
    return 0


def cmd_bump(args):
    fragments, frag_problems = release.load_fragments(ROOT)
    if frag_problems:
        report([model.Problem("error", w, m) for w, m in frag_problems])
        return fail("BAD_FRAGMENT", "malformed changelog fragment(s) under changes/",
                    "run `rnd check` and fix the fragment files", 1)
    try:
        if fragments:
            applied_ver = release.fragments_already_applied(ROOT, fragments)
            if applied_ver is not None:
                if args.dry_run:
                    print(f"would finish {applied_ver}: remove {len(fragments)} already-applied fragment(s)")
                    return 0
                release.consume_fragments(ROOT, fragments)
                print(f"recovered {applied_ver}: removed {len(fragments)} already-applied fragment(s)")
                print(f"\nnext: git add -A && git commit -m \"rnd {applied_ver}\" "
                      f"&& git tag -a v{applied_ver} -m \"rnd {applied_ver}\" && git push --follow-tags")
                return 0
            levels = [f["level"] for f in fragments] + ([args.level] if args.level else [])
            level = release.highest_level(levels)
            old, new = release.resolve_bump_versions(ROOT, level)
            section = release.fragments_changelog_section(new, fragments, args.note or ())
            if not args.dry_run:
                release.apply_bump(ROOT, new, section)
                release.consume_fragments(ROOT, fragments)
            print(f"{'would bump' if args.dry_run else 'bumped'} {old} -> {new} "
                  f"({len(fragments)} fragment(s), level {level})")
            print(section.rstrip())
            if not args.dry_run:
                print(f"\nnext: git add -A && git commit -m \"rnd {new}\" "
                      f"&& git tag -a v{new} -m \"rnd {new}\" && git push --follow-tags")
            return 0

        level = args.level or "nano"
        old, new = release.resolve_bump_versions(ROOT, level)
        since = release.last_tag(ROOT)
        section = release.changelog_section(ROOT, new, release.changes(ROOT, since), args.note or ())
        if not args.dry_run:
            release.apply_bump(ROOT, new, section)
    except release.ReleaseError as exc:
        return fail(exc.code, str(exc), exc.hint, 3 if exc.code == "GIT_FAILED" else 2)
    print(f"{'would bump' if args.dry_run else 'bumped'} {old} -> {new} (changes since {since or 'the first commit'})")
    print(section.rstrip())
    if not args.dry_run:
        print(f"\nnext: git add mcptoolshop_rnd/__init__.py CHANGELOG.md <your changes> && git commit -m \"rnd {new}\" "
              f"&& git tag -a v{new} -m \"rnd {new}\" && git push --follow-tags")
    return 0


def cmd_sync(args):
    try:
        rep = numbers.sync_files(ROOT, paths=args.paths or None, check=args.check)
    except numbers.NumbersError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)

    def text(r):
        verb = "would update" if args.check else "updated"
        for c in r["changed"]:
            print(f"{verb} {c['path']}#{c['key']}: {c['was']} -> {c['now']}")
        if not r["changed"]:
            print(f"in sync: {r['bindings']} bound number(s) across {r['checked_files']} file(s)")
        elif args.check:
            print(f"{len(r['changed'])} bound number(s) out of sync; run `rnd sync`")
    emit(args, rep, text)
    return 0 if rep["ok"] else 1


def cmd_claims(args):
    entry_opt = getattr(args, "entry_filter", None)
    if args.action == "assign":
        list_only = [
            flag
            for flag, present in (
                ("--state", getattr(args, "state", None) is not None),
                ("--field", getattr(args, "field", None) is not None),
                ("--unlinked", bool(getattr(args, "unlinked", False))),
                ("--since", getattr(args, "since", None) is not None),
                ("--until", getattr(args, "until", None) is not None),
                ("--limit", getattr(args, "limit", None) is not None),
            )
            if present
        ]
        if list_only:
            flags_txt = ", ".join(list_only)
            verb = "applies" if len(list_only) == 1 else "apply"
            return fail(
                "USAGE",
                f"{flags_txt} cannot be used with `rnd claims assign`",
                f"{flags_txt} only {verb} to `rnd claims list`; `assign` always assigns IDs to all unassigned claims in the entry",
            )
        if args.entry and entry_opt and args.entry != entry_opt:
            return fail("USAGE", "pass the entry once (either positionally or with --entry)", "rnd claims assign <entry>")
        target = args.entry or entry_opt
        if not target:
            return fail("USAGE", "assign needs an entry id or path", "rnd claims assign <entry>")
        try:
            eid, rel, assigned = model.assign_claim_ids(ROOT, target)
        except model.ReconcileError as exc:
            return fail(exc.code, str(exc), exc.hint, exc.exit_code)
        data = {"entry": eid, "path": rel, "assigned": assigned}
        emit(args, data, lambda d: print(
            f"{d['path']}: assigned {len(d['assigned'])} claim id(s)"
            + (f" ({', '.join(d['assigned'])})" if d["assigned"] else " (none needed)")))
        return 0

    if args.entry and entry_opt and args.entry != entry_opt:
        return fail("USAGE", "pass at most one entry filter", "rnd claims --entry <entry_id>")
    entry_id = entry_opt or args.entry
    since, until, limit, rc = _parse_query_filters(args)
    if rc:
        return rc

    sql = ("SELECT c.id, c.entry_id, c.ord, c.state, c.text, c.via, c.relations "
           "FROM claims c JOIN entries e ON e.id = c.entry_id WHERE 1=1")
    params = []
    if args.state:
        sql += " AND c.state = ?"
        params.append(args.state)
    if entry_id:
        sql += " AND c.entry_id = ?"
        params.append(entry_id)
    if getattr(args, "field", None):
        sql += " AND EXISTS (SELECT 1 FROM entry_fields ef WHERE ef.entry_id = c.entry_id AND ef.field = ?)"
        params.append(args.field)
    if getattr(args, "unlinked", False):
        sql += (" AND (c.relations IS NULL OR c.relations IN ('', '{}'))"
                " AND (c.id IS NULL OR c.id = '' OR NOT EXISTS ("
                "SELECT 1 FROM claim_relations cr WHERE cr.src_id = c.id OR cr.dst_id = c.id))")
    if since is not None:
        sql += " AND e.date >= ?"
        params.append(since)
    if until is not None:
        sql += " AND e.date <= ?"
        params.append(until)
    sql += " ORDER BY e.date DESC, c.entry_id, c.ord"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    rows = []
    with open_db(args) as con:
        for r in con.execute(sql, params):
            d = dict(r)
            d["relations"] = json.loads(d["relations"] or "{}")
            rows.append(d)

    def text(rs):
        state_w = max((len(f"[{r['state']}]") for r in rs), default=0)
        for r in rs:
            rel_parts = [f"{k}: {', '.join(v)}" for k, v in r["relations"].items() if v]
            rel_txt = f" ({'; '.join(rel_parts)})" if rel_parts else ""
            claim_text = model.strip_binding_comments(r["text"])
            state_tok = f"[{r['state']}]"
            print(f"  {r['id'] or '-':<12} {state_tok:<{state_w}} {r['entry_id']} — {claim_text}{rel_txt}")
        print(f"{len(rs)} claims")
    emit(args, rows, text)
    return 0


def cmd_reconcile(args):
    try:
        rep = model.reconcile_entry(ROOT, args.entry)
    except model.ReconcileError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)

    def text(r):
        for l in r["links"]:
            print(f"{l['src_id']} ({l['src_entry']}) {l['relation']} {l['dst_id']} ({l['dst_entry']})")
        print(f"reconciled {len(r['links'])} link(s) across {len(r['changed_files'])} changed file(s)")
    emit(args, rep, text)
    return 0


def cmd_similar(args):
    try:
        rep = similar.find_similar(
            ROOT,
            args.entry,
            limit=args.limit,
            db_path=args.db,
            text=getattr(args, "text", None),
            claim=getattr(args, "claim", None),
            states=getattr(args, "state", None),
            fields=getattr(args, "field", None),
        )
    except similar.SimilarError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)
    emit(args, rep, lambda r: print(similar.render_similar(r)))
    return 0


def cmd_digest(args):
    try:
        rep = digest.compute_digest(
            ROOT,
            args.since,
            until_spec=getattr(args, "until", None),
            fields=getattr(args, "field", None),
            kinds=getattr(args, "kind", None),
        )
    except digest.DigestError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)
    for w in rep.get("warnings", []):
        print(f"warning: {w}", file=sys.stderr)
    emit(args, rep, lambda r: print(digest.render_digest(r)))
    return 0


def cmd_new_question(args):
    try:
        rel = questions.new_question(
            ROOT,
            args.title,
            fields=args.field,
            tags=args.tag,
            qid=args.id,
            today=args.date,
            status=args.status,
            answered_by=args.answered_by,
        )
    except questions.QuestionError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)
    print(rel)
    return 0


def cmd_questions(args):
    since, until, limit, rc = _parse_query_filters(args)
    if rc:
        return rc
    sql, params = "SELECT id, title, status, date, path, fields, tags, answered_by FROM questions WHERE 1=1", []
    if args.status:
        sql += " AND status = ?"
        params.append(args.status)
    if args.field:
        sql += " AND id IN (SELECT question_id FROM question_fields WHERE field = ?)"
        params.append(args.field)
    tag_filter = getattr(args, "tag", None)
    if tag_filter:
        sql += " AND id IN (SELECT question_id FROM question_tags WHERE tag = ?)"
        params.append(tag_filter)
    if since is not None:
        sql += " AND date >= ?"
        params.append(since)
    if until is not None:
        sql += " AND date <= ?"
        params.append(until)
    sql += " ORDER BY date DESC, id"
    if limit is not None:
        sql += " LIMIT ?"
        params.append(limit)
    rows = []
    with open_db(args) as con:
        for r in con.execute(sql, params):
            d = dict(r)
            d["fields"] = json.loads(d["fields"] or "[]")
            d["tags"] = json.loads(d["tags"] or "[]")
            d["answered_by"] = json.loads(d["answered_by"] or "[]")
            rows.append(d)

    def text(rs):
        id_w = max((len(str(r.get("id") or "")) for r in rs), default=44)
        for r in rs:
            ans = f" -> {', '.join(r['answered_by'])}" if r["answered_by"] else ""
            print(f"{r['date']}  {r['id']:<{id_w}} [{r['status']}] {r['title']}{ans}")
        print(f"{len(rs)} questions")
    emit(args, rows, text)
    return 0


def cmd_sql(args):
    limit = getattr(args, "limit", SQL_DEFAULT_LIMIT)
    if limit is None:
        limit = SQL_DEFAULT_LIMIT
    if limit < 1 or limit > SQL_MAX_LIMIT:
        return fail("USAGE", f"--limit must be between 1 and {SQL_MAX_LIMIT}",
                    f"pass a positive integer up to {SQL_MAX_LIMIT}, e.g. --limit {SQL_DEFAULT_LIMIT}")
    with open_db(args) as con:
        store.install_readonly_authorizer(con)
        try:
            cur = con.execute(args.query)
            cols = [c[0] for c in cur.description or []]
            fetched = cur.fetchmany(limit + 1)
        except sqlite3.Error as exc:
            if store.is_locked_error(exc):
                raise
            return fail("SQL_ERROR", str(exc), "the index is read-only; list its tables with: rnd sql \"SELECT name FROM sqlite_master WHERE type='table'\"")
        truncated = len(fetched) > limit
        raw_rows = [tuple(r) for r in fetched[:limit]]
        json_cols = _unique_sql_cols(cols)
        rows = [dict(zip(json_cols, r)) for r in raw_rows]
    if truncated:
        print(f"warning: result truncated at {limit} row(s); add LIMIT or --limit (max {SQL_MAX_LIMIT})", file=sys.stderr)

    def text(_):
        if cols and getattr(args, "header", False):
            print(" | ".join(cols))
        for r in raw_rows:
            print(" | ".join(str(v) for v in r))
        if not raw_rows:
            print("0 rows", file=sys.stderr)
    emit(args, rows, text)
    return 0


def _pin_matches(actual, expected):
    if actual is None:
        return False
    if isinstance(actual, bool):
        return str(actual).lower() == expected.lower()
    return actual == expected or str(actual) == expected


def cmd_runs(args):
    if args.action == "record":
        if args.outcome is not None:
            return fail(
                "RUNS_USAGE",
                "--outcome cannot be used with `rnd runs record`",
                "drop --outcome (the outcome comes from outcome.json), or use `rnd runs list --outcome ...` to filter",
            )
        if not args.experiment or not args.source:
            return fail("RUNS_USAGE", "record needs --experiment and --from", "rnd runs record --experiment NAME --from outcome.json")
        try:
            outcome = json.loads(Path(args.source).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return fail("OUTCOME_UNREADABLE", f"{args.source}: {exc}", "point --from at a window's outcome.json")
        pins = {}
        for spec in args.pin or ():
            key, sep, value = spec.partition("=")
            if not sep or not key or not value:
                return fail("RUNS_USAGE", f"--pin {spec!r} is not KEY=VALUE", "for example --pin role-set=47a5882")
            pins[key] = value
        try:
            run = runs.from_outcome(outcome, id=args.id, venue=args.venue, cost_unit=args.cost_unit, date=args.date,
                                    projected_cost=args.projected_cost, raw_manifest_id=args.raw_manifest,
                                    pins=pins or None)
            action = runs.record(ROOT, args.experiment, run, replace=args.replace)
        except runs.RecordError as exc:
            return fail(exc.code, str(exc), exc.hint, exc.exit_code)
        payload = {
            "action": action,
            "experiment": args.experiment,
            "path": f"experiments/{args.experiment}/experiment.json",
            "run": run,
        }
        emit(args, payload, lambda d: print(
            f"{d['action']} run {d['run']['id']} in {d['path']} "
            f"({d['run']['outcome']}, {d['run']['cost']} {d['run']['cost_unit']})"))
        return 0
    record_only = [
        flag
        for flag, present in (
            ("--from", args.source is not None),
            ("--date", args.date is not None),
            ("--id", args.id is not None),
            ("--projected-cost", args.projected_cost is not None),
            ("--raw-manifest", args.raw_manifest is not None),
            ("--replace", bool(args.replace)),
        )
        if present
    ]
    if record_only:
        flags_txt = ", ".join(record_only)
        verb = "is" if len(record_only) == 1 else "are"
        if args.source is not None:
            hint = "did you mean `rnd runs record ...`? List filters are --experiment, --venue, --cost-unit, --outcome, and --pin"
        else:
            hint = f"{flags_txt} {verb} only for `rnd runs record`; list filters are --experiment, --venue, --cost-unit, --outcome, and --pin"
        return fail("RUNS_USAGE", f"{flags_txt} cannot be used with `rnd runs list`", hint)
    sql, params = "SELECT * FROM runs WHERE 1=1", []
    for col, val in (("experiment", args.experiment), ("venue", args.venue), ("outcome", args.outcome),
                     ("cost_unit", args.cost_unit)):
        if val:
            sql += f" AND {col} = ?"
            params.append(val)
    pin_kv = []
    for spec in args.pin or ():
        if "=" in spec:
            key, _, value = spec.partition("=")
            if not key or not value:
                return fail("RUNS_USAGE", f"--pin {spec!r} is not KEY=VALUE", "for example --pin role-set=47a5882")
            pin_kv.append((key, value))
        else:
            escaped = _escape_like(spec)
            sql += " AND pins LIKE ? ESCAPE '\\'"
            params.append(f"%{escaped}%")
    with open_db(args) as con:
        rows = [dict(r) for r in con.execute(sql + " ORDER BY experiment, date, id", params)]
    for r in rows:
        r["pins"] = json.loads(r["pins"] or "{}")
    if pin_kv:
        rows = [r for r in rows if all(k in r["pins"] and _pin_matches(r["pins"][k], v) for k, v in pin_kv)]

    def text(rs):
        if not rs:
            print("no runs")
            return
        exp_w = _col_width(rs, "experiment", ceiling=40)
        id_w = _col_width(rs, "id", ceiling=40)
        venue_w = _col_width(rs, "venue", ceiling=12)
        cost_w = max(8, max(len(str(r["cost"])) for r in rs))
        unit_w = _col_width(rs, "cost_unit", ceiling=16)
        out_w = _col_width(rs, "outcome", ceiling=20)
        for r in rs:
            print(
                f"{r['experiment']:<{exp_w}}  {r['id']:<{id_w}}  {r['date']}  "
                f"{r['venue']:<{venue_w}}  {r['cost']:>{cost_w}} {r['cost_unit']:<{unit_w}}  "
                f"{r['outcome']:<{out_w}}  {r['hardware']}"
            )
    emit(args, rows, text)
    return 0


def cmd_ledger(args):
    with open_db(args) as con:
        if not con.execute("SELECT 1 FROM experiments WHERE name = ?", (args.experiment,)).fetchone():
            avail = [r[0] for r in con.execute("SELECT name FROM experiments ORDER BY name")]
            if not avail:
                hint = "no experiments recorded yet; run `rnd new-experiment <name>`"
            else:
                close = difflib.get_close_matches(args.experiment, avail, n=5, cutoff=0.6)
                hint = f"did you mean: {', '.join(close)}" if close else f"available experiments: {', '.join(avail)}"
            return fail("NO_EXPERIMENT", f"no experiment record named {args.experiment!r}", hint)
        budgets = {r["cost_unit"]: dict(r) for r in con.execute("SELECT * FROM budgets WHERE experiment = ?", (args.experiment,))}
        excluded = {unit: set(json.loads(b["excludes"] or "[]")) for unit, b in budgets.items()}
        groups = {unit: json.loads(b["reconciled"] or "[]") for unit, b in budgets.items()}
        in_group = {unit: {rid for g in gs for rid in g["runs"]} for unit, gs in groups.items()}
        phases = {unit: json.loads(b["phases"] or "[]") for unit, b in budgets.items()}
        spent, cost_of, date_of = {}, {}, {}
        # Per phase: what each phase's own runs cost (excluded runs never count; a reconciled group counts its measured
        # total in the phase its runs fall in, which validation keeps to one).
        by_phase = {unit: {} for unit in phases}
        for r in con.execute("SELECT id, cost_unit, cost_basis, cost, date FROM runs WHERE experiment = ?", (args.experiment,)):
            date_of[r["id"]] = r["date"]
            u = spent.setdefault(r["cost_unit"], {"runs": 0, "spent": 0.0, "by_basis": {}, "outside": [], "outside_cost": 0.0})
            cost_of[r["id"]] = r["cost"]
            if r["id"] in excluded.get(r["cost_unit"], ()):
                u["outside"].append(r["id"])
                u["outside_cost"] = round(u["outside_cost"] + r["cost"], 4)
                continue
            u["runs"] += 1
            if phases.get(r["cost_unit"]):
                ph = by_phase[r["cost_unit"]].setdefault(layout.phase_of(phases[r["cost_unit"]], r["date"]),
                                                          {"spent": 0.0, "runs": 0})
                ph["runs"] += 1
                if r["id"] not in in_group.get(r["cost_unit"], ()):
                    ph["spent"] = round(ph["spent"] + r["cost"], 4)
            if r["id"] in in_group.get(r["cost_unit"], ()):
                continue  # counted below, by its group's measured total
            u["spent"] = round(u["spent"] + r["cost"], 4)
            u["by_basis"][r["cost_basis"]] = round(u["by_basis"].get(r["cost_basis"], 0) + r["cost"], 4)
    rows = []
    for unit in sorted(set(budgets) | set(spent)):
        b = budgets.get(unit)
        s = spent.setdefault(unit, {"runs": 0, "spent": 0.0, "by_basis": {}, "outside": [], "outside_cost": 0.0})
        recs = []
        for g in groups.get(unit, []):
            estimated = round(sum(cost_of.get(rid, 0) for rid in g["runs"]), 4)
            s["spent"] = round(s["spent"] + g["measured"], 4)
            s["by_basis"]["reconciled"] = round(s["by_basis"].get("reconciled", 0) + g["measured"], 4)
            recs.append({"runs": len(g["runs"]), "measured": g["measured"], "runs_estimated": estimated,
                         "why": g["why"]})
            if phases.get(unit) and g["runs"]:
                ph = by_phase[unit].setdefault(layout.phase_of(phases[unit], date_of.get(g["runs"][0])),
                                               {"spent": 0.0, "runs": 0})
                ph["spent"] = round(ph["spent"] + g["measured"], 4)
        phase_rows = []
        for ph in phases.get(unit, []):
            got = by_phase[unit].get(ph["name"], {"spent": 0.0, "runs": 0})
            phase_rows.append({"name": ph["name"], "from": ph["from"], "closed": bool(ph.get("closed")),
                               "cap": ph["cap"], "set_by": ph["set_by"], "spent": got["spent"], "runs": got["runs"],
                               "left": round(ph["cap"] - got["spent"], 4)})
        rows.append({"cost_unit": unit, "cap": b["cap"] if b else None, "set_by": b["set_by"] if b else None,
                     # With phases, the budget's cap is the current phase's, so "left" is that phase's.
                     "spent": s["spent"],
                     "left": phase_rows[-1]["left"] if phase_rows else (round(b["cap"] - s["spent"], 4) if b else None),
                     "runs": s["runs"], "by_basis": s["by_basis"], "reconciled": recs,
                     "outside_cap": {"runs": sorted(s["outside"]), "cost": s["outside_cost"],
                                     "why": b["excludes_why"] if b else None},
                     "phases": phase_rows})

    def text(data):
        rs = data["units"]
        print(f"{args.experiment}: spending per cost unit, computed from its runs (never added across units)")
        for r in rs:
            if r["phases"]:
                cap = f"current phase {r['phases'][-1]['name']}: cap {r['phases'][-1]['cap']}, left {r['left']}"
            else:
                cap = f"cap {r['cap']} (set by {r['set_by']}), left {r['left']}" if r["cap"] is not None else "no budget"
            basis = ", ".join(f"{k} {v}" for k, v in sorted(r["by_basis"].items()))
            print(f"  {r['cost_unit']:<11} spent {r['spent']} over {r['runs']} runs; {cap}")
            if basis:
                print(f"              by basis: {basis}")
            for g in r["reconciled"]:
                print(f"              reconciled: {g['runs']} overlapping runs count as their measured {g['measured']} "
                      f"(their own estimates sum to {g['runs_estimated']}): {g['why']}")
            out = r["outside_cap"]
            if out["runs"]:
                print(f"              outside the cap: {out['cost']} over {', '.join(out['runs'])} ({out['why']})")
            for ph in r["phases"]:
                state = "closed" if ph["closed"] else "open"
                print(f"              phase {ph['name']} (from {ph['from']}, {state}): spent {ph['spent']} over "
                      f"{ph['runs']} runs; cap {ph['cap']} (set by {ph['set_by']}), left {ph['left']}")
        if not rs:
            print("  no budgets and no runs")
    emit(args, {"experiment": args.experiment, "units": rows}, text)
    return 0


def _reasons(path):
    """A reasons file: {"<path or folder/>": "<reason>"}; the longest matching key wins."""
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise rawdata.RawError("REASONS_SHAPE", "the reasons file must map paths to reasons",
                               'pass a JSON object mapping relative paths or "folder/" prefixes to reasons')
    return data


def _classifier(reasons, auto_names):
    keys = sorted(reasons, key=len, reverse=True)

    def classify(rel):
        for k in keys:
            if rel == k or (k.endswith("/") and rel.startswith(k)):
                return reasons[k]
        if auto_names and layout.private_name(rel):
            return "sealed" if "sealed" in rel.lower() else "blind"
        return None
    return classify


def _pinned_text():
    """Every text the library holds, to tell whether a private file's hash is pinned anywhere public."""
    if ROOT is None or not is_library(ROOT):
        return ""
    parts = []
    for p in layout.library_files(ROOT):
        full = ROOT / p
        if full.stat().st_size <= 4 * 1024 * 1024:
            parts.append(full.read_bytes().decode("utf-8", errors="ignore"))
    return "\n".join(parts)


def cmd_raw(args):
    public = Path(args.public) if args.public else runs.rnd_data_root(ROOT)
    private_explicit = bool(args.private or os.environ.get("RND_DATA_PRIVATE"))
    if args.private:
        private = Path(args.private)
    elif ROOT is not None and is_library(ROOT):
        private = layout.private_root(ROOT)
    else:  # no library: the companion's default is beside the store
        private = Path(os.environ["RND_DATA_PRIVATE"]) if os.environ.get("RND_DATA_PRIVATE") else public.parent / "rnd-data-private"
    try:
        if args.action == "verify":
            if args.public_only and args.deep:
                return fail("RAW_USAGE", "--deep re-hashes blobs, which --public-only skips",
                            "use one: --public-only (a public clone) or --deep (the rig)")
            if args.public_only and args.require_private:
                return fail("RAW_USAGE", "--require-private cannot be combined with --public-only",
                            "use one: --public-only (a public clone) or --require-private (full check with private companion)")
            require_private = bool(args.require_private or (private_explicit and not args.public_only))
            verify_private = None if args.public_only else (private if (require_private or private.is_dir()) else None)
            skipped, report = {}, {}
            problems = rawdata.verify(public, verify_private,
                                      deep=args.deep, run=args.run, public_only=args.public_only,
                                      require_private=require_private, skipped=skipped,
                                      report=report)
            if _wants_json(args):
                print(json.dumps(rawdata.as_json(problems, report, skipped, public_only=args.public_only), indent=1))
                return 1 if problems else 0
            for line in problems:
                print(f"error: {line}", file=sys.stderr)
            if args.public_only:
                skip = ", ".join(f"{n} in store {s}" for s, n in sorted(skipped.items())) or "none"
                print(f"verified rnd-data, public only (copies skipped: {skip}): {len(problems)} problems")
            else:
                print(f"verified rnd-data{' and rnd-data-private' if verify_private is not None and verify_private.is_dir() else ''}: {len(problems)} problems"
                      f"{' (blobs re-hashed)' if args.deep else ''}")
            return 1 if problems else 0
        if args.action == "relicense":
            if not (args.rules and args.prefix):
                return fail("RAW_USAGE", "relicense needs --rules and --prefix",
                            "rnd raw relicense --rules docs/raw-data-rules/receipts.json --prefix receipts")
            st = rawdata.relicense(public, rawdata.load_rules(Path(args.rules)), args.prefix, dry_run=args.dry_run)
            print(("would relicense: " if args.dry_run else "relicensed: ") + ", ".join(f"{k} {v}" for k, v in st.items()))
            return 0
        if not args.source:
            hint = (
                "rnd raw private <folder> --as <name>"
                if args.action == "private"
                else "rnd raw ingest <folder> --prefix receipts"
            )
            return fail("RAW_USAGE", f"{args.action} needs a source folder", hint)
        source = Path(args.source)
        reasons = _reasons(args.reasons)
        if args.action == "ingest":
            if not args.prefix:
                return fail("RAW_USAGE", "ingest needs --prefix (the run ids' first part, e.g. receipts)",
                            "rnd raw ingest <folder> --prefix receipts")
            if args.rules:
                classify, licence_for = rawdata.rules_classifier(rawdata.load_rules(Path(args.rules)), source, reasons)
            else:
                classify, licence_for = _classifier(reasons, True), None
            st = rawdata.ingest_tree(source, public, private, args.prefix, classify,
                                     exclude=tuple(args.exclude or ()), link=args.link, dry_run=args.dry_run,
                                     commit=args.commit if args.commit is not None else _git_head(),
                                     update=args.update, licence_for=licence_for)
        else:
            if not args.name:
                return fail("RAW_USAGE", "private needs --as NAME (the folder under private/)",
                            "rnd raw private <folder> --as <name>")
            st = rawdata.ingest_private(source, private, args.name, _classifier(reasons, True),
                                        pinned_text=_pinned_text(), exclude=tuple(args.exclude or ()),
                                        dry_run=args.dry_run, public=public)
    except rawdata.RawError as exc:
        return fail(exc.code, str(exc), exc.hint, 1)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return fail("RAW_IO", str(exc), "check the paths, UTF-8 encoding, and JSON syntax", 1)
    print(("would ingest: " if args.dry_run else "ingested: ") + ", ".join(f"{k} {v}" for k, v in st.items()))
    return 0


def cmd_where(args):
    key = args.key.strip()
    out = []
    with open_db(args) as con:
        if len(key) >= 8 and all(c in "0123456789abcdef" for c in key.lower()):
            shas = [r[0] for r in con.execute("SELECT sha256 FROM files WHERE sha256 LIKE ?", (key.lower() + "%",))]
        else:
            escaped_key = _escape_like(key)
            shas = [r[0] for r in con.execute(
                "SELECT DISTINCT sha256 FROM manifest_files WHERE path = ? OR path LIKE ? ESCAPE '\\'",
                (key, f"%/{escaped_key}"),
            )]
        if not shas:
            return fail("NOT_FOUND", f"no file matches {key!r}", "give a SHA-256 (8+ hex) or a path inside a manifest or experiments/")
        for sha in shas:
            f = dict(con.execute("SELECT * FROM files WHERE sha256 = ?", (sha,)).fetchone())
            f["names"] = [dict(r) for r in con.execute("SELECT manifest_id, path FROM manifest_files WHERE sha256 = ? "
                                                        "ORDER BY manifest_id, path", (sha,))]
            f["copies"] = [dict(r) for r in con.execute("SELECT store, location FROM copies WHERE sha256 = ? "
                                                         "ORDER BY store, location", (sha,))]
            out.append(f)

    def text(fs):
        for f in fs:
            print(f"{f['sha256']}  {f['bytes']} bytes  tier {f['tier']}  licence {f['licence'] or '-'}")
            for n in f["names"]:
                print(f"  as {n['manifest_id']}:{n['path']}")
            for c in f["copies"]:
                print(f"  copy {c['store']}: {c['location']}")
    emit(args, out, text)
    return 0


def _git_head():
    if ROOT is None or not is_library(ROOT):
        return None
    import subprocess
    try:
        return subprocess.run(["git", "-C", str(ROOT), "rev-parse", "HEAD"], capture_output=True, text=True,
                              check=True, timeout=60).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def cmd_probe(args):
    reports = []
    with open_db(args) as con:
        def library(name):
            ents, items = store.search(con, name, limit=5, exact=True)
            return [r["id"] for r in ents] + [f"{r['catalog']}:{r['name']}" for r in items]

        for url in args.urls:
            try:
                reports.append(probe.probe(url, library=library))
            except probe.ProbeError as exc:
                return fail(exc.code, str(exc), exc.hint)

    def text(rs):
        for r in rs:
            print(f"{r['name']}  ({r['kind']})")
            for key, label in (("licence", "licence"), ("licence_link", "licence link"), ("latest", "latest"),
                               ("released", "released"), ("updated", "last change"), ("archived", "archived"),
                               ("gated", "gated")):
                if r.get(key) not in (None, ""):
                    print(f"  {label:<13} {r[key]}")
            if "telemetry_hits" in r:
                paths = ", ".join(r.get("telemetry_paths") or [])
                print(f"  {'telemetry':<13} {r['telemetry_hits']} code hit(s) for 'telemetry' — a lead to read, not proof"
                      + (f": {paths}" if paths else ""))
            hits = r.get("library_hits") or []
            print(f"  {'in rnd':<13} {', '.join(hits) if hits else 'nothing yet'}")
            for what, why in r["unknown"].items():
                print(f"  unknown {what}: {why}")
    emit(args, reports, text)
    return 0


def cmd_watch(args):
    listing = Path(args.list) if args.list else ROOT / "docs" / "watchlist.json"
    state_path = Path(args.state or os.environ.get("RND_WATCH_STATE") or Path.home() / ".rnd" / "watch-state.json")
    if not args.no_save and _in_instruments(state_path):
        return fail("INSTRUMENTS_PROTECTED", f"refusing to write watch state under instruments/: {state_path}",
                    "instrument files are edited only by the R&D seat in a reviewed diff")
    try:
        sources = watch.load_watchlist(listing)
        known = {s["id"] for s in sources}
        unknown_ids = sorted(set(args.only or ()) - known)
        if unknown_ids:
            return fail("WATCH_UNKNOWN_SOURCE", f"not in the watchlist: {', '.join(unknown_ids)}",
                        "the ids are in docs/watchlist.json")
        state = watch.load_state(state_path)
        check_kwargs = {"only": set(args.only or ())}
        since_val = getattr(args, "since", None)
        if since_val is not None:
            if "since" in inspect.signature(watch.check).parameters:
                check_kwargs["since"] = since_val
            else:
                return fail("UNSUPPORTED", "--since is not supported by this watch module", "update watch.py")
        rep, new_state = watch.check(sources, state, **check_kwargs)
    except watch.WatchError as exc:
        return fail(exc.code, str(exc), exc.hint)
    if not args.no_save:
        watch.save_state(state_path, new_state)
    rep["state"] = "not saved (--no-save)" if args.no_save else "saved"

    def text(r):
        for row in r["sources"]:
            latest = row["latest"] or {}
            head = f"{row['id']:<20}"
            if row["unknown"]:
                print(f"{head} unknown: {row['unknown']}")
                continue
            tail = f"latest {latest.get('title') or latest.get('key') or '-'}" + (
                f" ({str(latest['date'])[:10]})" if latest.get("date") else "")
            if row.get("latest_prerelease"):
                tail += f"; pre-release {row['latest_prerelease']['key']}"
            if row["baseline"]:
                print(f"{head} baseline recorded; {tail}")
            elif not row["new"]:
                print(f"{head} nothing new; {tail}")
            else:
                print(f"{head} {len(row['new'])} new; {tail}")
                for item in row["new"]:
                    when = f"  {str(item['date'])[:10]}" if item.get("date") else ""
                    pre = " (pre-release)" if item.get("prerelease") else ""
                    print(f"  {item['title'] or item['key']}{pre}{when}  {item['url'] or ''}".rstrip())
        print(f"{r['new_total']} new item(s); {len(r['unknown'])} source(s) unknown; state {r['state']}")
    emit(args, rep, text)
    return 0


def cmd_collect(args):
    try:
        if not args.name:
            rows = []
            for exp_dir in collect.experiments(ROOT):
                spec = collect.load_spec(exp_dir)
                rows.append({"experiment": exp_dir.name, "repo": spec["repo"], "sources": len(spec["sources"])})

            def text(rs):
                if not rs:
                    print("no collected experiments (experiments/<name>/collect.json)")
                for r in rs:
                    print(f"{r['experiment']:<24} {r['repo']}  {r['sources']} source(s)")
            emit(args, rows, text)
            return 0
        rep = collect.run(ROOT, args.name, clone=Path(args.clone) if args.clone else None, check=args.check)

        def text(r):
            verb = "checked" if args.check else "wrote"
            for f in r["files"]:
                mark = "DRIFT " if f in r["drift"] else ""
                print(f"{mark}{verb} experiments/{r['experiment']}/{f}")
            if r["drift"]:
                print(f"{len(r['drift'])} file(s) differ from what {r['repo']} at the pinned commits gives; "
                      f"run `rnd collect {r['experiment']}` and commit")
            elif not args.check:
                print("rebuild the charts if any read these files: python experiments/charts/make_charts.py")
        emit(args, rep, text)
        return 0 if rep["ok"] else 1
    except collect.CollectError as exc:
        return fail(exc.code, str(exc), exc.hint)


def cmd_datapack(args):
    try:
        if args.action == "list":
            rows = []
            for path in datapack.manifests(ROOT):
                m = datapack.load(path)
                host = dict(m.get("host", {}))
                hosted = path.parent / datapack.HOSTED
                if hosted.is_file():   # where an upload landed, kept apart so the manifest hash never moves
                    host.update(datapack.load(hosted))
                rows.append({"name": m.get("name"), "version": m.get("version"), "files": m.get("totals", {}).get("files"),
                             "bytes": m.get("totals", {}).get("bytes"), "host": host,
                             "title": m.get("title")})

            def text(rs):
                for r in rs:
                    h = r["host"]
                    where = f"{h.get('kind')}:{h.get('repo')}@{(h.get('revision') or 'unpinned')[:12]}"
                    print(f"{r['name']:<28} v{r['version']:<4} {r['files']:>5} files {r['bytes']:>14,} B  {where}")
                    print(f"    {r['title']}")
                if not rs:
                    print("no data packs (datapacks/<name>/datapack.json)")
            emit(args, rows, text)
            return 0
        if args.action == "build":
            if not args.target or not args.source:
                return fail("USAGE", "build needs a pack name and --source DIR",
                            "rnd datapack build <name> --source experiments/<x>  (reads datapacks/<name>/spec.json)")
            pack_dir, rc = _validate_datapack_dir(args.target)
            if rc:
                return rc
            spec_path = pack_dir / "spec.json"
            spec = datapack.load(spec_path)
            source = (ROOT / args.source).resolve()
            try:
                rel = source.relative_to(ROOT.resolve()).as_posix()
            except ValueError:
                rel = source.as_posix()
            origin = {"library": "mcp-tool-shop-org/rnd", "rnd_version": __version__, "commit": _git_head(),
                      "source": rel}
            m = datapack.build(source, name=args.target, title=spec.get("title", ""),
                               description=spec.get("description", ""), include=spec.get("include", []),
                               exclude=spec.get("exclude", []), licences=spec.get("licences", []),
                               generators=spec.get("generators", []), host=spec.get("host", {}),
                               origin=origin, version=str(spec.get("version", "1")))
            path = datapack.write(m, pack_dir)
            rel_out = path.relative_to(ROOT.resolve()).as_posix()
            payload = {
                "name": m["name"],
                "version": m["version"],
                "path": rel_out,
                "files": m["totals"]["files"],
                "bytes": m["totals"]["bytes"],
                "manifest_sha256": m["manifest_sha256"],
            }
            emit(args, payload, lambda d: print(
                f"wrote {d['path']}: {d['files']} files, "
                f"{d['bytes']:,} bytes, manifest {d['manifest_sha256'][:12]}"))
            return 0
        if args.action == "verify":
            if not args.target or not args.copy:
                return fail("USAGE", "verify needs a pack name and --copy DIR",
                            "rnd datapack verify <name> --copy <downloaded folder>")
            pack_dir, rc = _validate_datapack_dir(args.target)
            if rc:
                return rc
            m = datapack.load(pack_dir / datapack.MANIFEST)
            rep = datapack.verify(m, Path(args.copy))

            def text(r):
                print(f"{'PASS' if r['ok'] else 'FAIL'}  {args.target}: {r['files_ok']}/{len(m.get('files', []))} files match")
                for p in r["manifest_problems"]:
                    print(f"  manifest: {p}")
                for f in r["missing"]:
                    print(f"  missing: {f}")
                for f in r["changed"]:
                    print(f"  changed: {f}")
            emit(args, rep, text)
            return 0 if rep["ok"] else 1
    except datapack.DatapackError as exc:
        return fail(exc.code, str(exc), exc.hint)
    return 0


def cmd_abmine(args):
    """Analyse an A/B record of greedy generations with top-K logprobs (no GPU, no server)."""
    try:
        records = abmine.load_record_file(args.record)
    except (OSError, abmine.AbmineError) as exc:
        return fail("ABMINE_RECORD", str(exc), "the record is JSON lines with kind \"result\" rows (arm or block, prompt, tokens, top)")
    if not records:
        return fail("ABMINE_EMPTY", f"no result rows in {args.record}", "the record needs rows with kind \"result\"")
    logs = {}
    for spec in args.log or ():
        arm, sep, path = spec.partition("=")
        if not sep or not arm or not path:
            return fail("ABMINE_LOG", f"--log {spec!r} is not ARM=PATH", "for example --log sandbox=runs/sandbox-11500.log")
        try:
            logs[arm] = Path(path).read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            return fail("ABMINE_LOG", str(exc), "check the log path")
    arms = args.arm or None
    unknown = sorted(set((arms or []) + ([args.reference] if args.reference else [])) - set(records))
    if unknown:
        return fail("ABMINE_ARM", f"not in the record: {', '.join(unknown)}", f"the record's arms are {', '.join(sorted(records))}")
    rep = abmine.analyze(records, logs, reference=args.reference, arms=arms)
    emit(args, rep, lambda r: print(abmine.render(r)))
    return 0


def cmd_bench(args):
    with open_db(args) as con:
        payload = bench.export_bench_data(ROOT, con)
    if args.out:
        out_path = Path(args.out).resolve()
        if _in_instruments(out_path):
            return fail(
                "INSTRUMENTS_PROTECTED",
                f"refusing to write bench export under instruments/: {out_path}",
                "choose an output path outside instruments/",
            )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = out_path.with_suffix(out_path.suffix + ".tmp")
        try:
            tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
            tmp.replace(out_path)
        finally:
            if tmp.exists():
                with contextlib.suppress(OSError):
                    tmp.unlink()
        summary = {"out": str(out_path), "stats": payload["stats"]}
        emit(
            args,
            summary,
            lambda d: print(
                f"bench export: {d['stats']['entries_total']} entries, {d['stats']['claims_total']} claims, "
                f"{d['stats']['experiments_total']} experiments, {d['stats']['charts_total']} charts -> {d['out']}"
            ),
        )
        return 0
    print(json.dumps(payload, indent=1, ensure_ascii=False))
    return 0


def cmd_serve(args):
    import webbrowser

    if args.port < 0 or args.port > 65535:
        return fail("BENCH_BAD_PORT", f"port must be between 0 and 65535, got {args.port}", "pass --port 8765")
    try:
        server = bench.create_bench_server(ROOT, args.db, host=args.host, port=args.port)
    except bench.BenchError as exc:
        return fail(exc.code, str(exc), exc.hint, exc.exit_code)
    except OSError as exc:
        return fail("BENCH_BIND", f"cannot bind {args.host}:{args.port}: {exc}", "try another --port", 3)
    host, actual_port = server.server_address[:2]
    url = f"http://{host}:{actual_port}/"
    print(f"rnd research bench serving {ROOT} at {url} (Ctrl+C to stop)", flush=True)
    if not args.no_open:
        with contextlib.suppress(Exception):
            webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


# ---------------------------------------------------------------- parser

def build_parser():
    epilog = (
        "command groups:\n"
        "  library             build, check, search, show, list, stats, sql, new, tools, bench, serve\n"
        "  claims & questions  claims, reconcile, similar, digest, new-question, questions\n"
        "  experiments & runs  new-experiment, runs, ledger, sync, collect, layout, abmine\n"
        "  catalogues & data   catalog, datapack, raw, where, probe, watch, readouts\n"
        "  release             change, bump\n\n"
        "exit codes:\n"
        "  0  ok\n"
        "  1  invalid library files (check/build/sync/claims/reconcile/raw)\n"
        "  2  usage or not found\n"
        "  3  runtime failure (external tool or unexpected error; --debug shows traceback)\n\n"
        "environment variables:\n"
        "  RND_ROOT          library checkout path (overridden by --library)\n"
        "  RND_DB            SQLite index path (overridden by --db)\n"
        "  RND_NO_USAGE      set to 1/true/yes to disable zero-hit search miss logging\n"
        "  RND_DATA          rnd-data checkout path (default: ../rnd-data)\n"
        "  RND_DATA_PRIVATE  rnd-data-private checkout path (default: ../rnd-data-private)\n"
        "  RND_READOUTS      readouts knowledge-base checkout path\n"
        "  RND_WATCH_STATE   watch state JSON path (default: ~/.rnd/watch-state.json)"
    )
    p = argparse.ArgumentParser(
        prog="rnd",
        description="Search and grow the studio R&D library.",
        epilog=epilog,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--library", metavar="DIR",
                   help="the library checkout (default: $RND_ROOT, else the nearest folder with entries/ and instruments/)")
    p.add_argument("--db", help="index path (default: rnd.db in the library, or $RND_DB)")
    p.add_argument("--self-check", action="store_true",
                   help="verify Python, SQLite/FTS5, git, library paths, and read-only index health without writing")
    p.add_argument("--json", dest="top_json", action="store_true",
                   help="machine-readable output (for top-level flags such as --self-check)")
    p.add_argument("--debug", action="store_true", help="show the full traceback on an unexpected error")
    p.add_argument("--version", action="version", version=f"rnd {__version__}")
    sub = p.add_subparsers(dest="cmd", required=False, title="commands", metavar="COMMAND")

    def add(name, fn, help_text, json_flag=True):
        sp = sub.add_parser(name, help=help_text, description=help_text)
        sp.set_defaults(fn=fn)
        if json_flag:
            sp.add_argument("--json", action="store_true", help="machine-readable output")
        return sp

    add("build", cmd_build, "rebuild rnd.db from entries/, instruments/, questions/ and catalogs/", json_flag=False)
    s = add("check", cmd_check, "validate every file (entries, fragments, bound numbers, questions, packs, layout)")
    s.add_argument("--errors-only", action="store_true", help="suppress warnings and report errors only")
    s.add_argument("--require-private", action="store_true",
                   help="fail if rnd-data-private/manifest.json is missing (default: skip when absent, fail if unreadable)")

    s = add("search", cmd_search, "full-text search across entries, questions and catalogues")
    s.add_argument("query", nargs="+", help="search terms (quoted unless --raw is set)")
    s.add_argument("--limit", type=int, default=10, help="maximum matches per section (default: 10)")
    s.add_argument("--kind", choices=model.KINDS, help="filter entries by kind")
    s.add_argument("--relevance", choices=model.RELEVANCE,
                   help="filter entries by studio relevance (skips questions and catalogues)")
    s.add_argument("--field", help="filter entries and questions by research field")
    s.add_argument("--tag", help="filter entries and questions by topic tag")
    s.add_argument("--since", metavar="YYYY-MM-DD",
                   help="filter entries and questions dated on or after YYYY-MM-DD")
    s.add_argument("--until", metavar="YYYY-MM-DD",
                   help="filter entries and questions dated on or before YYYY-MM-DD")
    scope = s.add_mutually_exclusive_group()
    scope.add_argument("--entries-only", action="store_true", help="search entries and questions only, skip catalogues")
    scope.add_argument("--catalog-only", action="store_true", help="search external catalogues only, skip entries and questions")
    s.add_argument("--raw", action="store_true", help="pass the query to FTS5 unquoted (AND/OR/NEAR, prefix*)")
    s.add_argument("--exact", action="store_true",
                   help="whole words in the same case, no stemming: `PAIR` finds the product, not 'pairs' (incompatible with --raw)")

    s = add("show", cmd_show, "show one entry, question or <catalog>:<item>")
    s.add_argument("id", help="entry id, question id, or <catalog>:<item>")

    s = add("list", cmd_list, "list entries, newest first")
    s.add_argument("--kind", choices=model.KINDS, help="filter by entry kind")
    s.add_argument("--relevance", choices=model.RELEVANCE, help="filter by studio relevance")
    s.add_argument("--status", choices=model.STATUS, help="filter by entry status")
    s.add_argument("--field", help="filter by research field")
    s.add_argument("--tag", help="filter by tag")
    s.add_argument("--since", metavar="YYYY-MM-DD", help="filter entries dated on or after YYYY-MM-DD")
    s.add_argument("--until", metavar="YYYY-MM-DD", help="filter entries dated on or before YYYY-MM-DD")
    s.add_argument("--limit", type=int, help="maximum entries to return")

    s = add("tools", cmd_tools, "list the studio instruments this seat can use")
    s.add_argument("--status", choices=model.INSTRUMENT_STATUS, help="filter instruments by status")

    s = add("stats", cmd_stats, "counts by kind, field, source tier, claim confidence and optional local search misses")
    s.add_argument("--usage", action="store_true", help="include local zero-hit search count and most frequent misses")

    s = add("new", cmd_new, "scaffold a new entry file from the template", json_flag=False)
    s.add_argument("title", help="entry title")
    s.add_argument("--kind", choices=model.KINDS, default="finding", help="entry kind (default: finding)")
    s.add_argument("--relevance", choices=model.RELEVANCE, default="reference", help="studio relevance (default: reference)")
    s.add_argument("--field", action="append", help="research field (repeatable; default: general)")
    s.add_argument("--tag", action="append", help="topic tag (repeatable)")
    s.add_argument("--id", help="explicit entry id (default: YYYY-MM-DD-<slug>)")
    s.add_argument("--date", help="entry date as YYYY-MM-DD (default: today)")

    s = add("new-question", cmd_new_question, "scaffold a new question file under questions/", json_flag=False)
    s.add_argument("title", help="question title")
    s.add_argument("--field", action="append", help="research field (repeatable; default: general)")
    s.add_argument("--tag", action="append", help="topic tag (repeatable)")
    s.add_argument("--id", help="explicit question id (default: YYYY-MM-DD-<slug>)")
    s.add_argument("--date", help="question date as YYYY-MM-DD (default: today)")
    s.add_argument("--status", choices=questions.STATUSES, default="open", help="question status (default: open)")
    s.add_argument("--answered-by", action="append", metavar="CLAIM_ID",
                   help="existing claim id(s) answering this question (repeatable)")

    s = add("questions", cmd_questions, "list question files under questions/")
    s.add_argument("--status", choices=questions.STATUSES, help="filter by question status")
    s.add_argument("--field", help="filter by research field")
    s.add_argument("--tag", help="filter by topic tag")
    s.add_argument("--since", metavar="YYYY-MM-DD", help="filter questions dated on or after YYYY-MM-DD")
    s.add_argument("--until", metavar="YYYY-MM-DD", help="filter questions dated on or before YYYY-MM-DD")
    s.add_argument("--limit", type=int, help="maximum questions to return")

    s = add("claims", cmd_claims, "list claims with id/state/relations, or assign stable claim ids to an entry")
    s.add_argument("action", nargs="?", choices=("list", "assign"), default="list",
                   help="sub-action: list (default) or assign")
    s.add_argument("entry", nargs="?", help="assign: entry id or file path")
    s.add_argument("--state", choices=model.CONFIDENCE, help="list: filter by claim state")
    s.add_argument("--entry", dest="entry_filter", help="list: filter by entry id")
    s.add_argument("--field", help="list: filter by entry research field")
    s.add_argument("--unlinked", action="store_true", help="list: show only unlinked claims")
    s.add_argument("--since", metavar="YYYY-MM-DD", help="list: filter entries dated on or after YYYY-MM-DD")
    s.add_argument("--until", metavar="YYYY-MM-DD", help="list: filter entries dated on or before YYYY-MM-DD")
    s.add_argument("--limit", type=int, help="list: maximum claims to return")

    s = add("reconcile", cmd_reconcile,
            "propagate supersedes/contradicts/supports links from an entry to the cited claims in target entries")
    s.add_argument("entry", help="entry id or file path")

    s = add("similar", cmd_similar,
            "list claims in other entries closest to each claim of one entry or ad-hoc text (read-only FTS5)")
    s.add_argument("entry", nargs="?", help="entry id or file path (omit when using --text)")
    s.add_argument("--text", help="ad-hoc claim text to search without an entry file")
    s.add_argument("--claim", help="filter to one claim in entry (by c-... id or 0-based ordinal)")
    s.add_argument("--state", action="append", choices=model.CONFIDENCE,
                   help="filter candidate hits by claim state (repeatable)")
    s.add_argument("--field", action="append",
                   help="filter candidate hits by entry research field (repeatable)")
    s.add_argument("--limit", type=int, default=5, help="closest claims per claim (default: 5)")

    s = add("digest", cmd_digest,
            "summarize entries, claims and questions changed across a git ref or YYYY-MM-DD range (read-only)")
    s.add_argument("--since", required=True, metavar="REF_OR_DATE",
                   help="git ref (tag, branch, commit SHA) or YYYY-MM-DD date (first-parent commit on HEAD at or before that day)")
    s.add_argument("--until", metavar="REF_OR_DATE",
                   help="optional end git ref or YYYY-MM-DD date (default: current working tree)")
    s.add_argument("--field", action="append",
                   help="filter entries, claims and questions by research field (repeatable, matches any)")
    s.add_argument("--kind", action="append", choices=model.KINDS,
                   help="filter by kind (repeatable; entries match kind and questions are included only when 'question' is given)")

    s = add("sync", cmd_sync, "rewrite bound numbers in Markdown files from experiment JSON artifacts")
    s.add_argument("paths", nargs="*", help="files or folders to sync (default: entries, questions, briefs, experiments)")
    s.add_argument("--check", action="store_true", help="change nothing; exit 1 if any bound literal differs")

    s = add("new-experiment", cmd_new_experiment,
            "scaffold experiments/<name>/ with experiment.json, data/, results/, scripts/ and a gitignored staging/",
            json_flag=False)
    s.add_argument("name", help="experiment folder name under experiments/")
    s.add_argument("--title", help="the README's title (default: the name)")
    s.add_argument("--template", help="the handbook page the design follows, e.g. model-comparisons")

    s = add("layout", cmd_layout,
            "write docs/layout.json, the baseline of files and folders that predate the size and record rules",
            json_flag=False)
    s.add_argument("action", choices=("baseline",), help="layout action: baseline")
    s.add_argument("--allow-growth", action="store_true",
                   help="let the baseline grow (a reviewed change: say why in the PR)")

    s = add("catalog", cmd_catalog, "work with external catalogues")
    s.add_argument("action", choices=("list", "lanes", "families", "sync"),
                   help="catalogue action: list, lanes, families, or sync")
    s.add_argument("name", nargs="?", default="nvidia-skills",
                   help="catalogue folder name under catalogs/ (default: nvidia-skills)")
    s.add_argument("--fit", choices=catalog.FITS, help="list: filter by studio fit")
    s.add_argument("--family", help="list: filter by item family")
    s.add_argument("--lane", help="e.g. 'GPU Development' (see `rnd catalog lanes`)")
    s.add_argument("--force", action="store_true",
                   help="sync: re-fetch upstream snapshot even when the commit SHA is unchanged")

    s = add("readouts", cmd_readouts,
            "search the readouts knowledge bases (read-only; pass --root or set $RND_READOUTS)")
    s.add_argument("query", nargs="*", help="search terms (omit or pass --list to list knowledge bases)")
    s.add_argument("--kb", help="limit to one knowledge base, e.g. vocology-knowledge")
    s.add_argument("--limit", type=int, default=5, help="results per knowledge base")
    s.add_argument("--any", action="store_true", help="match any word instead of all of them")
    s.add_argument("--list", action="store_true", help="list the knowledge bases")
    s.add_argument("--show", metavar="KB:SLUG", help="show one full entry by <kb>:<slug> (read-only)")
    s.add_argument("--root", help="readouts checkout (overrides $RND_READOUTS)")

    s = add("change", cmd_change, "record a changelog fragment under changes/ without touching the version or CHANGELOG.md",
            json_flag=False)
    s.add_argument("text", help="one-line changelog entry text")
    s.add_argument("--level", default="nano", choices=release.LEVELS,
                   help="bump level for this fragment (default: nano)")

    s = add("bump", cmd_bump,
            "consume fragments under changes/ (or raise the version directly) and write one CHANGELOG section",
            json_flag=False)
    s.add_argument("level", nargs="?", default=None, choices=release.LEVELS,
                   help="major|minor|patch: the tool; micro: library structure; nano: library content (default when no fragments)")
    s.add_argument("--note", action="append", help="an extra CHANGELOG line (repeatable)")
    s.add_argument("--dry-run", action="store_true", help="print the new version and CHANGELOG section only")

    s = add("datapack", cmd_datapack, "build, list or verify data packs (bulk data hosted outside the clone)")
    s.add_argument("action", choices=("list", "build", "verify"), help="datapack action: list, build, or verify")
    s.add_argument("target", nargs="?", help="pack name (folder under datapacks/)")
    s.add_argument("--source", help="build: the folder the files come from, relative to the library")
    s.add_argument("--copy", help="verify: a downloaded copy of the pack")

    s = add("probe", cmd_probe,
            "licence, latest release, gating, telemetry hits and library hits for a GitHub repo, "
            "Hugging Face model, PyPI project or npm package")
    s.add_argument("urls", nargs="+", metavar="url", help="repository, model, or package URL(s) to inspect")

    s = add("collect", cmd_collect,
            "copy an experiment's trimmed records from a tool repository at pinned commits (experiments/<name>/collect.json)")
    s.add_argument("name", nargs="?", help="experiment folder; omit to list the collected experiments")
    s.add_argument("--clone", help="the source repository's clone (default: ../<sibling> next to the library)")
    s.add_argument("--check", action="store_true",
                   help="recompute every output and exit 1 if any differs from the committed file")

    s = add("watch", cmd_watch,
            "check the watchlist's sources (releases, commits, models, feeds, pages) for items new since the last check")
    s.add_argument("--list", help="the watchlist (default: docs/watchlist.json in the library)")
    s.add_argument("--state", help="the state file (default: $RND_WATCH_STATE, else ~/.rnd/watch-state.json)")
    s.add_argument("--only", action="append", metavar="ID", help="check one source (repeatable)")
    s.add_argument("--since", metavar="YYYY-MM-DD",
                   help="include items published on or after YYYY-MM-DD (or ISO timestamp), even on first run")
    s.add_argument("--no-save", action="store_true", help="report without recording what was seen")

    s = add("abmine", cmd_abmine,
            "ab_dataminer: where and how much the arms of an A/B run differ, from a record of greedy generations "
            "with top-K logprobs (Δz per step, forks, drift, tie-breaks, OLLAMA_DEBUG logs); no GPU")
    s.add_argument("action", choices=("analyze",), help="abmine action: analyze")
    s.add_argument("record", help="the run's JSON-lines record")
    s.add_argument("--log", action="append", metavar="ARM=PATH", help="an arm's OLLAMA_DEBUG server log (repeatable)")
    s.add_argument("--arm", action="append", help="limit to these arms, in this order; the first is the reference of each pair")
    s.add_argument("--reference", help="an arm to break ties at the other arms' forks")

    s = add("runs", cmd_runs, "list recorded runs, or record one from a window's outcome.json into experiment.json")
    s.add_argument("action", nargs="?", default="list", choices=("list", "record"),
                   help="sub-action: list (default) or record")
    s.add_argument("--experiment", help="list: filter; record: the experiment folder to write to")
    s.add_argument("--from", dest="source", metavar="OUTCOME_JSON", help="record: the window's outcome.json")
    s.add_argument("--venue", choices=layout.VENUES, help="list: filter; record: when outcome.json lacks it")
    s.add_argument("--cost-unit", choices=layout.COST_UNITS, help="list: filter; record: when outcome.json lacks it")
    s.add_argument("--outcome", choices=layout.OUTCOMES, help="list: filter")
    s.add_argument("--date", help="record: YYYY-MM-DD, when outcome.json lacks it")
    s.add_argument("--id", help="record: the run id, when outcome.json has no window")
    s.add_argument("--projected-cost", type=float, help="record: the projection made before the run")
    s.add_argument("--raw-manifest", help="record: the run's manifest id in rnd-data")
    s.add_argument("--pin", action="append", metavar="KEY=VALUE",
                   help="record: a pin (repeatable); list: match KEY=VALUE or a substring of pins (repeatable)")
    s.add_argument("--replace", action="store_true", help="record: overwrite a run already recorded with this id")

    s = add("ledger", cmd_ledger, "an experiment's spending per cost unit against its budgets, computed from its runs")
    s.add_argument("experiment", help="experiment folder name under experiments/")

    s = add("raw", cmd_raw, "ingest raw run outputs into rnd-data (public) and rnd-data-private, verify them, or "
            "reapply a rules file's licences", json_flag=False)
    s.add_argument("action", choices=("ingest", "private", "verify", "relicense"),
                   help="raw store action: ingest, private, verify, or relicense")
    s.add_argument("source", nargs="?", help="ingest/private: the folder to read (its files are not changed, except that --link makes each "
                   "hard-linked file read-only)")
    s.add_argument("--prefix", help="ingest, relicense: the run ids' first part, e.g. receipts")
    s.add_argument("--as", dest="name", help="private: the folder under private/ in rnd-data-private")
    s.add_argument("--reasons", help="a JSON file mapping paths or folder/ prefixes to a private reason")
    s.add_argument("--rules", help="ingest: a rules file (deny by default for content), e.g. docs/raw-data-rules/receipts.json; "
                   "relicense: the file whose licences to reapply")
    s.add_argument("--exclude", action="append", help="a path or folder to leave out (repeatable)")
    s.add_argument("--link", action="store_true",
                   help="ingest: hard-link blobs instead of copying, only from a read-only snapshot on the store's volume; "
                   "each linked source file becomes read-only")
    s.add_argument("--update", action="store_true",
                   help="ingest: replace a run whose source changed since it was ingested (git keeps the old manifest)")
    s.add_argument("--dry-run", action="store_true", help="plan and count; write nothing")
    s.add_argument("--commit", help="ingest: git commit SHA for rnd_commit (default: current library git HEAD)")
    s.add_argument("--public", help="the rnd-data checkout (default: $RND_DATA, else ../rnd-data)")
    s.add_argument("--private", help="the rnd-data-private checkout (default: $RND_DATA_PRIVATE, else ../rnd-data-private)")
    s.add_argument("--run", help="verify: one run id")
    s.add_argument("--deep", action="store_true", help="verify: re-hash every blob, not only check its size")
    s.add_argument("--json", action="store_true",
                   help="verify: the result as JSON (counts, the checked public git files, problems as {rule, where})")
    s.add_argument("--public-only", action="store_true",
                   help="verify: only what a public clone can check (CI): git copies, plus files no manifest names, the "
                        "private tag, private-looking names and machine paths; skips the blob store and the companion")
    s.add_argument("--require-private", action="store_true",
                   help="verify: fail if rnd-data-private or its manifest.json is missing (incompatible with --public-only)")

    s = add("where", cmd_where, "where a file's bytes are: every name and copy, by SHA-256 or path")
    s.add_argument("key", metavar="SHA256_OR_PATH", help="SHA-256 prefix (8+ hex chars) or relative file path")

    s = add("sql", cmd_sql, "run a read-only SQL query against the index")
    s.add_argument("query", help="read-only SQL query to execute against the index")
    s.add_argument("--limit", type=int, default=SQL_DEFAULT_LIMIT,
                   help=f"maximum rows to fetch (default: {SQL_DEFAULT_LIMIT}, max: {SQL_MAX_LIMIT})")
    s.add_argument("--header", action="store_true",
                   help="print column names as the first row in text output")

    s = add("bench", cmd_bench, "export the structured Research Bench JSON dataset from the index")
    s.add_argument("action", choices=("export",), help="bench action: export")
    s.add_argument("--out", metavar="PATH", help="write JSON payload to PATH (atomic); omit to print JSON to stdout")

    s = add("serve", cmd_serve, "start the local loopback Research Bench web app backed by SQLite FTS5", json_flag=False)
    s.add_argument("--host", default="127.0.0.1", help="loopback bind address (default: 127.0.0.1)")
    s.add_argument("--port", type=int, default=8765, help="TCP port to listen on (default: 8765; 0 for ephemeral)")
    s.add_argument("--no-open", action="store_true", help="do not open a browser window automatically")
    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_check:
        if args.cmd is not None:
            return fail("USAGE", "--self-check cannot be combined with a subcommand", "run `rnd --self-check [--json]`")
        try:
            return cmd_self_check(args) or 0
        except KeyboardInterrupt:
            return fail("INTERRUPTED", "stopped by the user", exit_code=3)
        except Exception as exc:
            if args.debug:
                traceback.print_exc()
            return fail("INTERNAL", f"{type(exc).__name__}: {exc}",
                        "rerun with --debug for the traceback, and report it if it persists", 3)
    if not args.cmd:
        parser.error("the following arguments are required: COMMAND")
    global ROOT
    if args.library:
        ROOT = find_root(args.library)
    # `rnd raw` works on rnd-data alone, such as in rnd-data's CI, when the store is named.
    raw_alone = args.cmd == "raw" and (getattr(args, "public", None) or os.environ.get("RND_DATA"))
    if args.cmd not in ("readouts", "abmine") and not raw_alone and (ROOT is None or not is_library(ROOT)):
        where = ""
        if args.library and ROOT is not None:
            where = f" (checked {ROOT} from --library)"
        elif os.environ.get("RND_ROOT"):
            checked = ROOT if ROOT is not None else Path(os.environ["RND_ROOT"]).resolve()
            where = f" (checked {checked} from $RND_ROOT)"
        return fail("NO_LIBRARY", f"no rnd library here{where} (a folder with entries/ and instruments/)",
                    "run inside a clone of mcp-tool-shop-org/rnd, or pass --library / set RND_ROOT")
    try:
        return args.fn(args) or 0
    except MissingExtraError as exc:
        return fail(exc.code, str(exc), exc.hint)
    except KeyboardInterrupt:
        return fail("INTERRUPTED", "stopped by the user", exit_code=3)
    except Exception as exc:  # last resort: a structured error, never a raw stack by default
        if args.debug:
            traceback.print_exc()
        return fail("INTERNAL", f"{type(exc).__name__}: {exc}",
                    "rerun with --debug for the traceback, and report it if it persists", 3)
