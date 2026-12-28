"""Federated, read-only search over the studio's readouts knowledge bases.

readouts (a separate monorepo) holds study-swarm-built, verified SQLite knowledge
bases: models, engines, training, sprites, vocology, Godot, Blender, Rust and more.
Its root index.json lists each KB with its database and FTS5 table, so one search
can fan out across all of them without copying anything into this repo.
"""

import contextlib
import difflib
import json
import os
import re
import sqlite3
from pathlib import Path, PureWindowsPath

DEFAULT_ROOT = "E:/AI/readouts"
_FTS_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class ReadoutsError(RuntimeError):
    """Structured error raised when reading or searching readouts knowledge bases."""

    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def root_dir(override=None):
    """Return the readouts checkout path from `override`, `$RND_READOUTS`, or `DEFAULT_ROOT`."""
    return Path(override or os.environ.get("RND_READOUTS") or DEFAULT_ROOT)


def knowledge_bases(root):
    """Load and validate knowledge base entries from `root/index.json`."""
    index = Path(root) / "index.json"
    if not index.is_file():
        raise ReadoutsError("READOUTS_MISSING", f"no readouts index at {index.as_posix()}",
                            "clone readouts there, or set RND_READOUTS / --root to its checkout")
    try:
        raw = index.read_text(encoding="utf-8")
    except OSError as exc:
        raise ReadoutsError(
            "READOUTS_UNREADABLE",
            f"cannot read {index.as_posix()}: {exc}",
            "check file permissions and I/O access to index.json",
        )
    except UnicodeDecodeError as exc:
        raise ReadoutsError("READOUTS_INDEX_INVALID", f"{index.as_posix()} is not a readouts index: {exc}",
                            "regenerate it with readouts' shared/gen_root_index.py")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("knowledge_bases"), list):
            raise ValueError("'knowledge_bases' must be a list")
        kbs = data["knowledge_bases"]
        for i, entry in enumerate(kbs):
            if not isinstance(entry, dict):
                raise ValueError(f"knowledge_bases[{i}] must be an object")
            kb_name = entry.get("name") or entry.get("kb")
            if not isinstance(kb_name, str) or not kb_name.strip():
                raise ValueError(f"knowledge_bases[{i}] requires a non-empty 'name' or 'kb'")
        return kbs
    except (ValueError, KeyError) as exc:
        raise ReadoutsError("READOUTS_INDEX_INVALID", f"{index.as_posix()} is not a readouts index: {exc}",
                            "regenerate it with readouts' shared/gen_root_index.py")


def prefix_query(text, any_word=False):
    """Quote each word and match it as a prefix, so 'listener' also finds 'listeners'.
    Words are ANDed by default; any_word=True ORs them for exploration."""
    words = re.findall(r"[\w.+#]+", text, flags=re.UNICODE)
    return (" OR " if any_word else " ").join('"' + w.replace('"', "") + '"*' for w in words)


def _sqlite_remediation(exc: sqlite3.Error) -> str:
    msg = str(exc).lower()
    if "unable to open" in msg or "readonly" in msg or "locked" in msg:
        return "verify file permissions and that the database is not locked"
    if "no such table" in msg:
        return "rebuild the KB database or regenerate index.json"
    return "verify file permissions or rebuild the KB database / index.json"


def _resolve_kb_db(root_res: Path, entry: dict) -> tuple[str, str, Path]:
    """Validate an index.json KB entry and resolve its contained SQLite database path."""
    name = entry.get("name") or entry.get("kb")
    fts, db_rel = entry.get("fts"), entry.get("db")
    entry_issues = []
    if not isinstance(fts, str) or not fts:
        entry_issues.append("missing or non-string 'fts'")
    elif not _FTS_IDENT_RE.fullmatch(fts):
        entry_issues.append(f"invalid 'fts' identifier {fts!r}")
    if not isinstance(db_rel, str) or not db_rel:
        entry_issues.append("missing or non-string 'db'")
    if entry_issues:
        raise ReadoutsError(
            "READOUTS_INDEX_INVALID",
            f"{name}: index entry has no usable fts/db ({'; '.join(entry_issues)})",
            "regenerate index.json with readouts' shared/gen_root_index.py",
        )
    if (
        "\x00" in db_rel
        or "\\" in db_rel
        or ":" in db_rel
        or os.path.splitdrive(db_rel)[0]
        or PureWindowsPath(db_rel).drive
        or PureWindowsPath(db_rel).is_absolute()
        or db_rel.startswith("/")
    ):
        raise ReadoutsError(
            "READOUTS_INDEX_INVALID",
            f"{name}: database path escapes readouts root: {db_rel}",
            "use a relative POSIX database path contained inside the readouts root",
        )
    db = root_res / db_rel
    try:
        db_res = db.resolve()
    except OSError as exc:
        raise ReadoutsError(
            "READOUTS_UNREADABLE",
            f"{name}: {exc}",
            "check database path validity and filesystem permissions",
        ) from exc
    if not db_res.is_relative_to(root_res):
        raise ReadoutsError(
            "READOUTS_INDEX_INVALID",
            f"{name}: database path escapes readouts root: {db_rel}",
            "use a relative POSIX database path contained inside the readouts root",
        )
    if not db_res.is_file():
        raise ReadoutsError(
            "READOUTS_MISSING",
            f"{name}: database missing at {db_rel}",
            "verify the KB database exists or regenerate index.json",
        )
    return fts, db_rel, db_res


def show(root=None, kb="", slug="") -> dict:
    """Return full read-only entry details for `(kb, slug)` from a readouts KB SQLite DB."""
    root_path = root_dir(root)
    kbs = knowledge_bases(root_path)
    avail = sorted({str(entry.get("name") or entry.get("kb")) for entry in kbs})
    if not isinstance(kb, str) or not kb or kb not in avail:
        hint = f"available knowledge bases: {', '.join(avail)}" if avail else "no knowledge bases listed in index.json"
        raise ReadoutsError("READOUTS_UNKNOWN_KB", f"unknown knowledge base {kb!r}", hint)
    if not isinstance(slug, str) or not slug.strip():
        raise ReadoutsError(
            "READOUTS_NOT_FOUND",
            f"slug must be a non-empty string for knowledge base {kb!r}",
            f"search available entries with `rnd readouts --kb {kb} <query>`",
        )
    entry = next(e for e in kbs if (e.get("name") or e.get("kb")) == kb)
    name = entry.get("name") or entry.get("kb")
    root_res = root_path.resolve()
    fts, db_rel, db_res = _resolve_kb_db(root_res, entry)
    fts_q = f'"{fts}"'
    try:
        with contextlib.closing(sqlite3.connect(db_res.as_uri() + "?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            row = con.execute(f"SELECT * FROM {fts_q} WHERE slug = ? LIMIT 1", (slug,)).fetchone()
            if row is not None:
                fields = dict(row)
                return {
                    "kb": name,
                    "noun": entry.get("noun", ""),
                    "db": db_rel,
                    "slug": fields.get("slug", slug),
                    "name": fields.get("name", ""),
                    "fields": fields,
                }
            all_slugs = [
                r[0]
                for r in con.execute(f"SELECT slug FROM {fts_q} LIMIT 5000").fetchall()
                if isinstance(r[0], str) and r[0]
            ]
    except sqlite3.Error as exc:
        raise ReadoutsError("READOUTS_UNREADABLE", f"{name}: {exc}", _sqlite_remediation(exc)) from exc

    suggestions = difflib.get_close_matches(slug, all_slugs, n=5, cutoff=0.5)
    if len(suggestions) < 5:
        low = slug.lower()
        for cand in all_slugs:
            if cand not in suggestions and cand.lower().startswith(low):
                suggestions.append(cand)
                if len(suggestions) >= 5:
                    break
    hint = (
        f"did you mean: {', '.join(suggestions)}"
        if suggestions
        else f"search available entries with `rnd readouts --kb {name} <query>`"
    )
    raise ReadoutsError("READOUTS_NOT_FOUND", f"no entry {slug!r} in knowledge base {name!r}", hint)


def search(root, text, limit=5, kb=None, any_word=False):
    """Return (results, problems). Results are grouped per KB in best-match order."""
    if not isinstance(text, str):
        raise ReadoutsError("READOUTS_BAD_QUERY", "search query must be a string", "pass text words to search")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ReadoutsError("READOUTS_BAD_LIMIT", f"limit must be a positive integer, got {limit!r}",
                            "pass a positive integer limit >= 1")
    kbs = knowledge_bases(root)
    if kb is not None:
        avail = sorted({str(entry.get("name") or entry.get("kb")) for entry in kbs})
        if kb not in avail:
            hint = f"available knowledge bases: {', '.join(avail)}" if avail else "no knowledge bases listed in index.json"
            raise ReadoutsError("READOUTS_UNKNOWN_KB", f"unknown knowledge base {kb!r}", hint)
    query = prefix_query(text, any_word)
    if not query:
        if text.strip():
            return [], [f"query {text!r} contains no searchable tokens (letters, digits, '_', '.', '+', or '#')"]
        return [], []
    root_res = Path(root).resolve()
    results, problems = [], []
    for entry in kbs:
        name = entry.get("name") or entry.get("kb")
        if kb is not None and name != kb:
            continue
        try:
            fts, db_rel, db_res = _resolve_kb_db(root_res, entry)
        except ReadoutsError as exc:
            problems.append(str(exc))
            continue
        try:
            fts_q = f'"{fts}"'
            with contextlib.closing(sqlite3.connect(db_res.as_uri() + "?mode=ro", uri=True)) as con:
                rows = con.execute(
                    f"SELECT slug, name, snippet({fts_q}, -1, '[', ']', ' … ', 14), bm25({fts_q}) "
                    f"FROM {fts_q} WHERE {fts_q} MATCH ? ORDER BY bm25({fts_q}) LIMIT ?",
                    (query, limit)).fetchall()
        except sqlite3.Error as exc:
            problems.append(f"{name}: {exc} ({_sqlite_remediation(exc)})")
            continue
        for slug, title, snip, rank in rows:
            results.append({"kb": name, "noun": entry.get("noun", ""), "slug": slug, "name": title,
                            "snip": " ".join((snip or "").split()), "rank": rank, "db": db_rel})
    best = {}
    for r in results:
        rank = r["rank"] if r["rank"] is not None else float("inf")
        best[r["kb"]] = min(best.get(r["kb"], float("inf")), rank)
    results.sort(key=lambda r: (best[r["kb"]], r["kb"], r["rank"] if r["rank"] is not None else float("inf")))
    return results, problems
