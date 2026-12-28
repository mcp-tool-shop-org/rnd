"""Numbers bound to experiment JSON artifacts, sync/check, and unbound-number warnings.

Binding syntax (HTML comment immediately after the literal number):
    84.2%<!-- rnd:experiments/e4b/results/summary.json#accuracy:.1% -->

The literal stays directly in raw Markdown (grep, FTS5 and raw readers see `84.2%`),
GitHub strips the HTML comment, Starlight preserves it invisibly without a broken link,
and `rnd sync` / `rnd check` format the value from experiment JSON artifacts using the Python format spec.
"""

from __future__ import annotations

import json
import re
from pathlib import Path, PurePosixPath

from . import layout, model, questions, release

COMMENT_RE = re.compile(r"<!--\s*rnd:([\s\S]*?)-->")
RESULTS_FILE_RE = re.compile(
    r"^experiments/([a-z0-9][a-z0-9._-]*)/"
    r"(?:results\.json|(?:results|data)/(?:[A-Za-z0-9][A-Za-z0-9._-]*/)*[A-Za-z0-9][A-Za-z0-9._-]*\.json)\Z"
)
LITERAL_BEFORE_RE = re.compile(
    r"((?:(?:(?<=^)|(?<=[\s(\[{:;,=*~|\"']))[+\-\u2212])?(?<![0-9A-Za-z._])"
    r"\d(?:[\d,_]*\d)?(?:\.\d(?:[\d_]*\d)?)?(?:[eE][+\-]?\d+)?%?)\Z"
)
BOUND_PAIR_RE = re.compile(
    r"(?:(?:(?<=^)|(?<=[\s(\[{:;,=*~|\"']))[+\-\u2212])?(?<![0-9A-Za-z._])"
    r"\d(?:[\d,_]*\d)?(?:\.\d(?:[\d_]*\d)?)?(?:[eE][+\-]?\d+)?%?\s*<!--\s*rnd:[\s\S]*?-->"
)
UNBOUND_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_.:/\-])(?:[+\-\u2212])?\d[\d,]*(?:\.\d+)?%?(?!\.[0-9]|,\d|[A-Za-z0-9_:])"
)
NAME_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_.'\u2019-])([A-Za-z][A-Za-z0-9._-]{1,})\s+([1-9]\d*)(?!%|\.\d|,\d|/\d|[A-Za-z0-9_:])"
)
TRAILING_UNIT_RE = re.compile(
    r"^\s*(?:(?:u?s|ms|ns|sec|secs|seconds?|min|mins|minutes?|hr|hrs|hours?|days?|"
    r"[KMGTPE]?i?B|bytes?|bits?|[kMG]?Hz|W|kW|dB|dBFS|LUFS|fps|px|"
    r"(?i:tokens?|tok(?:/s)?|pairs?|records?|phrases?|samples?|examples?|items?|"
    r"prompts?|answers?|sentences?|repeats?|starts?|calls?|requests?|"
    r"models?|variants?|runs?|trials?|tasks?|cases?|pass(?:es)?|layers?|heads?|"
    r"params?|parameters?|experts?|benchmarks?|datasets?|splits?|folds?|seeds?|"
    r"steps?|epochs?|batch(?:es)?|files?|lines?|tests?|checks?|errors?|warnings?|"
    r"bugs?|fix(?:es)?|judges?|raters?|votes?|scores?|points?|wins?|loss(?:es)?|"
    r"ties?|hits?|miss(?:es)?|rounds?|waves?|stages?|ways?|times?|out\s+of))\b|/\s*\d)"
)
PRODUCT_NAME_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("RTX/GTX GPU model (3-4 digits)", re.compile(r"^(?:RTX|GTX)\s+[1-9]\d{2,3}$", re.I)),
    ("CUDA/PTX major version (1-2 digits)", re.compile(r"^(?:CUDA|PTX)\s+[1-9]\d?$", re.I)),
    ("Model family generation (1 digit)", re.compile(r"^(?:Gemma|Llama|Qwen|Claude|GPT|Phi)\s+[1-9]$", re.I)),
)


class NumbersError(Exception):
    def __init__(self, code: str, message: str, hint: str = "", exit_code: int = 1):
        super().__init__(message)
        self.code, self.hint, self.exit_code = code, hint, exit_code


def _read_raw_text(path: Path) -> str:
    with open(path, "r", encoding="utf-8", newline="") as fh:
        return fh.read()


def _plain_code_spans(seg: str) -> list[tuple[int, int]]:
    """Return [start, end) ranges in `seg` outside balanced inline-code backtick spans."""
    out: list[tuple[int, int]] = []
    n = len(seg)
    idx = 0
    chunk_start = 0
    while idx < n:
        tick = seg.find("`", idx)
        if tick == -1:
            break
        idx = tick
        ticks = 1
        while idx + ticks < n and seg[idx + ticks] == "`":
            ticks += 1
        delim = "`" * ticks
        close = seg.find(delim, idx + ticks)
        while close != -1 and close + ticks < n and seg[close + ticks] == "`":
            # Skip longer backtick runs that do not close this inline code span.
            run_end = close + ticks
            while run_end < n and seg[run_end] == "`":
                run_end += 1
            close = seg.find(delim, run_end)
        if close == -1:
            idx += ticks
            continue
        if idx > chunk_start:
            out.append((chunk_start, idx))
        idx = close + ticks
        chunk_start = idx
    if chunk_start < n:
        out.append((chunk_start, n))
    return out


def _strip_inline_code(text: str) -> str:
    return " ".join(text[s:e] for s, e in _plain_code_spans(text))


def _non_code_ranges(text: str) -> list[tuple[int, int]]:
    """Return [start, end) character ranges outside frontmatter, fenced blocks, and inline code spans."""
    lines = text.splitlines(keepends=True)
    n_lines = len(lines)
    offsets = []
    pos = 0
    for line in lines:
        offsets.append(pos)
        pos += len(line)

    i = model._body_start_line(lines)

    plain_spans: list[tuple[int, int]] = []
    cur_start: int | None = None
    fence: tuple[str, int] | None = None
    while i < n_lines:
        line_body = lines[i].rstrip("\r\n")
        if fence is not None:
            if model._is_closing_fence(line_body, *fence):
                fence = None
            i += 1
            continue
        opened = model._opening_fence(line_body)
        if opened is not None:
            if cur_start is not None:
                plain_spans.append((cur_start, offsets[i]))
                cur_start = None
            fence = opened
            i += 1
            continue
        if cur_start is None:
            cur_start = offsets[i]
        i += 1
    if cur_start is not None:
        plain_spans.append((cur_start, len(text)))

    out: list[tuple[int, int]] = []
    for span_start, span_end in plain_spans:
        for chunk_start, chunk_end in _plain_code_spans(text[span_start:span_end]):
            out.append((span_start + chunk_start, span_start + chunk_end))
    return out


def parse_spec(raw_spec: str) -> tuple[str, str, str]:
    """Parse 'experiments/<id>/(results.json|results/<file>.json|data/<file>.json)#<key>:<format>'."""
    spec = raw_spec.strip()
    rel_file, sep, rest = spec.partition("#")
    parts = PurePosixPath(rel_file).parts
    if not sep or not RESULTS_FILE_RE.match(rel_file) or ".." in parts or "staging" in parts:
        raise NumbersError(
            "BAD_BINDING",
            f"invalid binding target {spec!r}",
            "use 'experiments/<id>/results.json#<key>:<format>', "
            "'experiments/<id>/results/<file>.json#<key>:<format>', or "
            "'experiments/<id>/data/<file>.json#<key>:<format>'",
        )
    key, sep2, fmt = rest.rpartition(":")
    if not sep2 or not key.strip() or not fmt or any(ch.isspace() for ch in fmt):
        raise NumbersError(
            "BAD_BINDING",
            f"invalid key/format in binding {spec!r}",
            "end the binding with '#<key>:<format>', e.g. '#accuracy:.1%'",
        )
    return rel_file, key.strip(), fmt


def _resolve_key(data: dict, key: str):
    if key in data:
        return data[key]
    if "." in key:
        cur = data
        for part in key.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            elif isinstance(cur, list) and part.isdigit():
                idx = int(part)
                if 0 <= idx < len(cur):
                    cur = cur[idx]
                else:
                    raise KeyError(key)
            else:
                raise KeyError(key)
        return cur
    raise KeyError(key)


def load_results_file(root: Path, rel_file: str, cache: dict | None = None) -> tuple[dict | None, str | None]:
    """Load and public-guard validate one experiment JSON artifact."""
    if cache is not None and rel_file in cache:
        return cache[rel_file]

    def _finish(result: tuple[dict | None, str | None]) -> tuple[dict | None, str | None]:
        if cache is not None:
            cache[rel_file] = result
        return result

    parts = PurePosixPath(rel_file).parts
    match = RESULTS_FILE_RE.match(rel_file)
    if (
        "\\" in rel_file
        or PurePosixPath(rel_file).is_absolute()
        or Path(rel_file).is_absolute()
        or ".." in parts
        or "staging" in parts
        or not match
    ):
        return _finish((None, f"invalid bound results path {rel_file}"))

    exp_id = match.group(1)
    root_res = Path(root).resolve()
    try:
        path = (root_res / rel_file).resolve()
        exp_root = (root_res / "experiments" / exp_id).resolve()
    except (OSError, RuntimeError) as exc:
        return _finish((None, f"invalid bound results path {rel_file}: {exc}"))

    if not path.is_relative_to(root_res) or not path.is_relative_to(exp_root):
        return _finish((None, f"bound results path {rel_file} escapes experiment or library root"))
    if "staging" in path.relative_to(root_res).parts:
        return _finish((None, f"bound results path {rel_file} points inside staging/"))

    if not path.is_file():
        return _finish((None, f"missing bound results file {rel_file}"))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return _finish((None, f"unreadable {rel_file}: {exc}"))
    if not isinstance(data, dict):
        return _finish((None, f"{rel_file} must be a JSON object"))
    if layout._machine_paths(data):
        return _finish((None, f"{rel_file} holds a machine path; bound JSON artifacts must be public-safe"))
    return _finish((data, None))


def format_bound_value(data: dict, rel_file: str, key: str, fmt: str, md_path: str | None = None) -> str:
    """Resolve `key` inside `data` and format it with `fmt`."""
    try:
        val = _resolve_key(data, key)
    except KeyError:
        prefix = f"{md_path}: " if md_path else ""
        hint = f"add {key!r} to {rel_file} or update the binding" + (f" in {md_path}" if md_path else "")
        raise NumbersError("MISSING_KEY", f"{prefix}{rel_file} has no key {key!r}", hint) from None
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        raise NumbersError(
            "BAD_VALUE",
            f"{rel_file}#{key} must be a number, got {type(val).__name__}",
            f"bind a numeric key from {rel_file} instead of {key!r}",
        )
    try:
        expected = format(val, fmt)
    except (ValueError, TypeError) as exc:
        raise NumbersError(
            "BAD_FORMAT",
            f"invalid format {fmt!r} for {rel_file}#{key}: {exc}",
            "use a Python format spec matching the value type, e.g. '.1%', '.2f', or ',d'",
        ) from None
    m = LITERAL_BEFORE_RE.search(expected)
    if not m or m.group(1) != expected:
        raise NumbersError(
            "BAD_FORMAT",
            f"formatted value {expected!r} from {fmt!r} is not a plain numeric literal",
            "use a format spec that produces a plain number or percentage without extra text, e.g. '.1%', '.2f', or ',d'",
        )
    return expected


def find_bindings(text: str) -> list[dict]:
    """Find every `<!-- rnd:... -->` binding outside code spans, with offsets for its literal."""
    if "<!--" not in text or "rnd:" not in text:
        return []
    items = []
    for seg_start, seg_end in _non_code_ranges(text):
        seg = text[seg_start:seg_end]
        for cm in COMMENT_RE.finditer(seg):
            raw_spec = cm.group(1)
            prefix = seg[:cm.start()]
            lm = LITERAL_BEFORE_RE.search(prefix)
            items.append({
                "raw_spec": raw_spec.strip(),
                "literal": lm.group(1) if lm else None,
                "lit_start": seg_start + lm.start(1) if lm else None,
                "lit_end": seg_start + lm.end(1) if lm else None,
                "comment_start": seg_start + cm.start(),
            })
    return items


def default_bindable_paths(root: Path) -> list[Path]:
    """Entries, instruments, questions, site briefs, and experiment Markdown notes."""
    root = Path(root)
    paths: list[Path] = []
    paths.extend(model.entry_paths(root))
    paths.extend(questions.question_paths(root))
    briefs_dir = root / "site" / "src" / "content" / "docs" / "briefs"
    if briefs_dir.is_dir():
        paths.extend(sorted(briefs_dir.rglob("*.md")))
    exp_dir = root / "experiments"
    if exp_dir.is_dir():
        for p in sorted(exp_dir.rglob("*.md")):
            rel = p.relative_to(exp_dir)
            if "staging" not in rel.parts:
                paths.append(p)
    root_res = root.resolve()
    seen = set()
    unique = []
    for p in paths:
        rp = p.resolve()
        if not rp.is_relative_to(root_res):
            continue
        if rp not in seen:
            seen.add(rp)
            unique.append(p)
    return unique


def _resolve_sync_paths(root: Path, raw_paths: list[str] | None) -> list[Path]:
    root_res = Path(root).resolve()
    if not raw_paths:
        return default_bindable_paths(root_res)
    out: list[Path] = []
    seen = set()
    for raw in raw_paths:
        cand_in = Path(raw)
        if not cand_in.is_absolute():
            lib_cand = (root_res / cand_in).resolve()
            cwd_cand = (Path.cwd() / cand_in).resolve()
            if lib_cand.exists() and lib_cand.is_relative_to(root_res):
                cand = lib_cand
            elif cwd_cand.exists() and cwd_cand.is_relative_to(root_res):
                cand = cwd_cand
            elif cwd_cand.exists():
                cand = cwd_cand
            else:
                cand = lib_cand
        else:
            cand = cand_in.resolve()
        if not cand.exists():
            raise NumbersError("NOT_FOUND", f"no file or folder {raw!r}", "pass paths inside the library", exit_code=2)
        if not cand.is_relative_to(root_res):
            raise NumbersError(
                "OUTSIDE_LIBRARY",
                f"{raw!r} is outside the library",
                "pass paths inside the library (entries/, questions/, briefs/, or experiments/)",
                exit_code=2,
            )
        if cand.is_dir():
            for p in sorted(cand.rglob("*.md")):
                rp = p.resolve()
                if not rp.is_relative_to(root_res):
                    continue
                if rp not in seen:
                    seen.add(rp)
                    out.append(p)
        else:
            if cand not in seen:
                seen.add(cand)
                out.append(cand)
    return out


def sync_files(root: Path, paths: list[str] | None = None, check: bool = False) -> dict:
    """Recompute bound literals from experiment JSON artifacts. If check=True, change nothing."""
    root = Path(root)
    targets = _resolve_sync_paths(root, paths)
    cache: dict = {}
    inst_dir = (root / "instruments").resolve()
    pending_writes: list[tuple[Path, str]] = []
    changed: list[dict] = []
    total_bindings = 0

    for path in targets:
        rel = path.relative_to(root.resolve()).as_posix() if path.is_absolute() else path.as_posix()
        try:
            text = _read_raw_text(path)
        except (OSError, UnicodeDecodeError) as exc:
            raise NumbersError(
                "UNREADABLE",
                f"{rel}: unreadable ({exc})",
                "check file permissions and UTF-8 encoding",
                exit_code=1,
            ) from None
        bindings = find_bindings(text)
        if not bindings:
            continue
        replacements: list[tuple[int, int, str, str]] = []
        for b in bindings:
            total_bindings += 1
            if b["literal"] is None:
                raise NumbersError("BAD_BINDING", f"{rel}: bound comment has no number directly before it",
                                   "place the literal right before <!-- rnd:... -->, e.g. 84.2%<!-- rnd:... -->")
            rel_file = key = ""
            try:
                rel_file, key, fmt = parse_spec(b["raw_spec"])
                data, err = load_results_file(root, rel_file, cache)
                if err:
                    raise NumbersError(
                        "BAD_RESULTS",
                        err,
                        f"create or fix {rel_file} as valid public-safe JSON",
                    )
                expected = format_bound_value(data, rel_file, key, fmt, md_path=rel)
            except NumbersError as exc:
                msg = str(exc) if str(exc).startswith(f"{rel}: ") else f"{rel}: {exc}"
                raise NumbersError(exc.code, msg, exc.hint, exc.exit_code) from None
            if b["literal"] != expected:
                changed.append({
                    "path": rel,
                    "results_file": rel_file,
                    "key": key,
                    "was": b["literal"],
                    "now": expected,
                })
                replacements.append((b["lit_start"], b["lit_end"], b["literal"], expected))
        if replacements and not check:
            if path.resolve().is_relative_to(inst_dir):
                raise NumbersError(
                    "INSTRUMENTS_PROTECTED",
                    f"refusing to modify instrument file {rel}",
                    "instrument files are edited only by the R&D seat in a reviewed diff",
                    exit_code=2,
                )
            new_text = text
            for start, end, was_lit, expected in sorted(replacements, reverse=True):
                if new_text[start:end] != was_lit:
                    raise NumbersError(
                        "SYNC_MISMATCH",
                        f"{rel}: expected {was_lit!r} at bound offset before write",
                        "check for overlapping or malformed <!-- rnd:... --> bindings in this file",
                    )
                new_text = new_text[:start] + expected + new_text[end:]
            pending_writes.append((path, new_text))

    if not check and pending_writes:
        release._atomic_write_many([(path, body.encode("utf-8")) for path, body in pending_writes])

    return {
        "checked_files": len(targets),
        "bindings": total_bindings,
        "changed": changed,
        "ok": not changed if check else True,
    }


def _experiment_patterns(root: Path) -> list[tuple[str, re.Pattern]]:
    exp_base = Path(root) / "experiments"
    if not exp_base.is_dir():
        return []
    out = []
    for d in sorted(exp_base.iterdir()):
        if not d.is_dir():
            continue
        name = d.name
        if name == "charts":
            pat = re.compile(r"(?<![A-Za-z0-9._-])experiments/charts(?![A-Za-z0-9._-])")
        else:
            pat = re.compile(r"(?:experiments/)?(?<![A-Za-z0-9._-])" + re.escape(name) + r"(?![A-Za-z0-9._-])")
        out.append((name, pat))
    return out


def _strip_name_numbers(cleaned: str, title: str = "", tags: tuple[str, ...] | list[str] = ()) -> str:
    """Drop plain-integer tokens paired with a name in the entry's title/tags or matching PRODUCT_NAME_PATTERNS."""
    context_norm = re.sub(r"[-_/]+", " ", " ".join([title or "", *(tags or ())]).lower())

    def repl(m: re.Match) -> str:
        word, num = m.group(1), m.group(2)
        if TRAILING_UNIT_RE.match(cleaned[m.end():]):
            return m.group(0)
        pair = f"{word} {num}"
        pair_norm = re.sub(r"[-_/]+", " ", pair.lower())
        if context_norm and re.search(r"(?<![A-Za-z0-9])" + re.escape(pair_norm) + r"(?![A-Za-z0-9])", context_norm):
            return word + " "
        if any(pat.match(pair) for _, pat in PRODUCT_NAME_PATTERNS):
            return word + " "
        return m.group(0)

    return NAME_NUM_RE.sub(repl, cleaned)


def _unbound_numbers(text: str, title: str = "", tags: tuple[str, ...] | list[str] = ()) -> list[str]:
    cleaned = BOUND_PAIR_RE.sub(" ", text)
    cleaned = re.sub(r"<!--[\s\S]*?-->", " ", cleaned)
    cleaned = _strip_inline_code(cleaned)
    cleaned = re.sub(r"\]\([^)]+\)", "]()", cleaned)
    cleaned = re.sub(r"\[\[[^\]]+\]\]", " ", cleaned)
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", cleaned)
    cleaned = re.sub(r"\bv\d+(?:\.\d+)+\b", " ", cleaned)
    cleaned = _strip_name_numbers(cleaned, title=title, tags=tags)
    return UNBOUND_NUM_RE.findall(cleaned)


def check_all(root: Path, entries: list[model.Entry] | None = None) -> list[model.Problem]:
    """Validate experiment JSON artifacts, bound numbers, and unbound numbers in experiment-backed claims."""
    root = Path(root)
    problems: list[model.Problem] = []
    cache: dict = {}

    exp_base = root / "experiments"
    if exp_base.is_dir():
        for res_path in sorted(exp_base.glob("*/results.json")):
            rel_file = res_path.relative_to(root).as_posix()
            _, err = load_results_file(root, rel_file, cache)
            if err:
                problems.append(model.Problem("error", rel_file, err))

    for path in default_bindable_paths(root):
        rel = path.relative_to(root).as_posix()
        try:
            text = _read_raw_text(path)
        except (OSError, UnicodeDecodeError) as exc:
            if not rel.startswith(("entries/", "instruments/", "questions/")):
                problems.append(model.Problem("error", rel, f"unreadable: {exc}"))
            continue
        for b in find_bindings(text):
            if b["literal"] is None:
                problems.append(model.Problem("error", rel, "bound comment has no numeric literal directly before it"))
                continue
            rel_file = key = ""
            try:
                rel_file, key, fmt = parse_spec(b["raw_spec"])
            except NumbersError as exc:
                msg = f"{exc} ({exc.hint})" if exc.hint else str(exc)
                problems.append(model.Problem("error", rel, msg))
                continue
            data, err = load_results_file(root, rel_file, cache)
            if err:
                problems.append(model.Problem("error", rel, err))
                continue
            try:
                expected = format_bound_value(data, rel_file, key, fmt, md_path=rel)
            except NumbersError as exc:
                err_msg = str(exc)
                if err_msg.startswith(f"{rel}: "):
                    err_msg = err_msg[len(rel) + 2:]
                msg = f"{err_msg} ({exc.hint})" if exc.hint else err_msg
                problems.append(model.Problem("error", rel, msg))
                continue
            if b["literal"] != expected:
                problems.append(model.Problem(
                    "error", rel,
                    f"bound number {b['literal']} differs from {rel_file}#{key} ({expected}); run `rnd sync`"))

    if entries is None:
        entries, _ = model.load_all(root)
    exp_patterns = _experiment_patterns(root)
    if exp_patterns:
        for e in entries:
            for c in e.claims:
                if c["confidence"] != "verified" or not c["via"]:
                    continue
                matched = [name for name, pat in exp_patterns if pat.search(c["via"])]
                if not matched:
                    continue
                nums = _unbound_numbers(c["text"], title=e.title, tags=e.tags)
                if nums:
                    preview = model.truncate_text(re.sub(r"<!--[\s\S]*?-->", "", c["text"]).strip(), 60)
                    problems.append(model.Problem(
                        "warning", e.path,
                        f"[verified] claim via experiment {matched[0]!r} has unbound number(s) "
                        f"({', '.join(nums[:3])}): {preview!r} — bind via "
                        f"<!-- rnd:experiments/<id>/results/<file>.json#<key>:<fmt> -->, "
                        f"<!-- rnd:experiments/<id>/data/<file>.json#<key>:<fmt> -->, or "
                        f"<!-- rnd:experiments/<id>/results.json#<key>:<fmt> -->"))
    return problems
