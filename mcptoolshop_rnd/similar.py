"""Read-only FTS5 similar-claims lookup (`rnd similar <entry>`)."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from . import model, store

STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "been", "being", "but", "by",
    "can", "could", "did", "do", "does", "done", "for", "from", "had", "has",
    "have", "having", "he", "her", "here", "him", "his", "how", "if", "in",
    "into", "is", "it", "its", "just", "may", "might", "more", "most", "must",
    "no", "nor", "not", "now", "of", "on", "one", "only", "or", "other", "our",
    "out", "over", "own", "same", "she", "should", "so", "some", "such", "than",
    "that", "the", "their", "them", "then", "there", "these", "they", "this",
    "those", "through", "to", "too", "under", "up", "use", "used", "uses",
    "using", "very", "was", "we", "were", "what", "when", "where", "which",
    "while", "who", "whom", "why", "will", "with", "within", "without", "would",
})


class SimilarError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 2):
        super().__init__(message)
        self.code, self.hint, self.exit_code = code, hint, exit_code


def claim_fts_query(text: str) -> str:
    """Build a safe FTS5 OR query from Unicode word tokens matching `porter unicode61`."""
    cleaned = re.sub(r"<!--[\s\S]*?-->", " ", text or "")
    cleaned = re.sub(r"https?://\S+", " ", cleaned)
    raw_tokens = re.findall(r"[^\W_]+", cleaned)
    terms: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        low = tok.lower()
        if (len(low) < 2 and low.isascii()) or low in STOPWORDS:
            continue
        if low not in seen:
            seen.add(low)
            terms.append('"' + low + '"')
    if not terms:
        for tok in raw_tokens:
            low = tok.lower()
            if low not in seen:
                seen.add(low)
                terms.append('"' + low + '"')
    return " OR ".join(terms)


def _resolve_readable_entry(root: Path, target: str, con: sqlite3.Connection | None = None) -> model.Entry:
    root_res = Path(root).resolve()
    target_path = Path(target)
    if not target_path.is_absolute():
        candidate = (Path.cwd() / target_path).resolve()
        if not candidate.is_file():
            candidate = (root_res / target_path).resolve()
    else:
        candidate = target_path.resolve()

    target_posix = Path(target).as_posix()
    looks_like_path = (
        target_path.is_absolute()
        or "/" in target
        or "\\" in target
        or candidate.suffix.lower() == ".md"
    )
    if candidate.is_file() and looks_like_path:
        load_root = root_res if candidate.is_relative_to(root_res) else candidate.parent
        entry, probs = model.load(candidate, load_root)
        if entry is None:
            rel = candidate.relative_to(root_res).as_posix() if candidate.is_relative_to(root_res) else candidate.name
            msg = probs[0].message if probs else f"{rel}: unreadable entry"
            raise SimilarError("UNREADABLE", msg, "fix the entry's encoding or frontmatter", exit_code=1)
        return entry

    checked: set[Path] = set()
    if con is not None:
        try:
            row = con.execute(
                "SELECT path FROM entries WHERE id = ? OR path = ?",
                (target, target_posix),
            ).fetchone()
        except sqlite3.DatabaseError:
            row = None
        if row is not None and row["path"]:
            db_path = (root_res / row["path"]).resolve()
            if db_path.is_file():
                checked.add(db_path)
                entry, probs = model.load(db_path, root_res)
                if entry is None:
                    msg = probs[0].message if probs else f"{row['path']}: unreadable entry"
                    raise SimilarError("UNREADABLE", msg, "fix the entry's encoding or frontmatter", exit_code=1)
                if entry.id == target or row["path"] == target_posix or db_path == candidate:
                    return entry

    all_paths = [p.resolve() for p in model.entry_paths(root_res)]
    unreadable_by_stem = None
    for res in all_paths:
        if res in checked:
            continue
        rel = res.relative_to(root_res).as_posix()
        if res == candidate or rel == target_posix or res.stem == target:
            checked.add(res)
            entry, probs = model.load(res, root_res)
            if res == candidate or rel == target_posix or (entry is not None and entry.id == target):
                if entry is None:
                    msg = probs[0].message if probs else f"{rel}: unreadable entry"
                    raise SimilarError("UNREADABLE", msg, "fix the entry's encoding or frontmatter", exit_code=1)
                return entry
            if entry is None and res.stem == target and unreadable_by_stem is None:
                unreadable_by_stem = (rel, probs)

    for res in all_paths:
        if res in checked:
            continue
        rel = res.relative_to(root_res).as_posix()
        entry, probs = model.load(res, root_res)
        if entry is not None and entry.id == target:
            return entry

    if unreadable_by_stem is not None:
        rel, probs = unreadable_by_stem
        msg = probs[0].message if probs else f"{rel}: unreadable entry"
        raise SimilarError("UNREADABLE", msg, "fix the entry's encoding or frontmatter", exit_code=1)

    if candidate.is_file():
        load_root = root_res if candidate.is_relative_to(root_res) else candidate.parent
        entry, probs = model.load(candidate, load_root)
        if entry is None:
            msg = probs[0].message if probs else f"{candidate.name}: unreadable entry"
            raise SimilarError("UNREADABLE", msg, "fix the entry's encoding or file frontmatter", exit_code=1)
        return entry

    raise SimilarError("NOT_FOUND", f"no entry {target!r}", "pass an entry id or path to a Markdown file", exit_code=2)


def _compute_provisional_ids(entries: list[model.Entry]) -> dict[tuple[str, int], str]:
    taken = {c["id"] for e in entries for c in e.claims if c["id"]}
    provisional: dict[tuple[str, int], str] = {}
    for e in entries:
        if e.path.startswith("instruments/"):
            continue
        for ord_idx, c in enumerate(e.claims):
            if not c["id"]:
                pid = model.make_claim_id(e.id, c["text"], taken)
                taken.add(pid)
                provisional[(e.id, ord_idx)] = pid
    return provisional


def _compute_provisional_ids_from_db(con: sqlite3.Connection) -> dict[tuple[str, int], str]:
    rows = con.execute(
        "SELECT e.id AS entry_id, e.path AS path, c.ord AS ord, c.id AS cid, c.text AS text "
        "FROM claims c JOIN entries e ON e.id = c.entry_id "
        "ORDER BY e.path, c.ord"
    ).fetchall()
    taken = {r["cid"] for r in rows if r["cid"]}
    provisional: dict[tuple[str, int], str] = {}
    for r in rows:
        if (r["path"] or "").startswith("instruments/"):
            continue
        if not r["cid"]:
            pid = model.make_claim_id(r["entry_id"], r["text"], taken)
            taken.add(pid)
            provisional[(r["entry_id"], r["ord"])] = pid
    return provisional


def _try_open_warm_db(root: Path, db_path=None) -> sqlite3.Connection | None:
    """Open rnd.db read-only if intact and matching the current library fingerprint, else None."""
    cand_db = Path(db_path or store.default_db(root))
    if not cand_db.is_file():
        return None
    con = None
    try:
        con = sqlite3.connect(f"{cand_db.resolve().as_uri()}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        qc = con.execute("PRAGMA quick_check(1)").fetchone()
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        has_tables = {"entries", "entry_fields", "claims", "claims_fts", "meta"} <= tables
        if qc and qc[0] == "ok" and has_tables:
            for tbl in ("claims_fts", "claims", "entries", "entry_fields"):
                con.execute(f"SELECT 1 FROM {tbl} LIMIT 1").fetchone()
            fp = con.execute("SELECT value FROM meta WHERE key='fingerprint'").fetchone()
            if fp and fp[0] == store.fingerprint(root):
                ret = con
                con = None
                return ret
    except sqlite3.DatabaseError:
        pass
    finally:
        if con is not None:
            con.close()
    return None


def _load_entries(root: Path) -> list[model.Entry]:
    entries: list[model.Entry] = []
    seen_ids: set[str] = set()
    for path in model.entry_paths(root):
        entry, _ = model.load(path, root)
        if entry is None or entry.id in seen_ids:
            continue
        seen_ids.add(entry.id)
        entries.append(entry)
    return entries


def _open_memory_claims_fts(entries: list[model.Entry]) -> sqlite3.Connection:
    con = sqlite3.connect(":memory:")
    try:
        con.row_factory = sqlite3.Row
        con.executescript(
            """
            CREATE TABLE entries (id TEXT PRIMARY KEY, date TEXT, kind TEXT);
            CREATE TABLE entry_fields (entry_id TEXT, field TEXT);
            CREATE TABLE claims (entry_id TEXT, ord INTEGER, id TEXT, state TEXT, text TEXT, relations TEXT);
            CREATE VIRTUAL TABLE claims_fts USING fts5(entry_id UNINDEXED, ord UNINDEXED, text, tokenize='porter unicode61');
            """
        )
        for e in entries:
            con.execute("INSERT INTO entries VALUES (?,?,?)", (e.id, e.date, e.kind))
            if e.fields:
                con.executemany(
                    "INSERT INTO entry_fields VALUES (?,?)",
                    [(e.id, f) for f in e.fields],
                )
            if e.claims:
                con.executemany(
                    "INSERT INTO claims VALUES (?,?,?,?,?,?)",
                    [(e.id, n, c["id"] or None, c["state"], c["text"], json.dumps(c["relations"], sort_keys=True))
                     for n, c in enumerate(e.claims)],
                )
                con.executemany(
                    "INSERT INTO claims_fts VALUES (?,?,?)",
                    [(e.id, n, model.strip_binding_comments(c["text"])) for n, c in enumerate(e.claims)],
                )
        return con
    except BaseException:
        con.close()
        raise


def _open_claims_fts_with_entries(
    root: Path, db_path=None
) -> tuple[sqlite3.Connection, dict[tuple[str, int], str], list[model.Entry] | None, bool]:
    """Open claims_fts read-only from rnd.db when intact and fresh, else build an in-memory FTS5 index."""
    warm_con = _try_open_warm_db(root, db_path=db_path)
    if warm_con is not None:
        try:
            provisional = _compute_provisional_ids_from_db(warm_con)
            return warm_con, provisional, None, True
        except sqlite3.DatabaseError:
            warm_con.close()

    entries = _load_entries(root)
    provisional = _compute_provisional_ids(entries)
    return _open_memory_claims_fts(entries), provisional, entries, False


def _open_claims_fts_readonly(root: Path, db_path=None):
    """Open claims_fts read-only from rnd.db when fresh, or build an in-memory FTS5 index without writing."""
    con, provisional, _, _ = _open_claims_fts_with_entries(root, db_path=db_path)
    return con, provisional


def _normalize_list(values) -> list[str]:
    if not values:
        return []
    if isinstance(values, str):
        s = values.strip()
        return [s] if s else []
    seen: set[str] = set()
    out: list[str] = []
    for v in values:
        s = str(v).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def _select_entry_claims(
    entry: model.Entry, provisional: dict[tuple[str, int], str], claim_spec: str | None
) -> list[tuple[int, dict]]:
    if claim_spec is None:
        return list(enumerate(entry.claims))
    sel = str(claim_spec).strip()
    if not sel:
        raise SimilarError("USAGE", "--claim must not be empty", "pass a claim id (c-...) or 0-based ordinal", exit_code=2)
    for ord_idx, c in enumerate(entry.claims):
        if c["id"] and c["id"] == sel:
            return [(ord_idx, c)]
    for ord_idx, c in enumerate(entry.claims):
        if provisional.get((entry.id, ord_idx)) == sel:
            return [(ord_idx, c)]
    if sel.startswith(f"{entry.id}#"):
        raw_ord = sel[len(entry.id) + 1:]
    elif sel.startswith("#"):
        raw_ord = sel[1:]
    else:
        raw_ord = sel
    if raw_ord.isdigit():
        ord_idx = int(raw_ord)
        if 0 <= ord_idx < len(entry.claims):
            return [(ord_idx, entry.claims[ord_idx])]
    hint = (
        f"pass a claim id (c-...) or 0-based ordinal (0..{len(entry.claims) - 1}) in {entry.id}"
        if entry.claims
        else f"{entry.id} has no claims"
    )
    raise SimilarError("NOT_FOUND", f"no claim {claim_spec!r} in {entry.id}", hint, exit_code=2)


def _query_similar(
    con: sqlite3.Connection,
    entry: model.Entry | None,
    provisional: dict[tuple[str, int], str],
    limit: int,
    *,
    text: str | None = None,
    claim: str | None = None,
    states=None,
    fields=None,
) -> dict:
    owner_cache: dict[str, str] = {}

    def owner_of(cid: str) -> str:
        if cid not in owner_cache:
            row = con.execute("SELECT entry_id FROM claims WHERE id = ?", (cid,)).fetchone()
            owner_cache[cid] = row["entry_id"] if row else ""
        return owner_cache[cid]

    state_list = _normalize_list(states)
    field_list = _normalize_list(fields)
    if text is not None:
        query_claims = [(0, {"id": "", "state": "unverified", "text": text})]
        entry_id_filter = None
    else:
        assert entry is not None
        query_claims = _select_entry_claims(entry, provisional, claim)
        entry_id_filter = entry.id

    claim_results = []
    first_link_id = ""
    for ord_idx, c in query_claims:
        fts_q = claim_fts_query(c["text"])
        hits = []
        if fts_q:
            where = ["claims_fts MATCH ?", "e.kind != 'instrument'"]
            sql_params: list[object] = [fts_q]
            if entry_id_filter is not None:
                where.append("c.entry_id != ?")
                sql_params.append(entry_id_filter)
            if state_list:
                marks = ",".join("?" for _ in state_list)
                where.append(f"c.state IN ({marks})")
                sql_params.extend(state_list)
            if field_list:
                marks = ",".join("?" for _ in field_list)
                where.append(f"e.id IN (SELECT entry_id FROM entry_fields WHERE field IN ({marks}))")
                sql_params.extend(field_list)
            sql_params.append(limit)
            rows = con.execute(
                "SELECT c.entry_id, c.ord, c.id, c.state, e.date, c.text, c.relations, "
                "-bm25(claims_fts) AS raw_score "
                "FROM claims_fts "
                "JOIN claims c ON c.entry_id = claims_fts.entry_id AND c.ord = CAST(claims_fts.ord AS INTEGER) "
                "JOIN entries e ON e.id = c.entry_id "
                f"WHERE {' AND '.join(where)} "
                "ORDER BY bm25(claims_fts) ASC, e.date DESC, c.entry_id ASC, c.ord ASC "
                "LIMIT ?",
                sql_params,
            ).fetchall()
            for r in rows:
                rels = json.loads(r["relations"] or "{}")
                cid = r["id"]
                link_id = cid or provisional.get((r["entry_id"], r["ord"]), "")
                if not first_link_id and link_id:
                    first_link_id = link_id
                hit = {
                    "id": cid,
                    "entry_id": r["entry_id"],
                    "ord": r["ord"],
                    "display_ref": cid or f"{r['entry_id']}#{r['ord']}",
                    "link_id": link_id,
                    "state": r["state"],
                    "date": r["date"],
                    "score": round(float(r["raw_score"]), 2),
                    "text": r["text"],
                }
                if r["state"] == "superseded":
                    hit["replaced_by"] = [
                        {"id": tid, "entry_id": owner_of(tid)}
                        for tid in rels.get("superseded-by", [])
                    ]
                elif r["state"] == "disputed":
                    hit["contradicted_by"] = [
                        {"id": tid, "entry_id": owner_of(tid)}
                        for tid in rels.get("contradicted-by", [])
                    ]
                hits.append(hit)
        claim_results.append({
            "ord": ord_idx,
            "id": c["id"] or None,
            "state": c["state"],
            "text": c["text"],
            "query": fts_q,
            "hits": hits,
        })

    sample_id = first_link_id or "<id>"
    if text is not None:
        return {
            "entry": None,
            "path": None,
            "date": None,
            "text": text,
            "limit": limit,
            "claims": claim_results,
            "relation_clauses": {
                "supersedes": f"(supersedes: {sample_id})",
                "contradicts": f"(contradicts: {sample_id})",
                "supports": f"(supports: {sample_id})",
            },
            "reconcile_command": "rnd reconcile <entry>",
        }
    return {
        "entry": entry.id,
        "path": entry.path,
        "date": entry.date,
        "limit": limit,
        "claims": claim_results,
        "relation_clauses": {
            "supersedes": f"(supersedes: {sample_id})",
            "contradicts": f"(contradicts: {sample_id})",
            "supports": f"(supports: {sample_id})",
        },
        "reconcile_command": f"rnd reconcile {entry.id}",
    }


def find_similar(
    root,
    target: str | None = None,
    limit: int = 5,
    db_path=None,
    *,
    text: str | None = None,
    claim: str | None = None,
    states=None,
    fields=None,
) -> dict:
    """Return closest claims in other entries for `target` (or ad-hoc `text`). Never writes or blocks."""
    if limit < 1:
        raise SimilarError("USAGE", "--limit must be at least 1", "pass a positive integer, e.g. --limit 5", exit_code=2)
    if target is None and text is None:
        raise SimilarError(
            "USAGE",
            "pass an entry id/path or --text",
            'rnd similar <entry>  or  rnd similar --text "..."',
            exit_code=2,
        )
    if target is not None and text is not None:
        raise SimilarError(
            "USAGE",
            "cannot combine an entry with --text",
            "pass either an entry id/path or --text, not both",
            exit_code=2,
        )
    if text is not None and claim is not None:
        raise SimilarError(
            "USAGE",
            "--claim cannot be used with --text",
            "drop --claim when searching with --text",
            exit_code=2,
        )
    if text is not None and not str(text).strip():
        raise SimilarError(
            "USAGE",
            "--text must not be empty",
            "pass non-empty claim text to --text",
            exit_code=2,
        )
    if claim is not None and not str(claim).strip():
        raise SimilarError(
            "USAGE",
            "--claim must not be empty",
            "pass a claim id (c-...) or 0-based ordinal",
            exit_code=2,
        )
    state_list = _normalize_list(states)
    bad_states = [s for s in state_list if s not in model.CONFIDENCE]
    if bad_states:
        raise SimilarError(
            "USAGE",
            f"unknown claim state(s): {', '.join(bad_states)}",
            f"pass --state from: {', '.join(model.CONFIDENCE)}",
            exit_code=2,
        )
    field_list = _normalize_list(fields)

    root_path = Path(root)
    warm_con = _try_open_warm_db(root_path, db_path=db_path)
    try:
        entry = _resolve_readable_entry(root_path, target, con=warm_con) if target is not None else None
        if warm_con is not None:
            provisional = _compute_provisional_ids_from_db(warm_con)
            return _query_similar(
                warm_con,
                entry,
                provisional,
                limit,
                text=text,
                claim=claim,
                states=state_list,
                fields=field_list,
            )
    except sqlite3.DatabaseError:
        if warm_con is None:
            raise
    finally:
        if warm_con is not None:
            warm_con.close()

    entries = _load_entries(root_path)
    provisional = _compute_provisional_ids(entries)
    mem_con = _open_memory_claims_fts(entries)
    try:
        return _query_similar(
            mem_con,
            entry,
            provisional,
            limit,
            text=text,
            claim=claim,
            states=state_list,
            fields=field_list,
        )
    finally:
        mem_con.close()


def render_similar(rep: dict) -> str:
    """Format `find_similar` output for humans."""
    is_text = rep.get("entry") is None
    if is_text:
        lines = [f"Ad-hoc claim query — top {rep['limit']}"]
    else:
        lines = [f"{rep['entry']} ({rep['date']}) — {len(rep['claims'])} claim(s), top {rep['limit']} per claim"]
    if not rep["claims"]:
        lines.append("  no claims in this entry")
    for c in rep["claims"]:
        cid = c["id"] or f"#{c['ord']}"
        lines.append("")
        if is_text:
            lines.append(f"Query: {model.strip_binding_comments(c['text'])}")
        else:
            lines.append(f"Claim {cid} [{c['state']}]: {model.strip_binding_comments(c['text'])}")
        if not c["hits"]:
            lines.append("  no matching claims" if is_text else "  no similar claims in other entries")
            continue
        for h in c["hits"]:
            ref = h["id"] if h["id"] else f"{h['entry_id']}#{h['ord']} (id if linked: {h['link_id']})"
            lines.append(f"  {h['score']:>6.2f}  {ref} [{h['state']}] {h['entry_id']} ({h['date']})")
            lines.append(f"          {model.strip_binding_comments(h['text'])}")
            if h["state"] == "superseded":
                by_txt = ", ".join(
                    f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"]
                    for b in h.get("replaced_by", [])
                )
                lines.append(f"          ! replaced by {by_txt or 'unlinked'}")
            elif h["state"] == "disputed":
                by_txt = ", ".join(
                    f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"]
                    for b in h.get("contradicted_by", [])
                )
                lines.append(f"          ! contradicted by {by_txt or 'unlinked'}")

    clauses = rep["relation_clauses"]
    header = (
        "To link a claim above (for example, for the top hit above), add a clause to the new claim line and run reconcile:"
        if clauses["supersedes"] != "(supersedes: <id>)"
        else "To link a claim above, add a clause to the new claim line and run reconcile:"
    )
    lines.extend([
        "",
        header,
        f"  {clauses['supersedes']}",
        f"  {clauses['contradicts']}",
        f"  {clauses['supports']}",
        f"  {rep['reconcile_command']}",
    ])
    return "\n".join(lines)
