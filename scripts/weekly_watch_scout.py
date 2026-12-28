#!/usr/bin/env python3
"""Collect a weekly R&D Watch scout dossier from upstream watchlist sources and studio repos.

Pure standard-library script (zero external runtime dependencies) designed to run either:
- locally (`python scripts/weekly_watch_scout.py --days 7`), or
- on a recurring Monday schedule in `.github/workflows/weekly-watch-scout.yml`.

Outputs a structured JSON packet (`--json-out`) and a curious-peer Markdown dossier (`--md-out`
or stdout) plus a pre-filled `site/src/content/docs/watch/<YYYY-MM-DD>.md` skeleton so the
weekly editorial pass starts from verified upstream changes and shipped studio receipts.
"""
from __future__ import annotations

import argparse
import datetime as dt
import inspect
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mcptoolshop_rnd import watch as rnd_watch  # noqa: E402

DEFAULT_ORGS = ("mcp-tool-shop-org", "charter-worlds")
FRONTMATTER_RE = re.compile(r"^---\r?\n(.*?)\r?\n---", re.DOTALL)
ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_simple_frontmatter(text: str) -> dict[str, str]:
    """Extract top-level scalar string fields (title, date, description, kind, status) safely."""
    if text.startswith("\ufeff"):
        text = text[1:]
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}
    out: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if not line or line.startswith((" ", "\t", "-")):
            continue
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        cleaned = val.strip()
        if len(cleaned) >= 2 and cleaned[0] == cleaned[-1] and cleaned[0] in ('"', "'"):
            cleaned = cleaned[1:-1]
        out[key.strip()] = cleaned
    return out


def collect_local_rnd_changes(library_root: Path, since_date: str) -> dict[str, list[dict[str, str]]]:
    """Scan local `entries/` and `site/src/content/docs/briefs/` for items dated >= `since_date`."""
    entries: list[dict[str, str]] = []
    briefs: list[dict[str, str]] = []

    entries_dir = library_root / "entries"
    if entries_dir.exists():
        for path in sorted(entries_dir.rglob("*.md")):
            if path.name.startswith("_"):
                continue
            meta = _parse_simple_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
            date_str = meta.get("date", "")
            if ISO_DATE_RE.match(date_str) and date_str >= since_date:
                entries.append({
                    "id": meta.get("id") or path.stem,
                    "date": date_str,
                    "title": meta.get("title") or path.stem,
                    "kind": meta.get("kind") or "finding",
                    "path": path.relative_to(library_root).as_posix(),
                })

    briefs_dir = library_root / "site" / "src" / "content" / "docs" / "briefs"
    if briefs_dir.exists():
        for path in sorted(briefs_dir.glob("*.md")):
            if path.name == "index.md" or path.name.startswith("_"):
                continue
            meta = _parse_simple_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
            date_str = meta.get("date", "")
            if ISO_DATE_RE.match(date_str) and date_str >= since_date:
                briefs.append({
                    "slug": path.stem,
                    "date": date_str,
                    "title": meta.get("title") or path.stem,
                    "description": meta.get("description") or "",
                    "status": meta.get("status") or "",
                    "shelf": meta.get("shelf") or "",
                })

    entries.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    briefs.sort(key=lambda r: (r["date"], r["slug"]), reverse=True)
    return {"entries": entries, "briefs": briefs}


def _record_gh_error(
    errors: list[dict[str, str]] | None,
    args: list[str],
    detail: str,
) -> None:
    """Log a degraded-collection warning to stderr and append a structured entry when `errors` is provided."""
    cmd_label = " ".join(args)
    print(f"WARNING: gh {cmd_label}: {detail}", file=sys.stderr)
    if errors is not None:
        errors.append({"source": "gh", "args": cmd_label, "error": detail})


def _run_gh_json(
    args: list[str],
    timeout: int = 20,
    *,
    errors: list[dict[str, str]] | None = None,
) -> Any | None:
    try:
        proc = subprocess.run(
            ["gh", *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except OSError as exc:
        _record_gh_error(errors, args, f"gh executable unavailable ({exc})")
        return None
    except subprocess.TimeoutExpired:
        _record_gh_error(errors, args, f"timed out after {timeout}s")
        return None
    if proc.returncode != 0:
        err_tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        msg = err_tail[0][:240] if err_tail else f"exit code {proc.returncode}"
        _record_gh_error(errors, args, f"exit {proc.returncode}: {msg}")
        return None
    if not proc.stdout.strip():
        _record_gh_error(errors, args, "empty stdout from gh")
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        _record_gh_error(errors, args, f"invalid JSON ({exc})")
        return None


def collect_studio_releases(
    orgs: tuple[str, ...],
    since_iso: str,
    *,
    errors: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Collect published non-draft GitHub releases across studio orgs since `since_iso`."""
    releases: list[dict[str, str]] = []
    for org in orgs:
        repo_args = [
            "api",
            f"orgs/{org}/repos?type=public&sort=pushed&per_page=30",
        ]
        repos = _run_gh_json(repo_args, errors=errors)
        if not isinstance(repos, list):
            if repos is not None:
                _record_gh_error(errors, repo_args, f"expected JSON list, got {type(repos).__name__}")
            continue
        for repo in repos:
            if not isinstance(repo, dict):
                continue
            pushed_at = repo.get("pushed_at") or ""
            full_name = repo.get("full_name") or ""
            if not full_name or (pushed_at and pushed_at < since_iso):
                continue
            rel_args = ["api", f"repos/{full_name}/releases?per_page=5"]
            rel_rows = _run_gh_json(rel_args, errors=errors)
            if not isinstance(rel_rows, list):
                if rel_rows is not None:
                    _record_gh_error(errors, rel_args, f"expected JSON list, got {type(rel_rows).__name__}")
                continue
            for rel in rel_rows:
                if not isinstance(rel, dict) or rel.get("draft"):
                    continue
                pub = rel.get("published_at") or ""
                if pub >= since_iso:
                    releases.append({
                        "repo": full_name,
                        "tag": str(rel.get("tag_name") or ""),
                        "name": str(rel.get("name") or rel.get("tag_name") or ""),
                        "published_at": pub,
                        "url": str(rel.get("html_url") or ""),
                    })
    releases.sort(key=lambda r: (r["published_at"], r["repo"]), reverse=True)
    return releases


def collect_rnd_data_commits(
    since_iso: str,
    *,
    errors: list[dict[str, str]] | None = None,
) -> list[dict[str, str]]:
    """Collect recent commits touching `runs/` in `mcp-tool-shop-org/rnd-data`."""
    commit_args = [
        "api",
        f"repos/mcp-tool-shop-org/rnd-data/commits?path=runs&since={since_iso}&per_page=15",
    ]
    rows = _run_gh_json(commit_args, errors=errors)
    if not isinstance(rows, list):
        if rows is not None:
            _record_gh_error(errors, commit_args, f"expected JSON list, got {type(rows).__name__}")
        return []
    out: list[dict[str, str]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        sha = str(item.get("sha") or "")[:7]
        commit = item.get("commit") if isinstance(item.get("commit"), dict) else {}
        msg = str(commit.get("message") or "").splitlines()[0] if commit.get("message") else ""
        date = ""
        committer = commit.get("committer")
        if isinstance(committer, dict):
            date = str(committer.get("date") or "")
        out.append({
            "sha": sha,
            "date": date,
            "message": msg,
            "url": str(item.get("html_url") or ""),
        })
    return out


def collect_upstream_watchlist(
    library_root: Path,
    *,
    offline: bool = False,
    state_path: Path | None = None,
    save_state: bool = False,
    since_iso: str | None = None,
    github_fn=None,
    fetch_fn=None,
) -> dict[str, Any]:
    """Run `mcptoolshop_rnd.watch.check` against `docs/watchlist.json`."""
    watchlist_path = library_root / "docs" / "watchlist.json"
    sources = rnd_watch.load_watchlist(watchlist_path)
    if offline:
        return {
            "checked": dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat(),
            "offline": True,
            "source_count": len(sources),
            "new_total": 0,
            "unknown": [],
            "sources": [
                {"id": s["id"], "kind": s["kind"], "url": s["url"], "why": s.get("why", ""), "new": [], "latest": None}
                for s in sources
            ],
        }
    prior = rnd_watch.load_state(state_path) if state_path else {}
    check_kwargs: dict[str, Any] = {"github": github_fn, "fetch": fetch_fn}
    if since_iso is not None:
        try:
            if "since" in inspect.signature(rnd_watch.check).parameters:
                check_kwargs["since"] = since_iso
        except (ValueError, TypeError):
            pass
    report, new_state = rnd_watch.check(sources, prior, **check_kwargs)
    if save_state and state_path is not None:
        rnd_watch.save_state(state_path, new_state)
    report["offline"] = False
    report["source_count"] = len(sources)
    return report


def _collapse_inline(value: Any) -> str:
    """Collapse CR/LF and repeated whitespace into a single inline string."""
    return " ".join(str(value or "").split())


def _escape_md_link_text(value: Any) -> str:
    """Normalize inline link text and escape brackets so Markdown links stay well-formed."""
    text = _collapse_inline(value)
    return text.replace("[", r"\[").replace("]", r"\]")


def _escape_md_link_url(value: Any) -> str:
    """Normalize inline link URL and percent-encode spaces/parentheses that break Markdown links."""
    url = _collapse_inline(value)
    return url.replace("(", "%28").replace(")", "%29").replace(" ", "%20")


def render_dossier_markdown(packet: dict[str, Any]) -> str:
    """Format a scout packet into a readable Markdown dossier + ready-to-edit watch skeleton."""
    today = packet["generated_date"]
    since = packet["since_date"]
    upstream = packet["upstream"]
    local = packet["local"]
    releases = packet["studio_releases"]
    rnd_data = packet["rnd_data_commits"]

    lines = [
        f"# Weekly Watch Scout Dossier — {today}",
        "",
        f"- **Window:** `{since}` → `{today}` (`{packet['days']}` days)",
        f"- **Watchlist sources tracked:** `{upstream.get('source_count', 0)}` "
        f"(new items: `{upstream.get('new_total', 0)}`, unreachable: `{len(upstream.get('unknown', []))}`)",
        f"- **New `rnd` entries / briefs:** `{len(local['entries'])}` entries · `{len(local['briefs'])}` briefs",
        f"- **Studio public releases:** `{len(releases)}` · **`rnd-data` run commits:** `{len(rnd_data)}`",
        "",
    ]

    warnings = packet.get("warnings") or []
    if warnings or packet.get("degraded"):
        lines.append("> **Degraded collection notice:** One or more upstream `gh` queries failed; studio release or `rnd-data` counts below may be incomplete.")
        for w in warnings:
            if isinstance(w, dict):
                lines.append(f"> - `{w.get('source', 'gh')} {w.get('args', '')}`: {w.get('error', 'unknown error')}")
            else:
                lines.append(f"> - {w}")
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 1. Upstream Watchlist Movement",
        "",
    ])

    moved = [s for s in upstream.get("sources", []) if s.get("new")]
    if moved:
        for src in moved:
            lines.append(f"### `{src['id']}` ({src['kind']})")
            if src.get("why"):
                lines.append(f"- *Why we watch it:* {_collapse_inline(src['why'])}")
            for item in src["new"][:5]:
                raw_title = item.get("title") or item.get("key") or "untitled"
                title = _escape_md_link_text(raw_title)
                raw_url = _collapse_inline(item.get("url") or src.get("url") or "")
                date = _collapse_inline(item.get("date") or "")
                date_suffix = f" `{date}`" if date else " `undated`"
                if raw_url:
                    url = _escape_md_link_url(raw_url)
                    lines.append(f"- [{title}]({url}){date_suffix}")
                else:
                    lines.append(f"- {title}{date_suffix}")
            lines.append("")
    else:
        lines.append("_No unseen upstream items detected (or baseline/offline run). Latest snapshots:_")
        lines.append("")
        for src in upstream.get("sources", []):
            latest = src.get("latest")
            if latest:
                key = _collapse_inline(latest.get("key") or "")
                title = _collapse_inline(latest.get("title") or "")
                date = _collapse_inline(latest.get("date") or "") or "undated"
                lines.append(f"- **`{src['id']}`**: `{key}` — {title} ({date})")
        lines.append("")

    if upstream.get("unknown"):
        lines.append("### Unreachable sources")
        for sid in upstream["unknown"]:
            match = next((s for s in upstream.get("sources", []) if s["id"] == sid), {})
            lines.append(f"- `{sid}`: {_collapse_inline(match.get('unknown') or 'error')}")
        lines.append("")

    lines.extend([
        "## 2. Shipped on Our Bench (Local `rnd` & Public Releases)",
        "",
    ])
    if not (local["briefs"] or local["entries"] or releases or rnd_data):
        lines.append("_No local `rnd` changes, public studio releases, or `rnd-data` commits in this window._")
        lines.append("")
    if local["briefs"]:
        lines.append("### New research briefs")
        for b in local["briefs"]:
            title = _escape_md_link_text(b.get("title") or b.get("slug") or "untitled")
            slug = _escape_md_link_url(b.get("slug") or "")
            date = _collapse_inline(b.get("date") or "")
            desc = _collapse_inline(b.get("description") or "")
            date_part = f" (`{date}`)" if date else ""
            desc_part = f" — {desc}" if desc else ""
            lines.append(f"- **[{title}](../../briefs/{slug}/)**{date_part}{desc_part}")
        lines.append("")
    if local["entries"]:
        lines.append("### New `rnd` library entries")
        for e in local["entries"]:
            date = _collapse_inline(e.get("date") or "")
            eid = _collapse_inline(e.get("id") or "")
            kind = _collapse_inline(e.get("kind") or "")
            title = _collapse_inline(e.get("title") or "")
            path = _collapse_inline(e.get("path") or "")
            prefix = f"`{date}` `{eid}`" if date else f"`{eid}`"
            kind_part = f" (`{kind}`)" if kind else ""
            path_part = f" (`{path}`)" if path else ""
            lines.append(f"- {prefix}{kind_part}: {title}{path_part}")
        lines.append("")
    if releases:
        lines.append("### Public studio releases")
        for r in releases:
            repo = _collapse_inline(r.get("repo") or "")
            tag = _collapse_inline(r.get("tag") or "")
            pub_date = _collapse_inline(r.get("published_at") or "")[:10]
            url = _collapse_inline(r.get("url") or "")
            date_part = f" (`{pub_date}`)" if pub_date else ""
            url_part = f": {url}" if url else ""
            lines.append(f"- **{repo} `{tag}`**{date_part}{url_part}")
        lines.append("")
    if rnd_data:
        lines.append("### New `rnd-data` raw telemetry commits")
        for c in rnd_data:
            sha = _collapse_inline(c.get("sha") or "")
            c_date = _collapse_inline(c.get("date") or "")[:10]
            msg = _collapse_inline(c.get("message") or "")
            url = _collapse_inline(c.get("url") or "")
            date_part = f" (`{c_date}`)" if c_date else ""
            msg_part = f": {msg}" if msg else ""
            url_part = f" ({url})" if url else ""
            lines.append(f"- `{sha}`{date_part}{msg_part}{url_part}")
        lines.append("")

    date_obj = dt.date.fromisoformat(today)
    pretty_date = f"{date_obj.day} {date_obj.strftime('%B')}"
    order_int = -int(today.replace("-", ""))

    lines.extend([
        "---",
        "",
        f"## 3. Draft Watch Skeleton (`site/src/content/docs/watch/{today}.md`)",
        "",
        "```markdown",
        "---",
        f'title: "The watch: week of {pretty_date}"',
        'description: "<one-sentence summary of what changed upstream and what we measured>"',
        f"date: {today}",
        "sidebar:",
        f"  order: {order_int}",
        "highlights:",
        '  - "<strong>Headline 1:</strong> concrete measured delta with <code>code</code> identifiers."',
        '  - "<strong>Headline 2:</strong> upstream break or fix and what we changed."',
        "---",
        "",
        "Opening paragraph framing the week's bench work for curious engineers.",
        "",
        "## What we acted on",
        "",
        "- **Upstream change or catch.** Exact version, symptom, and the fix we shipped.",
        "",
        "## From our own bench this week",
        "",
        "- **[Brief title](../../briefs/<slug>/):** Measured numbers, honest caveats, and `rnd-data` receipt.",
        "",
        "## How the watch works",
        "",
        "Every acted-on item and studio figure above is measured directly against live upstream registries, CI logs, or SHA-256-pinned receipts in `rnd-data` before landing on the bench.",
        "```",
        "",
    ])
    return "\n".join(lines)


def build_scout_packet(
    library_root: Path,
    *,
    days: int = 7,
    today: dt.date | None = None,
    offline: bool = False,
    state_path: Path | None = None,
    save_state: bool = False,
    orgs: tuple[str, ...] = DEFAULT_ORGS,
) -> dict[str, Any]:
    ref_day = today or dt.datetime.now(dt.timezone.utc).date()
    since_day = ref_day - dt.timedelta(days=days)
    since_date = since_day.isoformat()
    since_iso = f"{since_date}T00:00:00Z"

    warnings: list[dict[str, str]] = []
    upstream = collect_upstream_watchlist(
        library_root,
        offline=offline,
        state_path=state_path,
        save_state=save_state,
        since_iso=since_iso,
    )
    local = collect_local_rnd_changes(library_root, since_date)
    releases = [] if offline else collect_studio_releases(orgs, since_iso, errors=warnings)
    rnd_data = [] if offline else collect_rnd_data_commits(since_iso, errors=warnings)

    return {
        "schema": "rnd-weekly-watch-scout/v1",
        "generated_date": ref_day.isoformat(),
        "since_date": since_date,
        "days": days,
        "degraded": bool(warnings),
        "warnings": warnings,
        "upstream": upstream,
        "local": local,
        "studio_releases": releases,
        "rnd_data_commits": rnd_data,
    }


def _configure_utf8_streams() -> None:
    """Reconfigure stdout/stderr to UTF-8 (errors='replace') so non-ASCII text works under cp1252."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def _write_stdout_utf8(text: str) -> None:
    """Write UTF-8 text to stdout without raising UnicodeEncodeError."""
    try:
        sys.stdout.write(text)
    except UnicodeEncodeError:
        buf = getattr(sys.stdout, "buffer", None)
        if buf is not None:
            buf.write(text.encode("utf-8", errors="replace"))
            buf.flush()
        else:
            encoding = getattr(sys.stdout, "encoding", None) or "ascii"
            sys.stdout.write(text.encode(encoding, errors="replace").decode(encoding))


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_streams()
    parser = argparse.ArgumentParser(description="Build a Weekly Watch scout dossier for mcp-tool-shop-org/rnd.")
    parser.add_argument("--library", type=Path, default=REPO_ROOT, help="Path to rnd checkout")
    parser.add_argument("--days", type=int, default=7, help="Lookback window in days (default: 7)")
    parser.add_argument("--offline", action="store_true", help="Skip all network/gh calls (local scan only)")
    parser.add_argument("--state", type=Path, default=None, help="Optional watchlist state JSON file")
    parser.add_argument("--save-state", action="store_true", help="Persist updated watchlist state to --state")
    parser.add_argument("--json-out", type=Path, default=None, help="Write machine-readable scout JSON here")
    parser.add_argument("--md-out", type=Path, default=None, help="Write Markdown scout dossier here")
    parser.add_argument(
        "--json",
        action="store_true",
        help="Write machine-readable scout JSON to stdout instead of Markdown",
    )
    parser.add_argument(
        "--fail-on-degraded",
        action="store_true",
        help="Exit with code 1 if any upstream gh query failed (packet['degraded'] is True)",
    )
    args = parser.parse_args(argv)

    if args.days < 1:
        parser.error("--days must be >= 1")
    if args.save_state and not args.state:
        parser.error("--save-state requires --state <path>")
    if args.save_state and args.offline:
        parser.error("--save-state cannot be used with --offline")

    packet = build_scout_packet(
        args.library.resolve(),
        days=args.days,
        offline=args.offline,
        state_path=args.state,
        save_state=args.save_state,
    )

    json_text = (
        json.dumps(packet, indent=2, ensure_ascii=False) + "\n"
        if (args.json_out or args.json)
        else None
    )
    if args.json_out and json_text is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json_text, encoding="utf-8")
    if args.md_out:
        md = render_dossier_markdown(packet)
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(md, encoding="utf-8")
    if args.json and json_text is not None:
        _write_stdout_utf8(json_text)
    elif not args.md_out:
        _write_stdout_utf8(render_dossier_markdown(packet))
    if args.fail_on_degraded and packet.get("degraded"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
