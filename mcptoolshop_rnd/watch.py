"""Watch the sources in watchlist.json and report what is new since the last check.

`rnd watch` is the deterministic half of the weekly watch ritual: it fetches each source, compares what it
finds with the items seen before, and reports only the new ones. Reading and ranking them is the scout's job.

Source kinds:

- github-releases: the repository's latest releases (drafts skipped), through `gh api`. A pre-release is never
  reported as the latest version; a newer one is reported apart. Each item keeps its release notes (`body`), so the
  scout reads them locally instead of fetching the page.
- github-commits: the default branch's latest commits, through `gh api`.
- huggingface: a Hugging Face model listing URL (the API's JSON); a model is new the first time it is listed.
- feed: an Atom or RSS feed.
- page: a web page and a `pattern` regex with one group; each distinct match is an item, so a new version
  string on a release-notes page is a new item.

The state file maps each source id to the item keys already seen. A source with no state yet is a baseline:
its items are recorded and none is reported as new. A source that can't be reached is reported as unknown
with the reason, and its state is left as it was, so nothing is skipped silently.
"""
from __future__ import annotations

import datetime as dt
import email.utils
import http.client
import json
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import xml.parsers.expat as expat
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .probe import (
    MAX_FEED_BYTES,
    MAX_HTTP_BYTES,
    MAX_JSON_BYTES,
    MAX_PAGE_BYTES,
    UA,
    FetchResponseError,
    ProbeError,
    fetch_safe_bytes,
    format_network_error,
    gh_json,
    validate_url,
)

KINDS = ("github-releases", "github-commits", "huggingface", "feed", "page")
KEEP = 300  # keys remembered per source; enough to outlast any one source's listing
BODY_CAP = 6000  # characters of a release body or commit message kept for the scout to read locally
_GH_SEG = r"(?!\.\.?(?:/|$))[\w.-]+"
GITHUB_RE = re.compile(rf"^https://github\.com/({_GH_SEG}/{_GH_SEG}?)/?$")
_SINCE_ISO_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:[Zz]|[+-]\d{2}:?\d{2})?)?$"
)
_ISO_FRAC_RE = re.compile(r"\.(\d+)(?=(?:[+-]\d{2}:?\d{2})?$)")
_ISO_TZ_COMPACT_RE = re.compile(r"([+-]\d{2})(\d{2})$")
ATOM = "{http://www.w3.org/2005/Atom}"
RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
RSS1 = "{http://purl.org/rss/1.0/}"


class WatchError(Exception):
    """Structured error raised when loading watchlists, watch state, or source feeds."""

    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def http_text(url: str, *, allow_http: bool = False, max_bytes: int | None = None) -> str:
    """Fetch text from `url` using safe HTTP/HTTPS fetching and UTF-8 decoding."""
    limit = min(MAX_HTTP_BYTES, max_bytes) if max_bytes is not None else MAX_HTTP_BYTES
    try:
        raw = fetch_safe_bytes(url, headers={"User-Agent": UA}, max_bytes=limit, allow_http=allow_http)
    except FetchResponseError as exc:
        raise WatchError("WATCH_BAD_PAYLOAD", str(exc),
                         exc.hint or "the remote response was malformed or exceeded the download size limit") from exc
    except ValueError as exc:
        raise WatchError("WATCH_INVALID_URL", str(exc),
                         "use a public https:// URL (or allow_http for feed/page)") from exc
    return raw.decode("utf-8", errors="replace")


def _validate_github_url(url: str) -> str:
    m = GITHUB_RE.match(url.strip()) if isinstance(url, str) else None
    if not m:
        raise WatchError("WATCHLIST_INVALID", f"{url!r} is not a https://github.com/<owner>/<repo> URL")
    owner, repo = m.group(1).split("/", 1)
    if owner in (".", "..") or repo in (".", ".."):
        raise WatchError("WATCHLIST_INVALID", f"{url!r} contains invalid path segments")
    return m.group(1)


def load_watchlist(path: Path) -> list[dict]:
    """Load and validate the source entries from `watchlist.json` at `path`."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WatchError("WATCHLIST_UNREADABLE", f"{path}: {exc}", "the watchlist is docs/watchlist.json in the library")
    if not isinstance(doc, dict):
        raise WatchError("WATCHLIST_INVALID", f"{path}: watchlist must be a JSON object")
    sources = doc.get("sources", [])
    if not isinstance(sources, list):
        raise WatchError("WATCHLIST_INVALID", f"{path}: 'sources' must be a list")
    seen = set()
    for s in sources:
        if not isinstance(s, dict):
            raise WatchError("WATCHLIST_INVALID", "every watchlist source must be an object")
        sid = s.get("id")
        if not isinstance(sid, str) or not sid.strip() or sid in seen:
            raise WatchError("WATCHLIST_INVALID", f"source id missing or repeated: {sid!r}")
        seen.add(sid)
        kind = s.get("kind")
        if kind not in KINDS:
            raise WatchError("WATCHLIST_INVALID", f"{sid}: kind {kind!r} is not one of {', '.join(KINDS)}")
        url = s.get("url")
        if not isinstance(url, str) or not url.strip():
            raise WatchError("WATCHLIST_INVALID", f"{sid}: url must be a non-empty string")
        if kind.startswith("github-"):
            try:
                _validate_github_url(url)
            except WatchError as exc:
                raise WatchError("WATCHLIST_INVALID", f"{sid}: {exc}") from exc
        else:
            allow_http = s.get("allow_http") is True and kind in ("feed", "page")
            try:
                parts = validate_url(url, allow_http=allow_http, resolve_dns=False)
            except ValueError as exc:
                raise WatchError("WATCHLIST_INVALID", f"{sid}: invalid URL {url!r}: {exc}") from exc
            if kind == "huggingface" and ((parts.hostname or "").lower() != "huggingface.co" or parts.port is not None):
                raise WatchError("WATCHLIST_INVALID", f"{sid}: huggingface source must use https://huggingface.co/...")
        if kind == "page":
            pat = s.get("pattern")
            if not isinstance(pat, str) or not pat:
                raise WatchError("WATCHLIST_INVALID", f"{sid}: a page source needs a pattern with one group")
            try:
                if re.compile(pat).groups != 1:
                    raise WatchError("WATCHLIST_INVALID", f"{sid}: a page source needs a pattern with one group")
            except re.error as exc:
                raise WatchError("WATCHLIST_INVALID", f"{sid}: pattern does not compile: {exc}")
    return sources


def load_state(path: Path) -> dict:
    """Load seen-item state from `path`, returning an empty dict if missing."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise WatchError("WATCH_STATE_UNREADABLE", f"{path}: {exc}",
                         "fix or move the state file; a missing file starts every source as a baseline")
    if not isinstance(data, dict):
        raise WatchError("WATCH_STATE_UNREADABLE", f"{path}: state must be a JSON object")
    for k, v in data.items():
        if not isinstance(k, str) or not isinstance(v, dict):
            raise WatchError("WATCH_STATE_UNREADABLE", f"{path}: state entry {k!r} must be an object")
        if "seen" in v and v["seen"] is not None and not isinstance(v["seen"], list):
            raise WatchError("WATCH_STATE_UNREADABLE", f"{path}: state entry {k!r}.seen must be a list")
    return data


def save_state(path: Path, state: dict) -> None:
    """Atomically write `state` JSON to `path`."""
    path = Path(path)
    tmp = path.with_suffix(path.suffix + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(path)
    except OSError as exc:
        raise WatchError(
            "WATCH_STATE_UNWRITABLE",
            f"cannot write watch state {path}: {exc}",
            "check directory permissions or pass --state / --no-save",
        ) from exc
    finally:
        if tmp.exists():
            try:
                tmp.unlink(missing_ok=True)
            except OSError:
                pass


# ------------------------------------------------------------------ parsers (newest first, as each source lists)

def from_releases(rows: list) -> list[dict]:
    """Parse GitHub releases JSON into normalized watch items, skipping drafts."""
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise WatchError("WATCH_BAD_PAYLOAD", "releases payload must be a list")
    out = []
    for r in rows:
        if not isinstance(r, dict):
            raise WatchError("WATCH_BAD_PAYLOAD", "release entry must be an object")
        tag = r.get("tag_name")
        if r.get("draft") or not isinstance(tag, str) or not tag:
            continue
        body = r.get("body")
        out.append({"key": tag, "title": r.get("name") or tag, "date": r.get("published_at"),
                    "url": r.get("html_url"), "prerelease": bool(r.get("prerelease")),
                    "body": (body if isinstance(body, str) else "")[:BODY_CAP]})
    return out


def from_commits(rows: list) -> list[dict]:
    """Parse GitHub commits JSON into normalized watch items."""
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise WatchError("WATCH_BAD_PAYLOAD", "commits payload must be a list")
    out = []
    for r in rows:
        if not isinstance(r, dict):
            raise WatchError("WATCH_BAD_PAYLOAD", "commit entry must be an object")
        sha = r.get("sha")
        if not isinstance(sha, str) or not sha:
            continue
        commit_obj = r.get("commit") if isinstance(r.get("commit"), dict) else {}
        committer = commit_obj.get("committer") if isinstance(commit_obj.get("committer"), dict) else {}
        raw_msg = commit_obj.get("message")
        message = raw_msg if isinstance(raw_msg, str) else ""
        out.append({"key": sha[:12], "title": (message.splitlines() or [""])[0][:200],
                    "date": committer.get("date"), "url": r.get("html_url"),
                    "body": message[:BODY_CAP]})
    return out


def from_hf_list(rows: list) -> list[dict]:
    """Parse a Hugging Face model listing JSON payload into normalized watch items."""
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise WatchError("WATCH_BAD_PAYLOAD", "huggingface payload must be a list")
    out = []
    for r in rows:
        if not isinstance(r, dict):
            raise WatchError("WATCH_BAD_PAYLOAD", "huggingface entry must be an object")
        mid = r.get("id")
        if not isinstance(mid, str) or not mid:
            continue
        out.append({"key": mid, "title": mid, "date": r.get("lastModified") or r.get("createdAt"),
                    "url": f"https://huggingface.co/{mid}"})
    return out


def _parse_feed_xml(text: str) -> ET.Element:
    """Parse feed XML with expat while forbidding DTD and entity declarations."""
    if not isinstance(text, str):
        raise WatchError("WATCH_BAD_PAYLOAD", "feed payload must be text")
    if len(text) > MAX_FEED_BYTES or len(text.encode("utf-8", errors="replace")) > MAX_FEED_BYTES:
        raise WatchError("WATCH_BAD_PAYLOAD", f"feed payload exceeds {MAX_FEED_BYTES} bytes")
    parser = expat.ParserCreate(None, "}")
    parser.buffer_text = True
    parser.ordered_attributes = True
    builder = ET.TreeBuilder()
    names = {}

    def _fix(name: str) -> str:
        fixed = names.get(name)
        if fixed is None:
            fixed = ("{" + name) if "}" in name else name
            names[name] = fixed
        return fixed

    def _start(tag: str, attrs: list[str]) -> None:
        attrib = {_fix(attrs[i]): attrs[i + 1] for i in range(0, len(attrs), 2)} if attrs else {}
        builder.start(_fix(tag), attrib)

    def _end(tag: str) -> None:
        builder.end(_fix(tag))

    def _forbid(*_args) -> None:
        raise WatchError("WATCH_BAD_PAYLOAD", "XML DTD and entity declarations are not allowed in feeds")

    parser.StartElementHandler = _start
    parser.EndElementHandler = _end
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = _forbid
    parser.EntityDeclHandler = _forbid
    parser.UnparsedEntityDeclHandler = _forbid
    parser.ExternalEntityRefHandler = _forbid
    try:
        parser.Parse(text, True)
    except expat.ExpatError as exc:
        err = ET.ParseError(str(exc))
        err.code = exc.code
        err.position = (exc.lineno, exc.offset)
        raise err from exc
    return builder.close()


def from_feed(text: str) -> list[dict]:
    """Parse an Atom, RSS, or RDF XML feed string into normalized watch items."""
    root = _parse_feed_xml(text)
    items = []
    if root.tag == f"{ATOM}feed":
        for e in root.findall(f"{ATOM}entry"):
            link = next(
                (
                    href
                    for l in e.findall(f"{ATOM}link")
                    if l.get("rel", "alternate") == "alternate"
                    for href in [(l.get("href") or "").strip()]
                    if href
                ),
                None,
            )
            key = (e.findtext(f"{ATOM}id") or "").strip() or (link or "")
            title = (e.findtext(f"{ATOM}title") or "").strip()
            pub = (e.findtext(f"{ATOM}published") or "").strip()
            upd = (e.findtext(f"{ATOM}updated") or "").strip()
            items.append({"key": key, "title": title, "date": pub or upd or None, "url": link})
    elif root.tag in ("rss", "RDF", f"{RDF}RDF"):
        rss_items = list(root.iter("item"))
        if rss_items or root.tag == "rss":
            for e in rss_items:
                link = (e.findtext("link") or "").strip() or None
                guid = (e.findtext("guid") or "").strip()
                title = (e.findtext("title") or "").strip()
                pub = (e.findtext("pubDate") or "").strip() or None
                items.append({"key": guid or link or title, "title": title, "date": pub, "url": link})
        else:
            for e in root.iter(f"{RSS1}item"):
                link = (e.findtext(f"{RSS1}link") or "").strip() or None
                guid = (e.findtext(f"{RSS1}guid") or "").strip()
                title = (e.findtext(f"{RSS1}title") or "").strip()
                dc_date = (e.findtext("{http://purl.org/dc/elements/1.1/}date") or "").strip() or None
                items.append({"key": guid or link or title, "title": title, "date": dc_date, "url": link})
    else:
        raise WatchError("WATCH_BAD_PAYLOAD", f"unexpected feed root tag {root.tag!r}; expected Atom feed, RSS, or RDF")
    return [i for i in items if i["key"]]


def _compile_page_pattern(pattern, url: str) -> re.Pattern:
    if not isinstance(pattern, str) or not pattern:
        raise WatchError(
            "WATCHLIST_INVALID",
            f"page source at {url} needs a non-empty pattern with one capturing group",
            "set 'pattern' to a regex with exactly one capturing group",
        )
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise WatchError(
            "WATCHLIST_INVALID",
            f"page pattern does not compile for {url}: {exc}",
            "fix the regex syntax in the source's 'pattern' field",
        ) from exc
    if compiled.groups != 1:
        raise WatchError(
            "WATCHLIST_INVALID",
            f"page pattern for {url} must have exactly 1 capturing group, got {compiled.groups}",
            "wrap the target version or item in a single (...) capturing group",
        )
    return compiled


def from_page(text: str, pattern: str, url: str) -> list[dict]:
    """Extract unique regex matches from an HTML/text page into watch items."""
    compiled = _compile_page_pattern(pattern, url)
    out, seen = [], set()
    for m in compiled.finditer(text):
        raw_match = m.group(1)
        if raw_match is None:
            continue
        found = " ".join(raw_match.split())
        if found and found not in seen:
            seen.add(found)
            out.append({"key": found, "title": found, "date": None, "url": url})
    if not out:
        raise WatchError(
            "WATCH_BAD_PAYLOAD",
            f"page pattern matched 0 items at {url}",
            "the page layout may have changed or returned an error page; verify the source pattern",
        )
    return out


def fetch_items(source: dict, *, github=None, fetch=None) -> list[dict]:
    """Fetch and parse watch items for a single watchlist `source` entry."""
    github = github or gh_json
    if not isinstance(source, dict):
        raise WatchError("WATCHLIST_INVALID", "watchlist source must be an object")
    kind = source.get("kind")
    url = source.get("url")
    if kind not in KINDS:
        raise WatchError(
            "WATCHLIST_INVALID",
            f"unsupported source kind {kind!r}; must be one of {', '.join(KINDS)}",
            f"use one of: {', '.join(KINDS)}",
        )
    if not isinstance(url, str) or not url.strip():
        raise WatchError("WATCHLIST_INVALID", f"source url must be a non-empty string, got {url!r}")
    if kind == "github-releases":
        repo = _validate_github_url(url)
        return from_releases(github(f"repos/{repo}/releases", "per_page=15"))
    if kind == "github-commits":
        repo = _validate_github_url(url)
        return from_commits(github(f"repos/{repo}/commits", "per_page=30"))
    if kind == "page":
        _compile_page_pattern(source.get("pattern"), url)
    allow_http = source.get("allow_http") is True and kind in ("feed", "page")
    try:
        validate_url(url, allow_http=allow_http, resolve_dns=False)
    except ValueError as exc:
        raise WatchError("WATCH_INVALID_URL", str(exc),
                         "use a public https:// URL (or allow_http for feed/page)") from exc
    if fetch is None:
        max_bytes = {"huggingface": MAX_JSON_BYTES, "feed": MAX_FEED_BYTES, "page": MAX_PAGE_BYTES}.get(kind, MAX_HTTP_BYTES)
        text = http_text(url, allow_http=allow_http, max_bytes=max_bytes)
    else:
        text = fetch(url)
    if kind == "huggingface":
        return from_hf_list(json.loads(text))
    if kind == "feed":
        return from_feed(text)
    if kind == "page":
        return from_page(text, source["pattern"], url)
    raise WatchError("WATCHLIST_INVALID", f"unsupported source kind {kind!r}")


def _parse_iso_datetime(text: str) -> dt.datetime | None:
    s = text.strip()
    if not s:
        return None
    if s.endswith(("Z", "z")):
        s = s[:-1] + "+00:00"
    s = _ISO_TZ_COMPACT_RE.sub(r"\1:\2", s)
    s = _ISO_FRAC_RE.sub(lambda m: "." + m.group(1)[:6].ljust(6, "0"), s)
    try:
        parsed = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def parse_item_date(raw) -> dt.datetime | None:
    """Parse an ISO-8601 or RFC-2822 item timestamp into a UTC-aware datetime, or None."""
    if isinstance(raw, dt.datetime):
        return raw.replace(tzinfo=dt.timezone.utc) if raw.tzinfo is None else raw.astimezone(dt.timezone.utc)
    if isinstance(raw, dt.date):
        return dt.datetime(raw.year, raw.month, raw.day, tzinfo=dt.timezone.utc)
    if not isinstance(raw, str):
        return None
    s = raw.strip()
    if not s:
        return None
    parsed = _parse_iso_datetime(s)
    if parsed is not None:
        return parsed
    try:
        parsed_rfc = email.utils.parsedate_to_datetime(s)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed_rfc is None:
        return None
    if parsed_rfc.tzinfo is None:
        return parsed_rfc.replace(tzinfo=dt.timezone.utc)
    return parsed_rfc.astimezone(dt.timezone.utc)


def _parse_since(since: str | dt.datetime | dt.date | None) -> dt.datetime | None:
    if since is None:
        return None
    hint = "pass a YYYY-MM-DD date or ISO-8601 timestamp (e.g. 2026-10-01 or 2026-10-01T00:00:00Z)"
    if isinstance(since, dt.datetime):
        return since.replace(tzinfo=dt.timezone.utc) if since.tzinfo is None else since.astimezone(dt.timezone.utc)
    if isinstance(since, dt.date):
        return dt.datetime(since.year, since.month, since.day, tzinfo=dt.timezone.utc)
    if not isinstance(since, str):
        raise WatchError("WATCH_SINCE", f"invalid since value {since!r}: expected YYYY-MM-DD or ISO-8601 timestamp", hint)
    s = since.strip()
    if not s or not _SINCE_ISO_RE.match(s):
        raise WatchError("WATCH_SINCE", f"invalid since date {since!r}: expected YYYY-MM-DD or ISO-8601 timestamp", hint)
    parsed = _parse_iso_datetime(s)
    if parsed is None:
        raise WatchError("WATCH_SINCE", f"invalid since date {since!r}: not a valid calendar date or timestamp", hint)
    return parsed


def _resolve_workers(workers: int | None, *, default: int) -> int:
    if workers is None:
        return default
    if isinstance(workers, bool) or not isinstance(workers, int) or workers < 1:
        raise WatchError(
            "WATCH_BAD_WORKERS",
            f"workers must be a positive integer, got {workers!r}",
            "pass workers >= 1 (e.g. workers=4) or omit workers for the default",
        )
    return workers


def _check_one(
    idx: int,
    source: dict,
    prior: object,
    *,
    github=None,
    fetch=None,
    since_dt: dt.datetime | None = None,
) -> tuple[int, dict, list[str] | None]:
    row = {"id": source["id"], "kind": source["kind"], "url": source["url"], "why": source.get("why", ""),
           "latest": None, "latest_prerelease": None, "new": [], "baseline": False, "unknown": None}
    try:
        raw_items = fetch_items(source, github=github, fetch=fetch)
        if source["kind"] == "page" and not raw_items:
            raise WatchError(
                "WATCH_BAD_PAYLOAD",
                f"page pattern matched 0 items at {source['url']}",
                "the page layout may have changed or returned an error page; verify the source pattern",
            )
    except (WatchError, ProbeError) as exc:
        row["unknown"] = f"{type(exc).__name__}: {exc} ({exc.hint})" if exc.hint else f"{type(exc).__name__}: {exc}"
        return idx, row, None
    except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError, subprocess.TimeoutExpired,
            json.JSONDecodeError, UnicodeDecodeError, ET.ParseError, re.error) as exc:
        row["unknown"] = format_network_error(exc)
        return idx, row, None
    items, seen_fetch = [], set()
    for item in raw_items:
        key = item.get("key") if isinstance(item, dict) else None
        if isinstance(key, str) and key and key not in seen_fetch:
            seen_fetch.add(key)
            items.append(item)
    if items:
        # A pre-release is not the latest version: report the newest stable item, and a newer pre-release apart.
        stable = next((i for i in items if not i.get("prerelease")), items[0])
        row["latest"] = {k: stable[k] for k in ("key", "title", "date", "url")}
        if items[0] is not stable and items[0].get("prerelease"):
            row["latest_prerelease"] = {k: items[0][k] for k in ("key", "title", "date", "url")}
    if not isinstance(prior, dict):
        prior = None
    if prior is None:
        seen_keys: list = []
        if since_dt is None:
            row["baseline"] = True
        else:
            row["new"] = [
                i for i in items
                if (item_dt := parse_item_date(i.get("date"))) is not None and item_dt >= since_dt
            ]
    else:
        raw_seen = prior.get("seen") or []
        seen_keys = [k for k in raw_seen if isinstance(k, str)] if isinstance(raw_seen, list) else []
        known = set(seen_keys)
        unseen = [i for i in items if i["key"] not in known]
        if since_dt is None:
            row["new"] = unseen
        else:
            is_page = source.get("kind") == "page"
            row["new"] = [
                i for i in unseen
                if ((item_dt := parse_item_date(i.get("date"))) is not None and item_dt >= since_dt)
                or (item_dt is None and is_page)
            ]
    seen_set = set(seen_keys)
    fresh = [i["key"] for i in items if i["key"] not in seen_set]
    return idx, row, (fresh + seen_keys)[:KEEP]


def check(
    sources: list[dict],
    state: dict,
    *,
    github=None,
    fetch=None,
    only=None,
    now=None,
    workers: int | None = None,
    since: str | dt.datetime | dt.date | None = None,
) -> tuple[dict, dict]:
    """(report, new_state). The state passed in is not changed.

    When `workers` is None, defaults to `1` if `github` or `fetch` seams are provided,
    otherwise `min(4, max(1, len(selected)))`. Concurrent checks preserve input source order
    and merge updated state strictly on the calling thread.

    When `since` is given (`YYYY-MM-DD`, ISO-8601 timestamp, or `date`/`datetime`), stateless
    sources report dated items published on or after `since` instead of baselining to zero new
    items, and stateful sources intersect unseen items with `since` (keeping unseen undated
    `page` matches).
    """
    since_dt = _parse_since(since)
    selected = [s for s in sources if not only or s["id"] in only]
    default_workers = 1 if (github is not None or fetch is not None) else min(4, max(1, len(selected)))
    effective_workers = _resolve_workers(workers, default=default_workers)
    now = now or dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()
    new_state, rows = dict(state), []
    if effective_workers > 1 and len(selected) > 1:
        ordered: list[tuple[dict, list[str] | None]] = [({}, None)] * len(selected)
        with ThreadPoolExecutor(max_workers=effective_workers) as pool:
            futures = [
                pool.submit(_check_one, idx, s, state.get(s["id"]), github=github, fetch=fetch, since_dt=since_dt)
                for idx, s in enumerate(selected)
            ]
            for fut in as_completed(futures):
                idx, row, updated_seen = fut.result()
                ordered[idx] = (row, updated_seen)
    else:
        ordered = [
            _check_one(idx, s, state.get(s["id"]), github=github, fetch=fetch, since_dt=since_dt)[1:]
            for idx, s in enumerate(selected)
        ]
    for s, (row, updated_seen) in zip(selected, ordered):
        rows.append(row)
        if updated_seen is not None:
            new_state[s["id"]] = {"seen": updated_seen, "checked": now}
    report = {"checked": now, "sources": rows,
              "new_total": sum(len(r["new"]) for r in rows),
              "unknown": [r["id"] for r in rows if r["unknown"]]}
    if since_dt is not None:
        report["since"] = since_dt.isoformat()
    return report, new_state
