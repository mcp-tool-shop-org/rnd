"""Research Bench exporter and local loopback HTTP workbench (`rnd bench` / `rnd serve`).

Zero external dependencies: uses Python standard library (`sqlite3`, `http.server`, `json`)
over the rebuildable SQLite FTS5 index (`rnd.db`).
"""

from __future__ import annotations

import contextlib
import hashlib
import html
import json
import os
import re
import threading
import urllib.parse
from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, model, store

REPO_URL = "https://github.com/mcp-tool-shop-org/rnd"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_HOME_PATH_RE = re.compile(
    r"(?:[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"'`]+|/(?:Users|home)/[^/\s\"'`]+)"
)
_PROMOTED_RE = re.compile(r"(?im)^\s*(?:[-*]\s+)?\*{0,2}Promoted\s*:\*{0,2}\s*(.+?)\s*$")
_H1_RE = re.compile(r"(?m)^#\s+(.+?)\s*$")
_CHART_REF_RE = re.compile(r"/charts/([a-z0-9._-]+?\.(?:svg|png))", re.IGNORECASE)
_FRONTMATTER_TITLE_RE = re.compile(r"(?m)^title:\s*(.+?)\s*$")
_SUMMARY_BULLET_RE = re.compile(r"^[-*]\s+")
_SUMMARY_WS_RE = re.compile(r"\s+")
_SUMMARY_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_SUMMARY_WIKILINK_RE = re.compile(r"\[\[([a-z0-9][a-z0-9._-]*)\]\]")
_SUMMARY_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*")
_SUMMARY_CODE_RE = re.compile(r"`([^`]+)`")


class BenchError(Exception):
    """Structured error raised by bench export or local bench serving."""

    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 2):
        super().__init__(message)
        self.code = code
        self.hint = hint
        self.exit_code = exit_code


def sanitize_public_text(text: str | None) -> str:
    """Replace any user-home directory segment with a generic placeholder."""
    if not text:
        return ""
    s = str(text)
    if "/" not in s and "\\" not in s:
        return s
    return _HOME_PATH_RE.sub("<HOME>", s)


def sanitize_public_url(url: str | None) -> str:
    """Allow only absolute http/https URLs with a non-empty network location."""
    if not url:
        return ""
    raw = str(url).strip()
    if not raw:
        return ""
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return ""
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return ""
    return raw


def is_loopback_host(host: str) -> bool:
    """True only for local loopback interfaces."""
    return (host or "").strip().lower() in LOOPBACK_HOSTS


def _extract_summary(body: str, limit: int = 420) -> str:
    """Extract the `## Summary` section or opening paragraph as clean single-line prose."""
    cleaned = model.strip_binding_comments(body or "")
    lines = cleaned.splitlines()
    target: list[str] = []
    in_summary = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            heading = stripped[3:].strip().lower()
            if heading == "summary":
                in_summary = True
                continue
            if in_summary:
                break
        if in_summary:
            target.append(line)
    block = "\n".join(target).strip() if target else cleaned
    paras: list[str] = []
    cur: list[str] = []
    in_fence = False
    for raw in block.splitlines():
        s = raw.strip()
        if s.startswith("```") or s.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        if not s:
            if cur:
                paras.append(" ".join(cur))
                cur = []
                if len(" ".join(paras)) >= limit:
                    break
            continue
        if s.startswith("#"):
            if paras or cur:
                break
            continue
        cur.append(_SUMMARY_BULLET_RE.sub("", s))
    if cur:
        paras.append(" ".join(cur))
    text = _SUMMARY_WS_RE.sub(" ", " ".join(paras)).strip()
    text = _SUMMARY_LINK_RE.sub(r"\1", text)
    text = _SUMMARY_WIKILINK_RE.sub(r"\1", text)
    text = _SUMMARY_BOLD_RE.sub(r"\1", text)
    text = _SUMMARY_CODE_RE.sub(r"\1", text)
    return model.truncate_text(sanitize_public_text(text), limit)


def _humanize_slug(slug: str) -> str:
    stem = slug[:-4] if slug.endswith((".svg", ".png")) else slug
    words = [w for w in re.split(r"[-_]+", stem) if w]
    acronyms = {"cuda": "CUDA", "npu": "NPU", "cpu": "CPU", "igpu": "iGPU", "vram": "VRAM", "e4b": "E4B", "kev": "KEV"}
    return " ".join(acronyms.get(w.lower(), w.capitalize()) for w in words)


def _scan_brief_chart_links(root: Path) -> dict[str, list[dict[str, str]]]:
    """Map chart stems (without extension) to the Research Briefs that embed them."""
    briefs_dir = Path(root) / "site" / "src" / "content" / "docs" / "briefs"
    mapping: dict[str, list[dict[str, str]]] = {}
    if not briefs_dir.is_dir():
        return mapping
    for md in sorted(briefs_dir.glob("*.md")):
        if md.name == "index.md":
            continue
        try:
            text = md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        tm = _FRONTMATTER_TITLE_RE.search(text[:800])
        title = tm.group(1).strip().strip("\"'") if tm else _humanize_slug(md.stem)
        seen_stems: set[str] = set()
        for m in _CHART_REF_RE.finditer(text):
            stem = Path(m.group(1)).stem
            if stem in seen_stems:
                continue
            seen_stems.add(stem)
            mapping.setdefault(stem, []).append({"slug": md.stem, "title": title})
    return mapping


def _collect_charts(root: Path) -> list[dict]:
    """Load SHA-256 verified chart metadata from `site/public/charts/png-manifest.json`."""
    manifest_path = Path(root) / "site" / "public" / "charts" / "png-manifest.json"
    if not manifest_path.is_file():
        return []
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(manifest, dict):
        return []
    brief_links = _scan_brief_chart_links(root)
    charts: list[dict] = []
    for svg_name in sorted(manifest):
        rec = manifest[svg_name]
        if not isinstance(rec, dict):
            continue
        stem = Path(svg_name).stem
        charts.append(
            {
                "slug": stem,
                "title": _humanize_slug(stem),
                "svg": svg_name,
                "png": str(rec.get("png") or f"{stem}.png"),
                "width": int(rec.get("width") or 1200),
                "height": int(rec.get("height") or 480),
                "svg_sha256": str(rec.get("svg_sha256") or ""),
                "png_sha256": str(rec.get("png_sha256") or ""),
                "briefs": brief_links.get(stem, []),
            }
        )
    return charts


def _collect_experiments(root: Path, con, charts: list[dict]) -> list[dict]:
    """Combine `experiments/*` directories with indexed `experiments`/`runs` rows and chart links."""
    exp_rows = {
        r["name"]: dict(r)
        for r in con.execute("SELECT name, status, template, design FROM experiments")
    }
    run_counts = {
        r["experiment"]: int(r["n"])
        for r in con.execute("SELECT experiment, count(*) AS n FROM runs GROUP BY experiment")
    }
    exp_dir = Path(root) / "experiments"
    names = set(exp_rows.keys())
    if exp_dir.is_dir():
        for child in exp_dir.iterdir():
            if child.is_dir() and not child.name.startswith("."):
                names.add(child.name)

    chart_slugs = [c["slug"] for c in charts]
    out: list[dict] = []
    for name in sorted(names):
        row = exp_rows.get(name, {})
        folder = exp_dir / name
        readme = folder / "README.md"
        has_readme = readme.is_file()
        title = _humanize_slug(name)
        summary = ""
        promoted = ""
        if has_readme:
            try:
                raw = readme.read_text(encoding="utf-8", errors="replace")
            except OSError:
                raw = ""
            h1 = _H1_RE.search(raw)
            if h1:
                title = sanitize_public_text(h1.group(1).strip())
            pm = _PROMOTED_RE.search(raw)
            if pm:
                promoted = sanitize_public_text(pm.group(1).strip())
            summary = _extract_summary(raw, limit=260)
        tokens = [t for t in re.split(r"[-_]+", name.lower()) if len(t) >= 3]
        matched_charts = [
            slug
            for slug in chart_slugs
            if name.lower() in slug.lower()
            or (tokens and all(tok in slug.lower() for tok in tokens[:2]))
        ]
        out.append(
            {
                "name": name,
                "title": title,
                "status": row.get("status") or ("active" if has_readme else "workspace"),
                "template": row.get("template") or "",
                "design": row.get("design") or "",
                "has_readme": has_readme,
                "summary": summary,
                "promoted": promoted,
                "runs_count": run_counts.get(name, 0),
                "charts": matched_charts[:4],
                "path": f"experiments/{name}",
            }
        )
    return out


def export_bench_data(root: Path, con) -> dict:
    """Export the full Research Bench dataset from the read-only SQLite index and repo files."""
    root = Path(root)
    built_row = con.execute("SELECT value FROM meta WHERE key='built_at'").fetchone()
    built_at = built_row["value"] if built_row else ""

    sources_by_entry: dict[str, list[dict]] = {}
    source_tier_counts: Counter[str] = Counter()
    for r in con.execute("SELECT entry_id, tier, url, label FROM sources ORDER BY entry_id, ord"):
        tier = r["tier"] or "primary"
        source_tier_counts[tier] += 1
        sources_by_entry.setdefault(r["entry_id"], []).append(
            {
                "tier": tier,
                "url": sanitize_public_url(r["url"]),
                "label": sanitize_public_text(r["label"] or ""),
            }
        )

    links_by_src: dict[str, list[str]] = {}
    backlinks_by_dst: dict[str, list[str]] = {}
    for r in con.execute("SELECT src, dst FROM links ORDER BY src, dst"):
        links_by_src.setdefault(r["src"], []).append(r["dst"])
        backlinks_by_dst.setdefault(r["dst"], []).append(r["src"])

    claims_by_entry: dict[str, list[dict]] = {}
    claim_state_counts: Counter[str] = Counter()
    all_claims_raw = list(
        con.execute(
            "SELECT entry_id, ord, id, state, confidence, text, via, relations "
            "FROM claims ORDER BY entry_id, ord"
        )
    )
    for r in all_claims_raw:
        state = r["state"] or r["confidence"] or "unverified"
        claim_state_counts[state] += 1
        rels = json.loads(r["relations"] or "{}")
        claims_by_entry.setdefault(r["entry_id"], []).append(
            {
                "id": r["id"] or f"{r['entry_id']}#{r['ord']}",
                "state": state,
                "text": sanitize_public_text(model.strip_binding_comments(r["text"] or "")),
                "via": sanitize_public_text(r["via"] or ""),
                "relations": rels,
            }
        )

    entries_list: list[dict] = []
    instruments_list: list[dict] = []
    claims_flat: list[dict] = []
    kind_counts: Counter[str] = Counter()
    relevance_counts: Counter[str] = Counter()
    field_counts: Counter[str] = Counter()

    entry_rows = list(
        con.execute(
            "SELECT id, path, title, date, kind, relevance, status, fields, tags, body, relevance_note, extra "
            "FROM entries ORDER BY date DESC, id ASC"
        )
    )
    for r in entry_rows:
        fields = json.loads(r["fields"] or "[]")
        tags = json.loads(r["tags"] or "[]")
        extra = json.loads(r["extra"] or "{}")
        kind = r["kind"] or "finding"
        relevance = r["relevance"] or "reference"
        kind_counts[kind] += 1
        relevance_counts[relevance] += 1
        for f in fields:
            field_counts[f] += 1

        entry_claims = claims_by_entry.get(r["id"], [])
        entry_sources = sources_by_entry.get(r["id"], [])
        summary = _extract_summary(r["body"] or "")

        for c in entry_claims:
            claims_flat.append(
                {
                    "id": c["id"],
                    "entry_id": r["id"],
                    "entry_title": sanitize_public_text(r["title"] or r["id"]),
                    "entry_date": r["date"] or "",
                    "entry_kind": kind,
                    "entry_relevance": relevance,
                    "entry_fields": fields,
                    "state": c["state"],
                    "text": c["text"],
                    "via": c["via"],
                    "relations": c["relations"],
                }
            )

        if kind == "instrument":
            instruments_list.append(
                {
                    "id": r["id"],
                    "path": r["path"] or "",
                    "title": sanitize_public_text(r["title"] or r["id"]),
                    "date": r["date"] or "",
                    "relevance": relevance,
                    "fields": fields,
                    "tags": tags,
                    "instrument_status": str(extra.get("instrument_status") or "shipped"),
                    "when": sanitize_public_text(str(extra.get("when") or "")),
                    "where": sanitize_public_text(str(extra.get("where") or "")),
                    "invoke": sanitize_public_text(str(extra.get("invoke") or "")),
                    "summary": summary,
                }
            )
        else:
            entries_list.append(
                {
                    "id": r["id"],
                    "path": r["path"] or "",
                    "title": sanitize_public_text(r["title"] or r["id"]),
                    "date": r["date"] or "",
                    "kind": kind,
                    "relevance": relevance,
                    "status": r["status"] or "active",
                    "fields": fields,
                    "tags": tags,
                    "summary": summary,
                    "relevance_note": sanitize_public_text(r["relevance_note"] or ""),
                    "claims": entry_claims,
                    "sources": entry_sources,
                    "links": links_by_src.get(r["id"], []),
                    "backlinks": backlinks_by_dst.get(r["id"], []),
                }
            )

    instruments_list.sort(key=lambda item: (item["instrument_status"] != "shipped", item["id"]))
    questions_total = int(con.execute("SELECT count(*) FROM questions").fetchone()[0])

    charts = _collect_charts(root)
    experiments = _collect_experiments(root, con, charts)

    cat_meta_row = con.execute(
        "SELECT name, title, upstream, ref, synced_at, license, count, lanes FROM catalogs ORDER BY name LIMIT 1"
    ).fetchone()
    catalog_meta = (
        {
            "name": cat_meta_row["name"],
            "title": cat_meta_row["title"] or cat_meta_row["name"],
            "upstream": cat_meta_row["upstream"] or "",
            "ref": cat_meta_row["ref"] or "",
            "synced_at": cat_meta_row["synced_at"] or "",
            "license": cat_meta_row["license"] or "",
            "count": int(cat_meta_row["count"] or 0),
            "lanes": json.loads(cat_meta_row["lanes"] or "[]"),
        }
        if cat_meta_row
        else None
    )
    catalog_items = [
        {
            "catalog": r["catalog"],
            "name": r["name"],
            "family": r["family"] or "",
            "lanes": [x.strip() for x in (r["lanes"] or "").split("|") if x.strip()],
            "fit": r["fit"] or "-",
            "license": r["license"] or "",
            "description": sanitize_public_text(r["description"] or ""),
            "note": sanitize_public_text(r["note"] or r["family_note"] or ""),
            "url": sanitize_public_url(r["url"]),
        }
        for r in con.execute(
            "SELECT catalog, name, family, lanes, fit, license, description, note, family_note, url "
            "FROM catalog_items ORDER BY catalog, name"
        )
    ]

    return {
        "generated_at": built_at,
        "version": __version__,
        "repo_url": REPO_URL,
        "stats": {
            "entries_total": len(entries_list),
            "instruments_total": len(instruments_list),
            "indexed_total": len(entries_list) + len(instruments_list),
            "questions_total": questions_total,
            "claims_total": len(claims_flat),
            "claims_by_state": dict(sorted(claim_state_counts.items())),
            "sources_total": sum(source_tier_counts.values()),
            "sources_by_tier": dict(sorted(source_tier_counts.items())),
            "experiments_total": len(experiments),
            "experiments_with_readme": sum(1 for e in experiments if e["has_readme"]),
            "charts_total": len(charts),
            "catalog_total": len(catalog_items),
            "by_kind": dict(sorted(kind_counts.items())),
            "by_relevance": dict(sorted(relevance_counts.items())),
            "top_fields": [{"field": f, "count": n} for f, n in field_counts.most_common(24)],
        },
        "entries": entries_list,
        "claims": claims_flat,
        "instruments": instruments_list,
        "experiments": experiments,
        "charts": charts,
        "catalog": {"meta": catalog_meta, "items": catalog_items},
    }


def search_bench(con, query: str, limit: int = 25) -> dict:
    """Run live read-only FTS5 search over entries, claims, and catalogs."""
    q = (query or "").strip()
    cap = max(1, min(int(limit or 25), 100))
    if not q:
        return {"query": "", "entries": [], "claims": [], "catalog": []}
    fts = store.fts_query(q)
    if not fts:
        return {"query": q, "entries": [], "claims": [], "catalog": []}

    entries = [
        {
            "id": r["id"],
            "title": sanitize_public_text(r["title"]),
            "date": r["date"] or "",
            "kind": r["kind"] or "",
            "relevance": r["relevance"] or "",
            "snippet": sanitize_public_text(r["snippet"] or ""),
        }
        for r in con.execute(
            "SELECT e.id, e.title, e.date, e.kind, e.relevance, "
            "snippet(entries_fts, 3, '[', ']', '…', 18) AS snippet "
            "FROM entries_fts JOIN entries e ON e.id = entries_fts.id "
            "WHERE entries_fts MATCH ? ORDER BY bm25(entries_fts) LIMIT ?",
            (fts, cap),
        )
    ]
    claims = [
        {
            "entry_id": r["entry_id"],
            "id": r["id"] or f"{r['entry_id']}#{r['ord']}",
            "state": r["state"] or r["confidence"] or "unverified",
            "entry_title": sanitize_public_text(r["title"]),
            "text": sanitize_public_text(model.strip_binding_comments(r["text"] or "")),
        }
        for r in con.execute(
            "SELECT c.entry_id, c.ord, c.id, c.state, c.confidence, c.text, e.title "
            "FROM claims_fts JOIN claims c ON c.entry_id = claims_fts.entry_id AND c.ord = claims_fts.ord "
            "JOIN entries e ON e.id = c.entry_id "
            "WHERE claims_fts MATCH ? ORDER BY bm25(claims_fts) LIMIT ?",
            (fts, cap),
        )
    ]
    cat_hits = [
        {
            "catalog": r["catalog"],
            "name": r["name"],
            "family": r["family"] or "",
            "fit": r["fit"] or "-",
            "description": sanitize_public_text(r["description"] or ""),
            "url": sanitize_public_url(r["url"]),
        }
        for r in con.execute(
            "SELECT ci.catalog, ci.name, ci.family, ci.fit, ci.description, ci.url "
            "FROM catalog_fts JOIN catalog_items ci "
            "ON ci.catalog = catalog_fts.catalog AND ci.name = catalog_fts.name "
            "WHERE catalog_fts MATCH ? ORDER BY bm25(catalog_fts) LIMIT ?",
            (fts, cap),
        )
    ]
    return {"query": q, "entries": entries, "claims": claims, "catalog": cat_hits}


def get_entry_detail(con, entry_id: str) -> dict | None:
    """Load one full entry (including raw Markdown body, claims, sources, links, backlinks)."""
    row = con.execute(
        "SELECT id, path, title, date, kind, relevance, status, fields, tags, body, relevance_note, extra "
        "FROM entries WHERE id=?",
        (entry_id,),
    ).fetchone()
    if row is None:
        return None
    claims = [
        {
            "id": r["id"] or f"{entry_id}#{r['ord']}",
            "state": r["state"] or r["confidence"] or "unverified",
            "text": sanitize_public_text(model.strip_binding_comments(r["text"] or "")),
            "via": sanitize_public_text(r["via"] or ""),
            "relations": json.loads(r["relations"] or "{}"),
        }
        for r in con.execute(
            "SELECT ord, id, state, confidence, text, via, relations FROM claims WHERE entry_id=? ORDER BY ord",
            (entry_id,),
        )
    ]
    sources = [
        {"tier": r["tier"] or "primary", "url": sanitize_public_url(r["url"]), "label": sanitize_public_text(r["label"] or "")}
        for r in con.execute("SELECT tier, url, label FROM sources WHERE entry_id=? ORDER BY ord", (entry_id,))
    ]
    links = [r["dst"] for r in con.execute("SELECT dst FROM links WHERE src=? ORDER BY dst", (entry_id,))]
    backlinks = [r["src"] for r in con.execute("SELECT src FROM links WHERE dst=? ORDER BY src", (entry_id,))]
    return {
        "id": row["id"],
        "path": row["path"] or "",
        "title": sanitize_public_text(row["title"] or row["id"]),
        "date": row["date"] or "",
        "kind": row["kind"] or "",
        "relevance": row["relevance"] or "",
        "status": row["status"] or "active",
        "fields": json.loads(row["fields"] or "[]"),
        "tags": json.loads(row["tags"] or "[]"),
        "relevance_note": sanitize_public_text(row["relevance_note"] or ""),
        "body": sanitize_public_text(model.strip_binding_comments(row["body"] or "")),
        "claims": claims,
        "sources": sources,
        "links": links,
        "backlinks": backlinks,
    }


def _render_local_bench_html(title: str) -> bytes:
    """Self-contained local Research Bench HTML UI backed by `/api/bench.json` and `/api/search`."""
    safe_title = html.escape(title)
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{safe_title}</title>
<style>
:root{{color-scheme:dark;--bg:#0b0f17;--panel:#111827;--panel2:#161f31;--edge:#263248;--fg:#f8fafc;--muted:#cbd5e1;--accent:#38bdf8;--good:#34d399;--warn:#fbbf24;--bad:#f87171}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.55 system-ui,-apple-system,Segoe UI,sans-serif}}
header{{padding:18px 24px;border-bottom:1px solid var(--edge);display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;background:#0e1420}}
h1{{margin:0;font-size:18px}}main{{max-width:1200px;margin:0 auto;padding:20px 24px 48px}}
.kicker{{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);font-weight:700}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:16px 0}}
.stat{{background:var(--panel);border:1px solid var(--edge);border-radius:10px;padding:10px 12px}}.stat b{{display:block;font-size:20px;margin-top:2px}}
.bar{{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:16px 0}}
input[type=search]{{flex:1 1 280px;background:var(--panel);color:var(--fg);border:1px solid var(--edge);border-radius:8px;padding:9px 12px;font-size:14px}}
.tabs{{display:flex;flex-wrap:wrap;gap:6px}}button.tab{{background:var(--panel);color:var(--muted);border:1px solid var(--edge);border-radius:8px;padding:7px 12px;cursor:pointer;font-weight:600}}
button.tab.on{{background:#0e2a3b;border-color:var(--accent);color:#bae6fd}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:12px}}
.card{{background:var(--panel);border:1px solid var(--edge);border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:8px}}
.card h3{{margin:0;font-size:15px}}.meta{{font-size:12px;color:var(--muted);display:flex;flex-wrap:wrap;gap:6px;align-items:center}}
.pill{{font-size:11px;font-weight:700;padding:2px 7px;border-radius:999px;background:var(--panel2);border:1px solid var(--edge);color:var(--muted)}}
.pill.verified{{color:var(--good);border-color:#065f46}}.pill.wrong,.pill.disputed{{color:var(--bad);border-color:#7f1d1d}}.pill.unverified{{color:var(--warn);border-color:#78350f}}
pre{{background:#070a10;border:1px solid var(--edge);border-radius:8px;padding:10px;overflow:auto;font-size:12px;white-space:pre-wrap}}
img.chart{{width:100%;height:auto;border-radius:8px;background:#fff;border:1px solid var(--edge)}}
</style>
</head>
<body>
<header>
  <div><div class="kicker">LOCAL RESEARCH BENCH · LOOPBACK SQLITE FTS5</div><h1>{safe_title}</h1></div>
  <div id="status" class="meta">Loading live bench index…</div>
</header>
<main>
  <section id="stats" class="stats" aria-label="Bench telemetry"></section>
  <div class="bar">
    <input id="q" type="search" placeholder="Live SQLite FTS5 search across entries, claims, instruments, and catalogs…" aria-label="Search research bench">
    <div class="tabs" role="tablist">
      <button class="tab on" data-tab="entries" role="tab" aria-selected="true">Entries</button>
      <button class="tab" data-tab="claims" role="tab" aria-selected="false">Claims</button>
      <button class="tab" data-tab="experiments" role="tab" aria-selected="false">Experiments &amp; Charts</button>
      <button class="tab" data-tab="instruments" role="tab" aria-selected="false">Instruments &amp; Catalog</button>
    </div>
  </div>
  <div id="view" class="grid"></div>
</main>
<script>
let DATA=null, TAB='entries';
const esc=s=>String(s??'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]));
async function boot(){{
  const r=await fetch('/api/bench.json'); DATA=await r.json();
  const st=DATA.stats;
  document.getElementById('status').textContent=`rnd v${{DATA.version}} · built ${{DATA.generated_at||'now'}}`;
  document.getElementById('stats').innerHTML=[
    ['Entries',st.entries_total],['Claims',`${{st.claims_total}} (${{st.claims_by_state.verified||0}} ✓)`],
    ['Wrong / Disputed',`${{st.claims_by_state.wrong||0}} / ${{st.claims_by_state.disputed||0}}`],
    ['Sources',`${{st.sources_total}} (${{st.sources_by_tier.primary||0}} primary)`],
    ['Experiments / Charts',`${{st.experiments_total}} / ${{st.charts_total}}`],
    ['Instruments / Catalog',`${{st.instruments_total}} / ${{st.catalog_total}}`]
  ].map(([k,v])=>`<div class="stat"><span class="meta">${{esc(k)}}</span><b>${{esc(v)}}</b></div>`).join('');
  render();
}}
async function render(){{
  if(!DATA)return;
  const q=document.getElementById('q').value.trim();
  const el=document.getElementById('view');
  if(q){{
    const r=await fetch('/api/search?q='+encodeURIComponent(q)+'&limit=30');
    const res=await r.json();
    const cards=[
      ...res.entries.map(e=>`<article class="card"><div class="meta"><span class="pill">${{esc(e.kind)}}</span><span class="pill">${{esc(e.relevance)}}</span><span>${{esc(e.date)}}</span></div><h3>${{esc(e.title)}}</h3><p class="meta">${{esc(e.snippet)}}</p><code class="meta">python -m rnd show ${{esc(e.id)}}</code></article>`),
      ...res.claims.map(c=>`<article class="card"><div class="meta"><span class="pill ${{esc(c.state)}}">${{esc(c.state)}}</span><span>${{esc(c.entry_id)}}</span></div><p>${{esc(c.text)}}</p></article>`),
      ...res.catalog.map(i=>`<article class="card"><div class="meta"><span class="pill">catalog:${{esc(i.fit)}}</span><span>${{esc(i.family)}}</span></div><h3>${{esc(i.name)}}</h3><p class="meta">${{esc(i.description)}}</p></article>`)
    ];
    el.innerHTML=cards.join('')||'<p class="meta">No FTS5 hits.</p>'; return;
  }}
  if(TAB==='entries'){{
    el.innerHTML=DATA.entries.slice(0,80).map(e=>`<article class="card"><div class="meta"><span class="pill">${{esc(e.kind)}}</span><span class="pill">${{esc(e.relevance)}}</span><span>${{esc(e.date)}}</span></div><h3>${{esc(e.title)}}</h3><p class="meta">${{esc(e.summary)}}</p><div class="meta">${{e.claims.length}} claims · ${{e.sources.length}} sources</div></article>`).join('');
  }}else if(TAB==='claims'){{
    el.innerHTML=DATA.claims.slice(0,120).map(c=>`<article class="card"><div class="meta"><span class="pill ${{esc(c.state)}}">${{esc(c.state)}}</span><span>${{esc(c.entry_date)}}</span></div><p>${{esc(c.text)}}</p><div class="meta">${{esc(c.entry_title)}}</div></article>`).join('');
  }}else if(TAB==='experiments'){{
    el.innerHTML=[
      ...DATA.charts.map(c=>`<article class="card"><h3>${{esc(c.title)}}</h3><img class="chart" src="/charts/${{encodeURIComponent(c.svg)}}" alt="${{esc(c.title)}}" loading="lazy"><div class="meta">${{c.width}}×${{c.height}} · sha256 ${{esc(c.svg_sha256.slice(0,12))}}</div></article>`),
      ...DATA.experiments.map(x=>`<article class="card"><div class="meta"><span class="pill">${{esc(x.status)}}</span><span>${{esc(x.path)}}</span></div><h3>${{esc(x.title)}}</h3><p class="meta">${{esc(x.summary||'No README summary yet.')}}</p></article>`)
    ].join('');
  }}else{{
    el.innerHTML=DATA.instruments.map(i=>`<article class="card"><div class="meta"><span class="pill verified">${{esc(i.instrument_status)}}</span><span>${{esc(i.id)}}</span></div><h3>${{esc(i.title)}}</h3><p class="meta">${{esc(i.when||i.summary)}}</p></article>`).join('');
  }}
}}
let searchTimer=null;
const qInput=document.getElementById('q');
qInput.addEventListener('input',()=>{{
  clearTimeout(searchTimer);
  searchTimer=setTimeout(()=>render(),150);
}});
qInput.addEventListener('keydown',e=>{{
  if(e.key==='Enter'){{clearTimeout(searchTimer);render();}}
}});
document.querySelectorAll('button.tab').forEach(b=>b.addEventListener('click',()=>{{
  clearTimeout(searchTimer);
  TAB=b.dataset.tab;
  document.querySelectorAll('button.tab').forEach(x=>{{x.classList.toggle('on',x===b);x.setAttribute('aria-selected',x===b?'true':'false');}});
  render();
}}));
boot();
</script>
</body>
</html>"""
    return page.encode("utf-8")


def _stat_sig(path: Path) -> tuple[int, int] | None:
    """Return `(mtime_ns, size)` for a file path, or None if unavailable."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    return (st.st_mtime_ns, st.st_size)


def _bench_input_fingerprint(root: Path, db_path: Path) -> tuple:
    """Compute a lightweight metadata fingerprint of all inputs to `export_bench_data`."""
    db_sig = _stat_sig(db_path)
    manifest_sig = _stat_sig(root / "site" / "public" / "charts" / "png-manifest.json")

    brief_sigs: list[tuple[str, int, int]] = []
    briefs_dir = root / "site" / "src" / "content" / "docs" / "briefs"
    try:
        with os.scandir(briefs_dir) as it:
            for entry in it:
                if entry.name.endswith(".md") and entry.is_file():
                    try:
                        st = entry.stat()
                    except OSError:
                        continue
                    brief_sigs.append((entry.name, st.st_mtime_ns, st.st_size))
    except OSError:
        pass
    brief_sigs.sort()

    exp_sigs: list[tuple[str, tuple[int, int] | None]] = []
    exp_dir = root / "experiments"
    try:
        with os.scandir(exp_dir) as it:
            for entry in it:
                if not entry.name.startswith(".") and entry.is_dir():
                    exp_sigs.append((entry.name, _stat_sig(Path(entry.path) / "README.md")))
    except OSError:
        pass
    exp_sigs.sort()

    return (db_sig, manifest_sig, tuple(brief_sigs), tuple(exp_sigs))


def _build_bench_cache_entry(fingerprint: tuple, data: dict) -> dict:
    """Serialize a bench export payload once and derive its strong ETag and stats snapshot."""
    payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
    etag = f'"{hashlib.sha256(payload).hexdigest()}"'
    return {
        "fingerprint": fingerprint,
        "payload": payload,
        "etag": etag,
        "stats": data["stats"],
    }


def _etag_matches(if_none_match: str | None, current_etag: str) -> bool:
    """Return True when an `If-None-Match` header matches `current_etag`."""
    if not if_none_match:
        return False
    for raw in if_none_match.split(","):
        tag = raw.strip()
        if tag == "*":
            return True
        if tag.startswith("W/"):
            tag = tag[2:].strip()
        if tag == current_etag:
            return True
    return False


def create_bench_server(
    root: Path,
    db_path: Path | str | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> ThreadingHTTPServer:
    """Create a loopback-only HTTP server exposing the local Research Bench UI and JSON API."""
    if not is_loopback_host(host):
        raise BenchError(
            "BENCH_HOST_REFUSED",
            f"refusing to bind non-loopback host {host!r}",
            "use 127.0.0.1, localhost, or ::1 — the local bench stays on loopback only",
            exit_code=2,
        )
    root_path = Path(root).resolve()
    resolved_db_path = Path(db_path) if db_path is not None else store.default_db(root_path)
    charts_dir = (root_path / "site" / "public" / "charts").resolve()
    allowed_charts: dict[str, tuple[str, Path]] = {}
    if charts_dir.is_dir():
        for chart_file in charts_dir.iterdir():
            ext = chart_file.suffix.lower()
            if chart_file.is_file() and ext in (".svg", ".png"):
                ctype = "image/svg+xml" if ext == ".svg" else "image/png"
                allowed_charts[chart_file.name] = (ctype, chart_file.resolve())
    # Ensure index is fresh once at startup; subsequent API calls reuse the fingerprinted cache.
    con, problems = store.connect(root_path, db_path, rebuild=True)
    if con is None:
        msg = "; ".join(str(p) for p in problems[:3]) or "index could not be built"
        raise BenchError("INDEX_INVALID", msg, "run `rnd check` to fix library errors", exit_code=1)
    startup_fp = _bench_input_fingerprint(root_path, resolved_db_path)
    with contextlib.closing(con):
        startup_data = export_bench_data(root_path, con)

    cache_lock = threading.Lock()
    cache_state = _build_bench_cache_entry(startup_fp, startup_data)

    def _get_bench_cache() -> dict | None:
        nonlocal cache_state
        fp = _bench_input_fingerprint(root_path, resolved_db_path)
        with cache_lock:
            if cache_state["fingerprint"] == fp:
                return cache_state
            req_con, _ = store.connect(root_path, db_path, rebuild=False)
            if req_con is None:
                return None
            with contextlib.closing(req_con):
                data = export_bench_data(root_path, req_con)
            cache_state = _build_bench_cache_entry(fp, data)
            return cache_state

    index_html = _render_local_bench_html("Research and Development — Local Bench")

    class BenchHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def _send_bytes(
            self,
            code: int,
            content_type: str,
            payload: bytes,
            *,
            cache_control: str = "no-store",
            etag: str | None = None,
        ) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", cache_control)
            if etag is not None:
                self.send_header("ETag", etag)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(payload)

        def _send_not_modified(self, etag: str) -> None:
            self.send_response(HTTPStatus.NOT_MODIFIED)
            self.send_header("Cache-Control", "no-cache")
            self.send_header("ETag", etag)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()

        def _send_json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(code, "application/json; charset=utf-8", body)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            route = parsed.path
            if route in ("/", "/index.html"):
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", index_html)
                return
            if route == "/health":
                stats = cache_state["stats"]
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "version": __version__,
                        "entries": stats["entries_total"],
                        "claims": stats["claims_total"],
                        "experiments": stats["experiments_total"],
                        "charts": stats["charts_total"],
                    },
                )
                return
            if route == "/api/bench.json":
                cached = _get_bench_cache()
                if cached is None:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "INDEX_UNAVAILABLE"})
                    return
                if _etag_matches(self.headers.get("If-None-Match"), cached["etag"]):
                    self._send_not_modified(cached["etag"])
                    return
                self._send_bytes(
                    HTTPStatus.OK,
                    "application/json; charset=utf-8",
                    cached["payload"],
                    cache_control="no-cache",
                    etag=cached["etag"],
                )
                return
            if route == "/api/search":
                qs = urllib.parse.parse_qs(parsed.query)
                query = (qs.get("q") or [""])[0]
                try:
                    limit = int((qs.get("limit") or ["25"])[0])
                except ValueError:
                    limit = 25
                req_con, _ = store.connect(root_path, db_path, rebuild=False)
                if req_con is None:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "INDEX_UNAVAILABLE"})
                    return
                with contextlib.closing(req_con):
                    self._send_json(HTTPStatus.OK, search_bench(req_con, query, limit=limit))
                return
            if route.startswith("/api/entry/"):
                entry_id = urllib.parse.unquote(route[len("/api/entry/") :]).strip("/")
                req_con, _ = store.connect(root_path, db_path, rebuild=False)
                if req_con is None:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": "INDEX_UNAVAILABLE"})
                    return
                with contextlib.closing(req_con):
                    detail = get_entry_detail(req_con, entry_id)
                if detail is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND", "id": entry_id})
                else:
                    self._send_json(HTTPStatus.OK, detail)
                return
            if route.startswith("/charts/"):
                raw_name = urllib.parse.unquote(route[len("/charts/") :])
                item = allowed_charts.get(raw_name)
                if item is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND"})
                    return
                ctype, safe_path = item
                self._send_bytes(HTTPStatus.OK, ctype, safe_path.read_bytes())
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "NOT_FOUND", "path": route})

    return ThreadingHTTPServer((host, int(port)), BenchHandler)
