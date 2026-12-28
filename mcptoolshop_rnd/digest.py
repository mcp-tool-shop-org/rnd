"""Read-only `rnd digest --since <git ref or YYYY-MM-DD>`: summarize claim and question changes."""

from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
from collections import deque
from pathlib import Path, PurePosixPath

from . import model, questions

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
GIT_TIMEOUT_SECONDS = 60
_PARSE_ERR_PREFIXES = ("unreadable:", "missing frontmatter", "duplicate id")


class DigestError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 2):
        super().__init__(message)
        self.code, self.hint, self.exit_code = code, hint, exit_code


def _run_git(
    root: Path,
    *args: str,
    input_bytes: bytes | None = None,
    timeout: int | float = GIT_TIMEOUT_SECONDS,
) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}
    try:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            input=input_bytes,
            capture_output=True,
            env=env,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise DigestError(
            "GIT_FAILED",
            f"git {' '.join(args[:2])} timed out after {timeout}s",
            "check git locks, filters, or stalled remote operations",
            exit_code=3,
        ) from exc
    except OSError as exc:
        raise DigestError("GIT_FAILED", f"git could not run: {exc}", "install git and ensure it is on PATH", exit_code=3) from exc


def _ensure_git_worktree(root: Path) -> None:
    inside = _run_git(root, "rev-parse", "--is-inside-work-tree")
    if inside.returncode != 0 or inside.stdout.decode("utf-8", "replace").strip() != "true":
        raise DigestError(
            "GIT_FAILED",
            "library directory is not a git repository",
            "run `rnd digest` inside a git clone of the library",
            exit_code=3,
        )


def _clone_history_hint(root: Path, *, check_tags: bool = False) -> str:
    sh = _run_git(root, "rev-parse", "--is-shallow-repository")
    if sh.returncode == 0 and sh.stdout.decode("utf-8", "replace").strip() == "true":
        return "; this clone is shallow — run `git fetch --tags --unshallow`"
    if check_tags:
        tg = _run_git(root, "tag", "-l")
        if tg.returncode == 0 and not tg.stdout.strip():
            return "; this clone has no git tags — run `git fetch --tags`"
    return ""


def resolve_since(root: Path, spec: str) -> tuple[str, str]:
    """Resolve a git ref or YYYY-MM-DD date (first-parent commit on HEAD at or before that day) to (sha, date)."""
    spec = (spec or "").strip()
    if not spec or spec.startswith("-"):
        raise DigestError("UNKNOWN_REF", f"unknown git ref {spec!r}", "pass a git tag, commit SHA, branch, or YYYY-MM-DD", exit_code=2)

    if DATE_RE.match(spec):
        try:
            dt.date.fromisoformat(spec)
        except ValueError:
            raise DigestError("BAD_SINCE", f"invalid calendar date {spec!r}", "pass a valid YYYY-MM-DD date or a git ref", exit_code=2) from None
        _ensure_git_worktree(root)
        proc = _run_git(root, "log", "--first-parent", "--date-order", "--format=%H%x09%ct%x09%cs", "HEAD")
        if proc.returncode != 0:
            detail = proc.stderr.decode("utf-8", "replace").strip()
            raise DigestError("GIT_FAILED", detail or "git log failed", "run inside a git checkout of the library", exit_code=3)
        rows = []
        for line in proc.stdout.decode("utf-8", "replace").splitlines():
            parts = line.split("\t")
            if len(parts) == 3:
                rows.append((parts[0], int(parts[1]), parts[2]))
        eligible = [(sha, ct, cs, idx) for idx, (sha, ct, cs) in enumerate(rows) if cs <= spec]
        if not eligible:
            if rows:
                first_sha, _, first_cs = rows[-1]
                raise DigestError(
                    "BAD_SINCE",
                    f"no first-parent commit on HEAD at or before {spec}",
                    f"earliest first-parent commit on HEAD is {first_sha[:8]} ({first_cs}); "
                    f"pass a date on or after {first_cs} or a git ref" + _clone_history_hint(root),
                    exit_code=2,
                )
            raise DigestError("BAD_SINCE", "HEAD has no commits", "commit the library before running digest", exit_code=2)
        best = max(eligible, key=lambda r: (r[1], -r[3]))
        return best[0], best[2]

    _ensure_git_worktree(root)
    proc = _run_git(root, "rev-parse", "--verify", "--quiet", f"{spec}^{{commit}}")
    if proc.returncode != 0:
        raise DigestError(
            "UNKNOWN_REF",
            f"unknown git ref {spec!r}",
            "pass an existing git tag, branch, commit SHA, or a YYYY-MM-DD date" + _clone_history_hint(root, check_tags=True),
            exit_code=2,
        )
    sha = proc.stdout.decode("utf-8", "replace").strip()
    date_proc = _run_git(root, "show", "-s", "--format=%cs", sha)
    commit_date = date_proc.stdout.decode("utf-8", "replace").strip() if date_proc.returncode == 0 else ""
    return sha, commit_date


def _load_snapshot_at_commit(
    root: Path,
    sha: str,
    skipped: list[dict] | None = None,
    side: str = "since",
    warnings: list[str] | None = None,
) -> tuple[list[model.Entry], list[questions.Question]]:
    """Load entries and questions from `sha` in memory from git objects without writing to disk."""
    tree_proc = _run_git(root, "ls-tree", "-r", "-z", sha, "--", "entries", "instruments", "questions")
    if tree_proc.returncode != 0:
        detail = tree_proc.stderr.decode("utf-8", "replace").strip()
        raise DigestError("GIT_FAILED", detail or f"git ls-tree failed for {sha[:8]}", exit_code=3)

    blobs: list[tuple[str, str]] = []
    for rec in tree_proc.stdout.split(b"\x00"):
        if not rec:
            continue
        meta_raw, path_raw = rec.split(b"\t", 1)
        meta_parts = meta_raw.decode("ascii").split()
        obj_type, obj_sha = meta_parts[1], meta_parts[2]
        rel_path = path_raw.decode("utf-8", "surrogateescape")
        if obj_type == "blob" and rel_path.endswith(".md") and not Path(rel_path).name.startswith("_"):
            blobs.append((obj_sha, rel_path))

    raw_blobs: dict[str, bytes] = {}
    if blobs:
        batch_in = "".join(f"{b_sha}\n" for b_sha, _ in blobs).encode("ascii")
        cat_proc = _run_git(root, "cat-file", "--batch", input_bytes=batch_in)
        if cat_proc.returncode != 0:
            detail = cat_proc.stderr.decode("utf-8", "replace").strip()
            raise DigestError("GIT_FAILED", detail or f"git cat-file failed for {sha[:8]}", exit_code=3)
        out = cat_proc.stdout
        pos = 0
        for b_sha, rel_path in blobs:
            try:
                nl = out.index(b"\n", pos)
            except ValueError as exc:
                raise DigestError("GIT_FAILED", f"unexpected git cat-file output for {sha[:8]}", exit_code=3) from exc
            header = out[pos:nl].decode("ascii", errors="replace").split()
            if len(header) != 3 or header[1] == "missing":
                raise DigestError(
                    "GIT_FAILED",
                    f"missing or corrupt git object {b_sha[:12]} for {rel_path} at {sha[:8]}",
                    "re-fetch full git history (`git fetch --unshallow` or re-clone)",
                    exit_code=3,
                )
            try:
                size = int(header[2])
            except ValueError as exc:
                raise DigestError(
                    "GIT_FAILED",
                    f"unexpected git cat-file header for {rel_path}: {header!r}",
                    exit_code=3,
                ) from exc
            pos = nl + 1
            if pos + size > len(out):
                raise DigestError("GIT_FAILED", f"truncated git cat-file blob for {rel_path} at {sha[:8]}", exit_code=3)
            raw_blobs[rel_path] = out[pos:pos + size]
            pos += size + 1

    def _parse_group(prefixes: tuple[str, ...], loader):
        items, seen = [], set()
        for prefix in prefixes:
            paths = sorted((p for p in raw_blobs if p.startswith(prefix)), key=lambda p: PurePosixPath(p).parts)
            for rel_path in paths:
                try:
                    item, probs = loader(raw_blobs[rel_path].decode("utf-8"), rel_path)
                except UnicodeDecodeError as exc:
                    if skipped is not None:
                        skipped.append({"side": side, "path": rel_path, "reason": f"unreadable: {exc}"})
                    continue
                if item is None:
                    if skipped is not None:
                        reason = "; ".join(p.message for p in probs if p.level == "error") or "failed to parse"
                        skipped.append({"side": side, "path": rel_path, "reason": reason})
                    continue
                if item.id in seen:
                    if skipped is not None:
                        skipped.append({"side": side, "path": rel_path, "reason": f"duplicate id {item.id!r}"})
                    continue
                seen.add(item.id)
                if warnings is not None:
                    for prob in probs:
                        if prob.level == "error" and prob.message.startswith("unclosed code fence"):
                            warnings.append(f"{side} {rel_path}: {prob.message}")
                items.append(item)
        return items

    return (
        _parse_group(("entries/", "instruments/"), model.load_text),
        _parse_group(("questions/",), questions.load_text),
    )


def _rel_targets(rels: dict, rel_key: str, owner_map: dict[str, str]) -> list[dict]:
    return [{"id": tid, "entry_id": owner_map.get(tid, "")} for tid in rels.get(rel_key, [])]


def _normalize_filter_set(values) -> set[str] | None:
    if not values:
        return None
    if isinstance(values, str):
        cleaned = values.strip()
        return {cleaned} if cleaned else None
    cleaned_set = {str(v).strip() for v in values if str(v).strip()}
    return cleaned_set or None


def compute_digest(
    root,
    since_spec: str,
    until_spec: str | None = None,
    fields=None,
    kinds=None,
) -> dict:
    """Compare the library at `since_spec` (in git) against `until_spec` or the current tree without writing anything."""
    field_set = _normalize_filter_set(fields)
    kind_set = _normalize_filter_set(kinds)
    root_path = Path(root)
    sha, since_date = resolve_since(root_path, since_spec)
    skipped: list[dict] = []
    extra_warnings: list[str] = []
    old_all_entries, old_qs = _load_snapshot_at_commit(
        root_path, sha, skipped=skipped, side="since", warnings=extra_warnings
    )
    if until_spec is not None:
        until_sha, until_date = resolve_since(root_path, until_spec)
        new_all_entries, new_qs = _load_snapshot_at_commit(
            root_path, until_sha, skipped=skipped, side="until", warnings=extra_warnings
        )
    else:
        until_sha, until_date = None, None
        new_all_entries, entry_probs = model.load_all(root_path)
        known_new_ids = {c["id"] for e in new_all_entries for c in e.claims if c["id"]}
        new_qs, q_probs = questions.load_all(root_path, known_claim_ids=known_new_ids)
        for prob in (*entry_probs, *q_probs):
            if prob.level == "error" and prob.message.startswith(_PARSE_ERR_PREFIXES):
                skipped.append({"side": "worktree", "path": prob.path, "reason": prob.message})
            elif prob.level == "error" and prob.message.startswith("unclosed code fence"):
                extra_warnings.append(f"worktree {prob.path}: {prob.message}")
    warnings = [f"{s['side']} {s['path']}: {s['reason']}" for s in skipped] + extra_warnings

    def _keep_entry(e: model.Entry) -> bool:
        if e.path.startswith("instruments/"):
            return False
        if field_set is not None and not (field_set & set(e.fields)):
            return False
        if kind_set is not None and e.kind not in kind_set:
            return False
        return True

    def _keep_question(q: questions.Question) -> bool:
        if kind_set is not None and "question" not in kind_set:
            return False
        if field_set is not None and not (field_set & set(q.fields)):
            return False
        return True

    old_entries = [e for e in old_all_entries if _keep_entry(e)]
    new_entries = [e for e in new_all_entries if _keep_entry(e)]
    old_qs = [q for q in old_qs if _keep_question(q)]
    new_qs = [q for q in new_qs if _keep_question(q)]
    old_entry_ids = {e.id for e in old_entries}

    entries_added = [
        {"id": e.id, "title": e.title, "date": e.date, "kind": e.kind, "path": e.path}
        for e in sorted(new_entries, key=lambda x: (x.date, x.id))
        if e.id not in old_entry_ids
    ]

    old_claims = [(e.id, ord_idx, c) for e in old_entries for ord_idx, c in enumerate(e.claims)]
    new_claims = [(e.id, ord_idx, c) for e in new_entries for ord_idx, c in enumerate(e.claims)]
    new_owner = {
        c["id"]: e.id
        for e in new_all_entries
        if not e.path.startswith("instruments/")
        for c in e.claims
        if c["id"]
    }

    old_by_id: dict[str, deque[int]] = {}
    for idx, (_, _, c) in enumerate(old_claims):
        if c["id"]:
            old_by_id.setdefault(c["id"], deque()).append(idx)

    matched_old: set[int] = set()
    matched_new: set[int] = set()
    matched_pairs: list[tuple[int, int]] = []

    # Pass 1: match claims by id when both sides carry an id.
    for n_idx, (_, _, nc) in enumerate(new_claims):
        cid = nc["id"]
        if not cid:
            continue
        bucket = old_by_id.get(cid)
        if bucket:
            o_idx = bucket.popleft()
            matched_old.add(o_idx)
            matched_new.add(n_idx)
            matched_pairs.append((o_idx, n_idx))

    # Pass 2: match remaining claims lacking ids on at least one side by (entry_id, exact text).
    old_by_key: dict[tuple[str, str], deque[int]] = {}
    for o_idx, (eid, _, oc) in enumerate(old_claims):
        if o_idx in matched_old:
            continue
        old_by_key.setdefault((eid, oc["text"]), deque()).append(o_idx)

    for n_idx, (eid, _, nc) in enumerate(new_claims):
        if n_idx in matched_new:
            continue
        bucket = old_by_key.get((eid, nc["text"]))
        if not bucket:
            continue
        match_pos = None
        for pos, o_idx in enumerate(bucket):
            if nc["id"] and old_claims[o_idx][2]["id"]:
                continue
            match_pos = pos
            break
        if match_pos is not None:
            o_idx = bucket[match_pos]
            del bucket[match_pos]
            matched_old.add(o_idx)
            matched_new.add(n_idx)
            matched_pairs.append((o_idx, n_idx))

    claims_added = [
        {
            "entry_id": eid,
            "ord": ord_idx,
            "id": nc["id"] or None,
            "state": nc["state"],
            "text": nc["text"],
        }
        for n_idx, (eid, ord_idx, nc) in enumerate(new_claims)
        if n_idx not in matched_new
    ]

    claims_removed = [
        {
            "entry_id": eid,
            "ord": ord_idx,
            "id": oc["id"] or None,
            "state": oc["state"],
            "text": oc["text"],
        }
        for o_idx, (eid, ord_idx, oc) in enumerate(old_claims)
        if o_idx not in matched_old
    ]

    claims_state_changed = []
    for o_idx, n_idx in matched_pairs:
        _, _, oc = old_claims[o_idx]
        eid, ord_idx, nc = new_claims[n_idx]
        if oc["state"] == nc["state"]:
            continue
        claims_state_changed.append({
            "entry_id": eid,
            "ord": ord_idx,
            "id": nc["id"] or oc["id"] or None,
            "old_state": oc["state"],
            "new_state": nc["state"],
            "text": nc["text"],
            "replaced_by": _rel_targets(nc["relations"], "superseded-by", new_owner),
            "contradicted_by": _rel_targets(nc["relations"], "contradicted-by", new_owner),
        })

    old_qs_by_id = {q.id: q for q in old_qs}
    questions_opened = []
    questions_answered = []
    questions_parked = []
    for q in sorted(new_qs, key=lambda x: (x.date, x.id)):
        oq = old_qs_by_id.get(q.id)
        old_status = oq.status if oq is not None else None
        if q.status in ("open", "investigating") and old_status not in ("open", "investigating"):
            questions_opened.append({
                "id": q.id,
                "title": q.title,
                "date": q.date,
                "status": q.status,
                "previous_status": old_status,
            })
        elif q.status == "answered" and old_status != "answered":
            questions_answered.append({
                "id": q.id,
                "title": q.title,
                "date": q.date,
                "previous_status": old_status,
                "answered_by": list(q.answered_by),
            })
        elif q.status == "parked" and old_status != "parked":
            questions_parked.append({
                "id": q.id,
                "title": q.title,
                "date": q.date,
                "previous_status": old_status,
            })

    rep = {
        "since": since_spec,
        "since_commit": sha,
        "since_date": since_date,
    }
    if until_spec is not None:
        rep["until"] = until_spec
        rep["until_commit"] = until_sha
        rep["until_date"] = until_date
    rep.update({
        "counts": {
            "entries_added": len(entries_added),
            "claims_added": len(claims_added),
            "claims_removed": len(claims_removed),
            "claims_state_changed": len(claims_state_changed),
            "questions_opened": len(questions_opened),
            "questions_answered": len(questions_answered),
            "questions_parked": len(questions_parked),
        },
        "entries_added": entries_added,
        "claims_added": claims_added,
        "claims_removed": claims_removed,
        "claims_state_changed": claims_state_changed,
        "questions_opened": questions_opened,
        "questions_answered": questions_answered,
        "questions_parked": questions_parked,
        "skipped": skipped,
        "warnings": warnings,
    })
    return rep


def render_digest(rep: dict) -> str:
    """Format `compute_digest` output for humans."""
    c = rep["counts"]
    if rep.get("until") is not None:
        header = (
            f"Digest: {rep['since']} ({rep['since_commit'][:12]}, {rep['since_date']}) "
            f"-> {rep['until']} ({rep['until_commit'][:12]}, {rep['until_date']})"
        )
    else:
        header = f"Digest since {rep['since']} ({rep['since_commit'][:12]}, {rep['since_date']})"
    lines = [
        header,
        (
            f"Summary: {c['entries_added']} entries added, {c['claims_added']} claims added, "
            f"{c['claims_removed']} claims removed, {c['claims_state_changed']} claim state change(s), "
            f"{c['questions_opened']} question(s) opened, {c['questions_answered']} answered, {c['questions_parked']} parked"
        ),
        "",
        f"Entries added ({c['entries_added']})",
    ]
    for e in rep["entries_added"]:
        lines.append(f"  {e['date']}  {e['id']}  [{e['kind']}] {e['title']}")

    lines.extend(["", f"Claims added ({c['claims_added']})"])
    for cl in rep["claims_added"]:
        cid = cl["id"] or f"{cl['entry_id']}#{cl['ord']}"
        lines.append(f"  [{cl['state']}] {cid} ({cl['entry_id']}): {model.strip_binding_comments(cl['text'])}")

    lines.extend(["", f"Claims removed ({c['claims_removed']})"])
    for cl in rep["claims_removed"]:
        cid = cl["id"] or f"{cl['entry_id']}#{cl['ord']}"
        lines.append(f"  [{cl['state']}] {cid} ({cl['entry_id']}): {model.strip_binding_comments(cl['text'])}")

    lines.extend(["", f"Claim state changes ({c['claims_state_changed']})"])
    for ch in rep["claims_state_changed"]:
        cid = ch["id"] or f"{ch['entry_id']}#{ch['ord']}"
        detail = ""
        if ch["replaced_by"]:
            by_txt = ", ".join(f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"] for b in ch["replaced_by"])
            detail += f" — replaced by {by_txt}"
        if ch["contradicted_by"]:
            by_txt = ", ".join(f"{b['id']} ({b['entry_id']})" if b.get("entry_id") else b["id"] for b in ch["contradicted_by"])
            detail += f" — contradicted by {by_txt}"
        lines.append(f"  {ch['old_state']} -> {ch['new_state']}  {cid} ({ch['entry_id']}): {model.strip_binding_comments(ch['text'])}{detail}")

    lines.extend(["", f"Questions opened ({c['questions_opened']})"])
    for q in rep["questions_opened"]:
        lines.append(f"  {q['date']}  {q['id']} [{q['status']}] {q['title']}")

    lines.extend(["", f"Questions answered ({c['questions_answered']})"])
    for q in rep["questions_answered"]:
        lines.append(f"  {q['date']}  {q['id']} -> {', '.join(q['answered_by'])}: {q['title']}")

    lines.extend(["", f"Questions parked ({c['questions_parked']})"])
    for q in rep["questions_parked"]:
        lines.append(f"  {q['date']}  {q['id']}: {q['title']}")

    if rep.get("warnings"):
        lines.extend(["", f"Warnings ({len(rep['warnings'])})"])
        for w in rep["warnings"]:
            lines.append(f"  {w}")

    return "\n".join(lines)
