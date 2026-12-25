"""Atheris fuzzing harness for rnd CPU-only parsers, validators, and query builders.

Exercises (CPU-only, zero network, zero disk writes):
- datapack: `_is_safe_relpath`, `validate`
- frontmatter: `split`, `parse`, `read`
- model: `load_text`, `sections`, `parse_sources`, `parse_claims`, `strip_binding_comments`, `truncate_text`
- numbers: `parse_spec`, `_non_code_ranges`, `_plain_code_spans`
- probe: `kind_of`, `validate_url`, `from_github`, `from_huggingface`, `from_pypi`, `from_npm`
- release: `parse`, `bump`
- store: `fts_query`, `exact_words`, `exact_match`, `exact_snippet`, `search` (in-memory FTS5)
- watch: `from_feed`, `from_releases`, `from_commits`, `from_hf_list`
"""

from __future__ import annotations

import json
import sqlite3
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    import atheris
except ImportError:  # pragma: no cover - native atheris wheel runs on Linux fuzzers
    atheris = None  # type: ignore[assignment]

if atheris is not None:  # pragma: no cover
    with atheris.instrument_imports():
        from mcptoolshop_rnd import datapack, frontmatter, model, numbers, probe, release, store, watch
else:
    from mcptoolshop_rnd import datapack, frontmatter, model, numbers, probe, release, store, watch

_MAX_INPUT_BYTES = 65_536

_FTS_CON = sqlite3.connect(":memory:")
_FTS_CON.row_factory = sqlite3.Row
_FTS_CON.executescript(store.SCHEMA)
_FTS_CON.execute(
    "INSERT INTO entries (id, path, title, date, kind, relevance, status, fields, tags, body, relevance_note, extra) "
    "VALUES ('seed-1', 'entries/2026/seed-1.md', 'CUDA Graphs Seed', '2026-10-07', 'finding', 'act', 'active', "
    "'[\"gpu\"]', '[\"cuda\"]', 'Seed body with NeMo-Relay and Run:ai tokens.', '', '{}')"
)
_FTS_CON.execute(
    "INSERT INTO entries_fts (id, title, tags, body) VALUES "
    "('seed-1', 'CUDA Graphs Seed', 'cuda gpu', 'Seed body with NeMo-Relay and Run:ai tokens.')"
)


def _exercise_markdown_and_numbers(raw_text: str) -> None:
    try:
        frontmatter.split(raw_text)
    except frontmatter.FrontmatterError:
        pass

    try:
        frontmatter.parse(raw_text)
    except frontmatter.FrontmatterError:
        pass

    try:
        frontmatter.read(raw_text)
    except frontmatter.FrontmatterError:
        pass

    model.load_text(raw_text, "entries/2026/2026-10-07-fuzz.md")
    model.sections(raw_text)
    model.parse_sources(raw_text)
    model.parse_claims(raw_text)
    model.strip_binding_comments(raw_text)
    model.truncate_text(raw_text, len(raw_text) % 80)

    try:
        numbers.parse_spec(raw_text)
    except numbers.NumbersError:
        pass
    numbers._plain_code_spans(raw_text)
    numbers._non_code_ranges(raw_text)


def _exercise_probe_and_release(
    raw_text: str,
    decoded: Any,
    *,
    allow_http: bool = True,
    bump_level: str = "nano",
) -> None:
    try:
        probe.kind_of(raw_text)
    except probe.ProbeError:
        pass

    try:
        probe.validate_url(raw_text, allow_http=allow_http, resolve_dns=False)
    except ValueError:
        pass

    probe.from_github(decoded, decoded, decoded)
    probe.from_huggingface(decoded)
    probe.from_pypi(decoded)
    probe.from_npm(decoded)

    try:
        release.parse(raw_text)
        release.bump(raw_text, level=bump_level)
    except release.ReleaseError:
        pass


def _exercise_search_and_watch(
    raw_text: str,
    decoded: Any,
    *,
    raw_fts: bool = False,
    limit: int = 5,
    exact: bool = False,
) -> None:
    store.fts_query(raw_text, raw=raw_fts)
    words = store.exact_words(raw_text)
    store.exact_match(words, raw_text)
    store.exact_snippet(words, raw_text)
    store.search(_FTS_CON, raw_text, limit=limit, exact=exact)

    try:
        watch.from_feed(raw_text)
    except (watch.WatchError, ET.ParseError):
        pass

    try:
        watch.from_releases(decoded)
    except watch.WatchError:
        pass

    try:
        watch.from_commits(decoded)
    except watch.WatchError:
        pass

    try:
        watch.from_hf_list(decoded)
    except watch.WatchError:
        pass


def _exercise_datapack(raw_text: str, decoded: Any, *, hashed: bool = True) -> None:
    datapack._is_safe_relpath(raw_text)
    try:
        datapack.validate(decoded, hashed=hashed)
    except UnicodeEncodeError:
        # json.loads can yield lone surrogates; datapack.canonical encodes UTF-8.
        pass


_BUMP_LEVELS = ("major", "minor", "patch", "micro", "nano")


def TestOneInput(data: bytes) -> None:
    if len(data) > _MAX_INPUT_BYTES:
        return

    sel = zlib.crc32(data) & 0xFF

    errors_mode = "replace" if (sel & 0x01) else "ignore"
    allow_http = bool(sel & 0x02)
    raw_fts = bool(sel & 0x04)
    exact = bool(sel & 0x08)
    hashed = bool(sel & 0x10)
    limit = ((sel >> 4) % 8) + 1
    bump_level = _BUMP_LEVELS[(sel >> 1) % len(_BUMP_LEVELS)]

    raw_text = data.decode("utf-8", errors=errors_mode)

    try:
        decoded = json.loads(raw_text)
    except (json.JSONDecodeError, RecursionError, ValueError):
        decoded = None

    _exercise_markdown_and_numbers(raw_text)
    _exercise_probe_and_release(raw_text, decoded, allow_http=allow_http, bump_level=bump_level)
    _exercise_search_and_watch(raw_text, decoded, raw_fts=raw_fts, limit=limit, exact=exact)
    _exercise_datapack(raw_text, decoded, hashed=hashed)


def main() -> int:  # pragma: no cover
    if atheris is None:
        print(
            "atheris is not installed in this environment; run corpus tests via pytest.",
            file=sys.stderr,
        )
        return 2
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
