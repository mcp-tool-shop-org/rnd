"""The SQLite index (rnd.db). Always rebuildable from the files; never edited."""

from collections import Counter
import contextlib
import errno
import hashlib
import json
import os
import re
import sqlite3
import stat
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from . import catalog, model, questions, runs

SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE entries (
  id TEXT PRIMARY KEY, path TEXT, title TEXT, date TEXT, kind TEXT,
  relevance TEXT, status TEXT, fields TEXT, tags TEXT, body TEXT,
  relevance_note TEXT, extra TEXT);
CREATE TABLE entry_fields (entry_id TEXT, field TEXT);
CREATE TABLE entry_tags (entry_id TEXT, tag TEXT);
CREATE TABLE sources (entry_id TEXT, ord INTEGER, tier TEXT, url TEXT, label TEXT);
CREATE TABLE claims (entry_id TEXT, ord INTEGER, id TEXT, state TEXT, confidence TEXT, text TEXT, via TEXT, relations TEXT);
CREATE TABLE claim_relations (src_entry_id TEXT, src_id TEXT, rel TEXT, dst_id TEXT, dst_entry_id TEXT);
CREATE TABLE links (src TEXT, dst TEXT);
CREATE TABLE questions (
  id TEXT PRIMARY KEY, path TEXT, title TEXT, date TEXT,
  status TEXT, fields TEXT, tags TEXT, answered_by TEXT, body TEXT);
CREATE TABLE question_fields (question_id TEXT, field TEXT);
CREATE TABLE question_tags (question_id TEXT, tag TEXT);
CREATE TABLE catalogs (name TEXT PRIMARY KEY, title TEXT, upstream TEXT, ref TEXT,
  synced_at TEXT, license TEXT, count INTEGER, lanes TEXT);
CREATE TABLE catalog_items (catalog TEXT, name TEXT, family TEXT, lanes TEXT, description TEXT,
  license TEXT, path TEXT, url TEXT, bytes INTEGER, fit TEXT, note TEXT, family_note TEXT,
  PRIMARY KEY (catalog, name));
CREATE VIRTUAL TABLE entries_fts USING fts5(id UNINDEXED, title, tags, body, tokenize='porter unicode61');
CREATE VIRTUAL TABLE claims_fts USING fts5(entry_id UNINDEXED, ord UNINDEXED, text, tokenize='porter unicode61');
CREATE VIRTUAL TABLE questions_fts USING fts5(id UNINDEXED, title, fields, body, tokenize='porter unicode61');
CREATE VIRTUAL TABLE catalog_fts USING fts5(catalog UNINDEXED, name, family, description, note, lanes,
  tokenize='porter unicode61');
CREATE TABLE experiments (name TEXT PRIMARY KEY, status TEXT, template TEXT, design TEXT);
CREATE TABLE runs (experiment TEXT, id TEXT, venue TEXT, hardware TEXT, date TEXT, cost REAL, cost_unit TEXT,
  cost_basis TEXT, cap REAL, projected_cost REAL, outcome TEXT, why TEXT, raw_manifest_id TEXT, pins TEXT,
  PRIMARY KEY (experiment, id));
CREATE TABLE budgets (experiment TEXT, cost_unit TEXT, cap REAL, set_by TEXT, excludes TEXT, excludes_why TEXT,
  reconciled TEXT, phases TEXT, PRIMARY KEY (experiment, cost_unit));
CREATE TABLE files (sha256 TEXT PRIMARY KEY, bytes INTEGER, tier TEXT, licence TEXT);
CREATE TABLE manifest_files (manifest_id TEXT, path TEXT, sha256 TEXT, PRIMARY KEY (manifest_id, path));
CREATE TABLE copies (sha256 TEXT, store TEXT, location TEXT);
CREATE INDEX idx_copies ON copies(sha256);
CREATE INDEX idx_manifest_sha ON manifest_files(sha256);
CREATE INDEX idx_fields ON entry_fields(field);
CREATE INDEX idx_tags ON entry_tags(tag);
CREATE INDEX idx_claims_id ON claims(id);
CREATE INDEX idx_claims_state ON claims(state);
CREATE INDEX idx_question_fields ON question_fields(field);
CREATE INDEX idx_question_tags ON question_tags(tag);
CREATE INDEX idx_claims_entry_ord ON claims(entry_id, ord);
CREATE INDEX idx_sources_entry_ord ON sources(entry_id, ord);
CREATE INDEX idx_links_dst ON links(dst);
CREATE INDEX idx_claim_rel_src ON claim_relations(src_id);
CREATE INDEX idx_claim_rel_dst ON claim_relations(dst_id);
"""


def default_db(root):
    return Path(os.environ.get("RND_DB") or Path(root) / "rnd.db")


def misses_path(root, db_path=None):
    return Path(db_path or default_db(root)).with_suffix(".misses.jsonl")


def usage_disabled():
    return os.environ.get("RND_NO_USAGE", "").strip().lower() in ("1", "true", "yes")


def _guard_not_instruments(root, path):
    inst = (Path(root) / "instruments").resolve()
    if Path(path).resolve().is_relative_to(inst):
        raise ValueError(f"refusing to write {path} inside instruments/")


SCHEMA_ID = hashlib.sha256(SCHEMA.encode("utf-8")).hexdigest()[:12]
REQUIRED_TABLES = frozenset(re.findall(r"CREATE\s+(?:VIRTUAL\s+)?TABLE\s+([a-z_][a-z0-9_]*)", SCHEMA))
FTS_TABLES = ("entries_fts", "claims_fts", "questions_fts", "catalog_fts")


def is_locked_error(exc):
    """True when an SQLite OperationalError indicates the database is locked or busy."""
    if not isinstance(exc, sqlite3.OperationalError):
        return False
    msg = str(exc).lower()
    return "locked" in msg or "busy" in msg


def probe_fts5():
    """Return True when the SQLite runtime supports the FTS5 virtual-table extension."""
    try:
        with contextlib.closing(sqlite3.connect(":memory:")) as con:
            con.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(x)")
        return True
    except sqlite3.Error:
        return False


def _open_probed_db(db_path):
    """Open `db_path` read-only and verify required tables, FTS5 vtables, and fingerprint."""
    if not db_path.is_file():
        return False, None, None
    con = None
    try:
        con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
        con.execute("PRAGMA query_only = ON")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not REQUIRED_TABLES <= tables:
            return False, None, None
        for fts in FTS_TABLES:
            con.execute(f"SELECT 1 FROM {fts} LIMIT 1").fetchone()
        row = con.execute("SELECT value FROM meta WHERE key='fingerprint'").fetchone()
        ret = con
        con = None
        return True, (row[0] if row else None), ret
    except sqlite3.OperationalError as exc:
        if is_locked_error(exc):
            raise
        return False, None, None
    except sqlite3.DatabaseError:
        return False, None, None
    finally:
        if con is not None:
            con.close()


def _probe_db(db_path):
    """Open `db_path` read-only and verify required tables, FTS5 vtables, and fingerprint."""
    valid, fp, con = _open_probed_db(db_path)
    if con is not None:
        con.close()
    return valid, fp


_FINGERPRINT_RE = re.compile(r"[0-9a-f]{12}:(?:[0-9a-f]{24}|\d+:\d+)")


def _is_outdated_schema_db(db_path):
    """True when `db_path` is a healthy SQLite rnd index built with a different SCHEMA_ID."""
    if not db_path.is_file():
        return False
    try:
        with contextlib.closing(sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)) as con:
            qc = con.execute("PRAGMA quick_check(1)").fetchone()
            if not qc or qc[0] != "ok":
                return False
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "meta" not in tables or "entries" not in tables:
                return False
            row = con.execute("SELECT value FROM meta WHERE key='fingerprint'").fetchone()
            fp = row[0] if row else None
            if not isinstance(fp, str) or not _FINGERPRINT_RE.fullmatch(fp):
                return False
            return fp.partition(":")[0] != SCHEMA_ID
    except sqlite3.OperationalError as exc:
        if is_locked_error(exc):
            raise
        return False
    except sqlite3.DatabaseError:
        return False


def inspect_db(root, db_path=None):
    """Read-only inspection of the index file without creating or modifying rnd.db."""
    target = Path(db_path) if db_path is not None else (default_db(root) if root is not None else None)
    if target is None:
        return {"path": None, "exists": False, "valid": False, "fresh": None, "locked": False, "schema_outdated": False}
    info = {
        "path": str(target),
        "exists": target.exists(),
        "valid": False,
        "fresh": None,
        "locked": False,
        "schema_outdated": False,
    }
    if not info["exists"]:
        if root is not None and (Path(root) / "entries").is_dir():
            info["fresh"] = False
        return info
    if target.is_dir():
        info["fresh"] = False
        return info
    try:
        valid, existing_fp = _probe_db(target)
        if not valid and _is_outdated_schema_db(target):
            info["valid"] = True
            info["fresh"] = False
            info["schema_outdated"] = True
            return info
    except sqlite3.OperationalError as exc:
        if is_locked_error(exc):
            info["locked"] = True
        info["fresh"] = False
        return info
    except OSError:
        info["fresh"] = False
        return info
    info["valid"] = valid
    if not valid:
        info["fresh"] = False
        return info
    if (
        isinstance(existing_fp, str)
        and _FINGERPRINT_RE.fullmatch(existing_fp)
        and existing_fp.partition(":")[0] != SCHEMA_ID
    ):
        info["schema_outdated"] = True
        info["fresh"] = False
        return info
    if root is not None and (Path(root) / "entries").is_dir():
        info["fresh"] = existing_fp == fingerprint(root)
    return info


def fingerprint(root):
    """Cheap change detector over every file the index is built from, and the schema it's built with: an rnd
    upgrade that changes the tables rebuilds the index instead of serving the old one."""
    root_path = Path(root)
    paths = list(model.entry_paths(root_path)) + list(questions.question_paths(root_path))
    for d in catalog.catalog_dirs(root_path):
        paths.extend(p for p in d.glob("*.json"))
    paths.extend(runs.source_paths(root_path))
    registry = root_path / "licences" / "registry.json"
    if registry.exists():
        paths.append(registry)
    root_res = root_path.resolve()
    root_res_str = os.fspath(root_res)
    sep = os.sep
    altsep = os.altsep
    root_res_prefix = root_res_str if root_res_str.endswith(sep) else root_res_str + sep
    root_str = os.fspath(root_path)
    root_prefix = "" if root_str == "." else (root_str if root_str.endswith(sep) else root_str + sep)
    entries = []
    for p in paths:
        try:
            st = os.lstat(p)
        except OSError:
            continue
        is_link = stat.S_ISLNK(st.st_mode)
        if is_link:
            try:
                st = os.stat(p)
            except OSError:
                continue
        rel = None
        if not is_link:
            p_str = os.fspath(p)
            if not (altsep and altsep in p_str):
                if p_str.startswith(root_res_prefix):
                    cand = p_str[len(root_res_prefix):]
                elif root_prefix and p_str.startswith(root_prefix):
                    cand = p_str[len(root_prefix):]
                elif not root_prefix and not os.path.isabs(p_str) and p_str != ".":
                    cand = p_str
                else:
                    cand = None
                if cand and (".." not in cand or ".." not in cand.split(sep)):
                    rel = cand if sep == "/" else cand.replace(sep, "/")
        if rel is None:
            resolved = os.path.realpath(p)
            if resolved.startswith(root_res_prefix):
                cand = resolved[len(root_res_prefix):]
                rel = cand if sep == "/" else cand.replace(sep, "/")
            elif resolved == root_res_str:
                rel = "."
            else:
                rel = Path(p).as_posix()
        entries.append((rel, st.st_mtime_ns, st.st_size))
    h = hashlib.sha256()
    h.update(SCHEMA_ID.encode("ascii"))
    for rel, mtime_ns, size in sorted(set(entries)):
        h.update(f"\0{rel}\t{mtime_ns}\t{size}".encode("utf-8", "surrogateescape"))
    return f"{SCHEMA_ID}:{h.hexdigest()[:24]}"


def build(root, db_path=None):
    """Rebuild the index. Returns (counts, problems). Errors leave the old DB in place."""
    db_path = Path(db_path or default_db(root))
    _guard_not_instruments(root, db_path)
    if db_path.exists() and db_path.is_dir():
        raise IsADirectoryError(errno.EISDIR, "index path is a directory", str(db_path))
    entries, problems = model.load_all(root)
    known_claim_ids = {c["id"] for e in entries for c in e.claims if c["id"]}
    claim_owner = {c["id"]: e.id for e in entries for c in e.claims if c["id"]}
    qs, q_problems = questions.load_all(root, known_claim_ids=known_claim_ids)
    problems.extend(q_problems)
    cats = []
    for d in catalog.catalog_dirs(root):
        meta, items, cat_problems = catalog.load(d)
        problems.extend(model.Problem("error", d.name, p) for p in cat_problems if "no catalog.json" not in p)
        problems.extend(model.Problem("warning", d.name, p) for p in cat_problems if "no catalog.json" in p)
        if meta:
            cats.append((meta, items))
    record_rows, record_problems = runs.index_rows(root)
    problems.extend(model.Problem(level, where, msg) for level, where, msg in record_problems)
    if any(p.level == "error" for p in problems):
        return None, problems

    db_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_str = tempfile.mkstemp(prefix=f".{db_path.stem}.", suffix=".db.tmp", dir=str(db_path.parent))
    os.close(fd)
    tmp = Path(tmp_str)
    try:
        with contextlib.closing(sqlite3.connect(tmp)) as con:
            con.execute("PRAGMA journal_mode = MEMORY")
            con.execute("PRAGMA synchronous = OFF")
            con.executescript(f"BEGIN;\n{SCHEMA}\nCOMMIT;")
            for e in entries:
                con.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                    e.id, e.path, e.title, e.date, e.kind, e.relevance, e.status,
                    json.dumps(e.fields), json.dumps(e.tags), e.body, e.relevance_note,
                    json.dumps(e.extra, ensure_ascii=False)))
                con.executemany("INSERT INTO entry_fields VALUES (?,?)", [(e.id, f) for f in e.fields])
                con.executemany("INSERT INTO entry_tags VALUES (?,?)", [(e.id, t) for t in e.tags])
                con.executemany("INSERT INTO sources VALUES (?,?,?,?,?)",
                                [(e.id, n, s["tier"], s["url"], s["label"]) for n, s in enumerate(e.sources)])
                con.executemany(
                    "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?)",
                    [(e.id, n, c["id"] or None, c["state"], c["confidence"], c["text"], c["via"],
                      json.dumps(c["relations"], sort_keys=True)) for n, c in enumerate(e.claims)],
                )
                if e.claims:
                    con.executemany(
                        "INSERT INTO claims_fts VALUES (?,?,?)",
                        [(e.id, n, model.strip_binding_comments(c["text"])) for n, c in enumerate(e.claims)],
                    )
                rel_rows = [
                    (e.id, c["id"] or "", rel_name, tid, claim_owner.get(tid, ""))
                    for c in e.claims
                    for rel_name, tids in c["relations"].items()
                    for tid in tids
                ]
                if rel_rows:
                    con.executemany("INSERT INTO claim_relations VALUES (?,?,?,?,?)", rel_rows)
                con.executemany("INSERT INTO links VALUES (?,?)", [(e.id, l) for l in e.links])
                con.execute("INSERT INTO entries_fts VALUES (?,?,?,?)",
                            (e.id, e.title, " ".join(e.tags + e.fields), e.body))
            for q in qs:
                con.execute("INSERT INTO questions VALUES (?,?,?,?,?,?,?,?,?)", (
                    q.id, q.path, q.title, q.date, q.status,
                    json.dumps(q.fields), json.dumps(q.tags), json.dumps(q.answered_by), q.body))
                con.executemany("INSERT INTO question_fields VALUES (?,?)", [(q.id, f) for f in q.fields])
                con.executemany("INSERT INTO question_tags VALUES (?,?)", [(q.id, t) for t in q.tags])
                con.execute("INSERT INTO questions_fts VALUES (?,?,?,?)",
                            (q.id, q.title, " ".join(q.fields + q.tags), q.body))
            n_items = 0
            for meta, items in cats:
                con.execute("INSERT INTO catalogs VALUES (?,?,?,?,?,?,?,?)", (
                    meta["name"], meta["title"], meta["upstream"], meta["ref"],
                    meta["synced_at"], meta["license"], meta["count"], json.dumps(meta["lanes"])))
                for it in items:
                    con.execute("INSERT INTO catalog_items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                        meta["name"], it["name"], it["family"], " | ".join(it.get("lanes", [])),
                        it["description"], it["license"],
                        it["path"], it["url"], it.get("bytes", 0), it["fit"], it["note"], it["family_note"]))
                    con.execute("INSERT INTO catalog_fts VALUES (?,?,?,?,?,?)", (
                        meta["name"], it["name"], it["family"], it["description"],
                        " ".join(filter(None, [it["note"], it["family_note"]])),
                        " ".join(it.get("lanes", []))))
                    n_items += 1
            for table, values in record_rows.items():
                if values:
                    marks = ",".join("?" * len(values[0]))
                    con.executemany(f"INSERT INTO {table} VALUES ({marks})", values)
            built = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
            con.executemany("INSERT INTO meta VALUES (?,?)", [
                ("built_at", built), ("fingerprint", fingerprint(root))])
            con.commit()
        os.replace(tmp, db_path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise
    return {"entries": len(entries), "questions": len(qs), "catalogs": len(cats), "catalog_items": n_items,
            "experiments": len(record_rows["experiments"]), "runs": len(record_rows["runs"]),
            "files": len(record_rows["files"])}, problems


_READONLY_AUTHORIZER_OPCODES = frozenset({
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    getattr(sqlite3, "SQLITE_RECURSIVE", 33),
})


def install_readonly_authorizer(con):
    """Restrict a SQLite connection to read-only SELECT queries via set_authorizer."""
    saw_select = False

    def _authorizer(action, arg1, arg2, dbname, _source):
        nonlocal saw_select
        if action == sqlite3.SQLITE_SELECT:
            saw_select = True
            return sqlite3.SQLITE_OK
        if action in _READONLY_AUTHORIZER_OPCODES:
            return sqlite3.SQLITE_OK
        # FTS5 virtual tables internally execute `PRAGMA main.data_version` on first query.
        if (
            saw_select
            and action == sqlite3.SQLITE_PRAGMA
            and arg1 == "data_version"
            and arg2 is None
            and dbname == "main"
        ):
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    if hasattr(con, "set_authorizer"):
        con.set_authorizer(_authorizer)


def connect(root, db_path=None, rebuild=True):
    """Open the index, rebuilding first when any source file changed or the DB is invalid."""
    db_path = Path(db_path or default_db(root))
    _guard_not_instruments(root, db_path)
    if db_path.exists() and db_path.is_dir():
        raise IsADirectoryError(errno.EISDIR, "index path is a directory", str(db_path))
    problems = []
    if rebuild:
        valid_existing, existing_fp, probed_con = _open_probed_db(db_path)
        try:
            stale = not valid_existing or existing_fp != fingerprint(root)
            if not stale and probed_con is not None:
                probed_con.execute("PRAGMA query_only = ON")
                probed_con.row_factory = sqlite3.Row
                ret = probed_con
                probed_con = None
                return ret, problems
        finally:
            if probed_con is not None:
                probed_con.close()
        counts, problems = build(root, db_path)
        if counts is None and not valid_existing:
            return None, problems
    con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        con.execute("PRAGMA query_only = ON")
        con.row_factory = sqlite3.Row
        return con, problems
    except BaseException:
        con.close()
        raise


def fts_query(text, raw=False):
    """Quote each word so hyphens and operators can't break FTS5 syntax."""
    if raw:
        return text
    words = re.findall(r"[\w.+#]+", text, flags=re.UNICODE)
    return " ".join('"' + w.replace('"', '') + '"' for w in words)


def exact_words(text):
    """The query's terms, for --exact: split on spaces, case kept, inner punctuation kept, so `Run:ai` and
    `NeMo-Relay` are each one term and never match `Run` or `NeMo` alone. Quotes and trailing commas are dropped."""
    terms = (t.strip("\"'`,;()[]{}") for t in text.split())
    return [t for t in terms if re.search(r"\w", t)]


def exact_match(words, text):
    """True when every word appears as a whole word, same case, in `text` (no stemming)."""
    return all(re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", text or "") for w in words)


def exact_snippet(words, text, width=60):
    """A short excerpt around the first exact hit, the hit in brackets."""
    for w in words:
        m = re.search(r"(?<![\w])" + re.escape(w) + r"(?![\w])", text or "")
        if m:
            lo, hi = max(0, m.start() - width), min(len(text), m.end() + width)
            return ("… " if lo else "") + text[lo:m.start()] + "[" + m.group(0) + "]" + text[m.end():hi] + (" …" if hi < len(text) else "")
    return ""


def entry_flagged_claims(con, entry_id):
    """Return superseded or disputed claims on an entry, with any replacing/contradicting claim ids."""
    out = []
    for r in con.execute(
        "SELECT id, state, text, relations FROM claims "
        "WHERE entry_id=? AND state IN ('superseded', 'disputed') ORDER BY ord",
        (entry_id,),
    ):
        rels = json.loads(r["relations"] or "{}")
        rel_key = "superseded-by" if r["state"] == "superseded" else "contradicted-by"
        targets = []
        for tid in rels.get(rel_key, []):
            owner = con.execute("SELECT entry_id FROM claims WHERE id=?", (tid,)).fetchone()
            targets.append({"id": tid, "entry_id": owner["entry_id"] if owner else ""})
        out.append({"id": r["id"] or "", "state": r["state"], "text": r["text"], "by": targets})
    return out


def _entries_flagged_claims(con, entry_ids):
    """Batch-load superseded and disputed claims plus target owners for a sequence of entry ids."""
    unique_ids = list(dict.fromkeys(entry_ids))
    by_entry = {eid: [] for eid in unique_ids}
    if not unique_ids:
        return by_entry
    parsed = []
    target_ids = []
    seen_tids = set()
    chunk_size = 500
    for i in range(0, len(unique_ids), chunk_size):
        chunk = unique_ids[i:i + chunk_size]
        marks = ",".join("?" for _ in chunk)
        for r in con.execute(
            f"SELECT entry_id, id, state, text, relations FROM claims "
            f"WHERE entry_id IN ({marks}) AND state IN ('superseded', 'disputed') "
            f"ORDER BY entry_id, ord",
            chunk,
        ):
            rels = json.loads(r["relations"] or "{}")
            rel_key = "superseded-by" if r["state"] == "superseded" else "contradicted-by"
            tids = list(rels.get(rel_key, []))
            for tid in tids:
                if tid not in seen_tids:
                    seen_tids.add(tid)
                    target_ids.append(tid)
            parsed.append((r["entry_id"], r["id"] or "", r["state"], r["text"], tids))
    owners = {}
    for i in range(0, len(target_ids), chunk_size):
        chunk = target_ids[i:i + chunk_size]
        tmarks = ",".join("?" for _ in chunk)
        for o in con.execute(f"SELECT id, entry_id FROM claims WHERE id IN ({tmarks})", chunk):
            owners[o["id"]] = o["entry_id"]
    for eid, cid, state, text, tids in parsed:
        by_entry[eid].append({
            "id": cid,
            "state": state,
            "text": text,
            "by": [{"id": tid, "entry_id": owners.get(tid, "")} for tid in tids],
        })
    return by_entry


def search(con, text, limit=10, raw=False, kind=None, field=None, catalogs=True, entries=True, exact=False,
           relevance=None, tag=None, since=None, until=None):
    """Full-text search. The index stems words (`pair` finds `pairs`, `paired`); with `exact`, results are
    narrowed to rows holding every query word whole and in the same case, so `PAIR` finds the product,
    not the word."""
    q = fts_query(text, raw)
    if not q:
        return [], []
    words = exact_words(text) if exact and not raw else []
    fetch = min(max(limit * 20, 200), 2000) if words else limit
    found_entries, found_items = [], []
    if entries:
        sql = ("SELECT e.id, e.title, e.kind, e.relevance, e.date, e.path, "
               "snippet(entries_fts, 3, '[', ']', ' … ', 12) AS snip, bm25(entries_fts, 0, 8, 4, 1) AS rank, "
               "entries_fts.title AS ft, entries_fts.tags AS fg, entries_fts.body AS fb "
               "FROM entries_fts JOIN entries e ON e.id = entries_fts.id WHERE entries_fts MATCH ?")
        args = [q]
        if kind:
            sql += " AND e.kind = ?"
            args.append(kind)
        if relevance:
            sql += " AND e.relevance = ?"
            args.append(relevance)
        if field:
            sql += " AND e.id IN (SELECT entry_id FROM entry_fields WHERE field = ?)"
            args.append(field)
        if tag:
            sql += " AND e.id IN (SELECT entry_id FROM entry_tags WHERE tag = ?)"
            args.append(tag)
        if since is not None:
            sql += " AND e.date >= ?"
            args.append(since)
        if until is not None:
            sql += " AND e.date <= ?"
            args.append(until)
        sql += " ORDER BY rank LIMIT ?"
        args.append(fetch)
        found_entries = _narrow([dict(r) for r in con.execute(sql, args)], words, ("ft", "fg", "fb"), "fb", limit)
        flagged_map = _entries_flagged_claims(con, [r["id"] for r in found_entries])
        for r in found_entries:
            r["flagged_claims"] = flagged_map.get(r["id"], [])
    has_entry_filter = bool(kind or field or relevance or tag or since is not None or until is not None)
    if catalogs and not has_entry_filter:
        sql = ("SELECT c.catalog, c.name, c.family, c.lanes, c.fit, c.url, "
               "snippet(catalog_fts, 3, '[', ']', ' … ', 14) AS snip, bm25(catalog_fts, 0, 6, 3, 1, 2, 2) AS rank, "
               "catalog_fts.name AS fn, catalog_fts.family AS ff, catalog_fts.description AS fd, catalog_fts.note AS fo "
               "FROM catalog_fts JOIN catalog_items c ON c.catalog = catalog_fts.catalog AND c.name = catalog_fts.name "
               "WHERE catalog_fts MATCH ? ORDER BY rank LIMIT ?")
        found_items = _narrow([dict(r) for r in con.execute(sql, [q, fetch])], words, ("fn", "ff", "fd", "fo"), "fd", limit)
    return found_entries, found_items


def search_questions(con, text, limit=10, raw=False, field=None, exact=False,
                     tag=None, since=None, until=None):
    """Full-text search across open/answered question files."""
    q = fts_query(text, raw)
    if not q:
        return []
    words = exact_words(text) if exact and not raw else []
    fetch = min(max(limit * 20, 200), 2000) if words else limit
    sql = ("SELECT q.id, q.title, q.status, q.date, q.path, q.fields, q.answered_by, "
           "snippet(questions_fts, 3, '[', ']', ' … ', 12) AS snip, bm25(questions_fts, 0, 8, 4, 1) AS rank, "
           "questions_fts.title AS ft, questions_fts.fields AS fg, questions_fts.body AS fb "
           "FROM questions_fts JOIN questions q ON q.id = questions_fts.id WHERE questions_fts MATCH ?")
    args = [q]
    if field:
        sql += " AND q.id IN (SELECT question_id FROM question_fields WHERE field = ?)"
        args.append(field)
    if tag:
        sql += " AND q.id IN (SELECT question_id FROM question_tags WHERE tag = ?)"
        args.append(tag)
    if since is not None:
        sql += " AND q.date >= ?"
        args.append(since)
    if until is not None:
        sql += " AND q.date <= ?"
        args.append(until)
    sql += " ORDER BY rank LIMIT ?"
    args.append(fetch)
    rows = _narrow([dict(r) for r in con.execute(sql, args)], words, ("ft", "fg", "fb"), "fb", limit)
    for r in rows:
        r["fields"] = json.loads(r["fields"] or "[]")
        r["answered_by"] = json.loads(r["answered_by"] or "[]")
    return rows


def record_search_miss(root, query_text, db_path=None, now=None):
    """Append one local line {time, query} beside rnd.db when a search returns nothing."""
    q = str(query_text or "").strip()
    if usage_disabled() or not q:
        return False
    mp = misses_path(root, db_path)
    _guard_not_instruments(root, mp)
    ts = now or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        mp.parent.mkdir(parents=True, exist_ok=True)
        with open(mp, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"time": ts, "query": q}, ensure_ascii=False) + "\n")
    except OSError:
        return False
    return True


def read_search_misses(root, db_path=None, top_n=10):
    """Return total zero-hit search count and most frequent missed queries from the local log."""
    mp = misses_path(root, db_path)
    if not mp.is_file():
        return {"path": mp.name, "misses": 0, "top_misses": []}
    try:
        text = mp.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return {"path": mp.name, "misses": 0, "top_misses": []}
    counts = Counter()
    total = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(row, dict):
            continue
        q = str(row.get("query") or "").strip()
        if q:
            counts[q] += 1
            total += 1
    top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:top_n]
    return {
        "path": mp.name,
        "misses": total,
        "top_misses": [{"query": q, "count": n} for q, n in top],
    }


def _narrow(rows, words, text_keys, snip_key, limit):
    """Drop the full-text columns; with exact words, keep only rows that hold them whole and re-snip."""
    out = []
    for r in rows:
        full = "\n".join(str(r.get(k) or "") for k in text_keys)
        if words:
            if not exact_match(words, full):
                continue
            r["snip"] = exact_snippet(words, str(r.get(snip_key) or "")) or exact_snippet(words, full)
        for k in text_keys:
            r.pop(k, None)
        out.append(r)
        if len(out) >= limit:
            break
    return out
