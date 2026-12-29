"""Library layout rules: what may sit in the public clone, and each experiment's record.

Three rules, all run by `rnd check`:

- **Size.** A file under experiments/ may be at most FILE_LIMIT bytes, and an experiment folder at most
  EXPERIMENT_LIMIT in total. Files and folders that were larger when the rule began are listed in the baseline
  (docs/layout.json) and may not grow past their recorded size; the list may shrink, and growing it is a reviewed
  change. Bulk data goes to a data pack (built from a gitignored staging/ folder), raw run output to rnd-data.
- **Private files.** No file in the library may carry the private tag, have a private-looking name, or, where an
  rnd-data checkout is present, match a SHA-256 in its private manifest. Published files whose names only look
  private (a completed blind pass) are on the baseline's reviewed allow-list.
- **The experiment record.** Every experiment folder has an experiment.json (schema rnd-experiment/v1), except the
  folders the baseline lists as made before the rule.
"""

import codecs
import fnmatch
import hashlib
import json
import math
import os
import re
import subprocess
from datetime import date
from pathlib import Path, PurePosixPath

FILE_LIMIT = 256 * 1024
EXPERIMENT_LIMIT = 2 * 1024 * 1024
BASELINE = "docs/layout.json"
BASELINE_SCHEMA = "rnd-layout/v1"
# Built in two parts so this file does not itself carry the tag.
PRIVATE_TAG = "T5-PRIVATE-" + "DO-NOT-PUBLISH"
PRIVATE_NAMES = ("*blind*", "*sealed*", "*gold[-_]key*", "*item[-_]text*", "*itemtext*", "*review[-_]items*")
TAG_SCAN_LIMIT = 8 * 1024 * 1024  # files larger than this skip CRLF normalization, while private-tag scanning still streams
SCAN_CHUNK_BYTES = 65536
# The exact private match skips files shorter than this: an empty file, `[]` or `{}` hashes the same everywhere, so
# a match says nothing about where it came from (measured 2026-10-19: 3 such false hits, all 0 or 2 bytes).
MIN_PRIVATE_MATCH_BYTES = 16
SHA256_HEX_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{64}(?![0-9a-fA-F])")


class LayoutError(RuntimeError):
    """Raised when library file discovery fails inside a git repository."""

SCHEMA = "rnd-experiment/v1"
STATUSES = ("designing", "running", "parked", "closed")
# The run vocabulary is shared with the Publisher's outcome.json and lives in one file both sides read.
VOCABULARY = json.loads((Path(__file__).parent / "run_vocabulary.json").read_text(encoding="utf-8"))
COST_UNITS = tuple(VOCABULARY["cost_units"])
VENUES = tuple(VOCABULARY["venues"])
OUTCOMES = tuple(VOCABULARY["outcomes"])
COST_BASES = tuple(VOCABULARY["cost_bases"])
# A cost basis that fits only some venues (per_call: a cloud API billed per call). Absent in older vocabularies.
BASIS_VENUES = {k: tuple(v) for k, v in VOCABULARY.get("basis_venues", {}).items()}
WHY_NOT_NEEDED = tuple(VOCABULARY["why_required_unless"])
ZERO_COST = tuple(VOCABULARY["zero_cost"])
# Older words the recorder maps to a current outcome; a record always holds the current word.
ALIASES = dict(VOCABULARY["aliases"])
TOP_KEYS = {"schema", "name", "status", "design", "template", "budgets", "licences", "runs"}
# excludes: runs of the experiment that fall outside this cap (e.g. made before the budget began), with the reason.
# reconciled: groups of runs that overlapped and share one measured total (a provider balance), with the reason. The
# ledger counts the measured total for the group instead of adding the runs' own estimates, which overcount.
BUDGET_KEYS = {"cost_unit", "cap", "set_by", "excludes", "excludes_why", "reconciled", "phases"}
PHASE_KEYS = {"name", "cap", "set_by", "from"}  # plus an optional "closed"
RECONCILED_KEYS = {"runs", "measured", "why"}
RUN_KEYS = {"id", "venue", "hardware", "date", "cost", "cost_unit", "cost_basis", "cap", "projected_cost", "outcome",
            "why", "raw_manifest_id", "pins"}
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# A home directory in any OS's form: Windows (a drive, then Users, then the account, with either slash), Git Bash and
# WSL mounts of the same, macOS (Users at the root) and Linux or WSL (home at the root), as the tests spell out. Written
# out here, those forms would trip the studio's own identity scan. Needle-free: it names no account, so it can run in public
# CI. The studio's identity scan has the needles; this is the floor under it (rnd-data, 2026-10-20: four public logs
# carried a /home/<account> path the scan's Windows-only patterns missed).
HOME_PATH_RE = re.compile(
    r"(?i)(?:[a-z]:[\\/]+users[\\/]+[^\\/\s\"'*<>|]+|(?:/mnt)?/[a-z]/users/[^/\s\"']+|(?<![\w.])/users/[^/\s\"']+"
    r"|(?<![\w.])/home/[^/\s\"']+)")
# Content markers the public tree must never carry, whatever the rules files say (they're checked against this list).
# CALL_CHECKPOINT lines hold gzip+base64 call-journal checkpoints: drafts in an encoding no scan reads.
CONTENT_MARKERS = ("CALL_CHECKPOINT",)
# A machine path: a drive letter (C:/, E:\), a Git Bash or WSL drive mount (/c/, /mnt/c/), a UNC share, or a home
# directory. Pod and VM paths (/root/, /content/, /workspace/) carry no identity and are allowed. A share's name is word
# characters, dots, dollars and hyphens, so an escaped backslash in code, such as jq's "\\(.sha256)", isn't one.
MACHINE_PATH_RE = re.compile(
    r"(?i)(?:^|[\s\"'(=])(?:[a-z]:[\\/]|(?:/mnt)?/[a-z]/|\\\\[\w.$-]+\\|/home/|/users/|~[\\/])")


def has_home_path(text: str) -> bool:
    """Return True if `text` matches HOME_PATH_RE, using a fast literal prefilter."""
    folded = text.casefold()
    return ("users" in folded or "home" in folded) and bool(HOME_PATH_RE.search(text))


def has_machine_path(text: str) -> bool:
    """Return True if `text` matches MACHINE_PATH_RE, using a fast literal prefilter."""
    return (":" in text or "/" in text or "\\" in text or "~" in text) and bool(MACHINE_PATH_RE.search(text))


def _walk_library_files(root: Path) -> list[str]:
    def _keep(p: str) -> bool:
        return p != "rnd.db" and not p.endswith((".db.tmp", ".misses.jsonl"))

    found = []
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in (".git", "staging", "node_modules", ".venv", "__pycache__")]
        for n in names:
            rel = (Path(d) / n).relative_to(root).as_posix()
            if _keep(rel):
                found.append(rel)
    return sorted(found)


def library_files(root: Path) -> list[str]:
    """Every file git would commit (tracked, or untracked and not ignored), as POSIX paths relative to root.

    Without git (no .git repo or git not installed), every file is walked, skipping .git and staging/ folders.
    Errors or timeouts from `git ls-files` inside a git repository raise LayoutError instead of bypassing .gitignore."""
    def _keep(p: str) -> bool:
        return p != "rnd.db" and not p.endswith((".db.tmp", ".misses.jsonl"))

    root_path = Path(root)
    has_git_marker = (root_path / ".git").exists()
    try:
        out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                             capture_output=True, check=True, timeout=60).stdout
        files = sorted({p for p in out.decode("utf-8", "surrogateescape").split("\0") if p})
        return [p for p in files if _keep(p) and (root_path / p).is_file()]
    except FileNotFoundError:
        return _walk_library_files(root_path)
    except subprocess.TimeoutExpired as exc:
        raise LayoutError(f"git ls-files timed out after {exc.timeout}s") from exc
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        if has_git_marker:
            stderr_msg = (
                (exc.stderr or b"").decode("utf-8", "replace").strip()
                if isinstance(exc, subprocess.CalledProcessError)
                else ""
            )
            raise LayoutError(f"git ls-files failed: {stderr_msg or exc}") from exc
        if isinstance(exc, subprocess.CalledProcessError):
            stderr_msg = (exc.stderr or b"").decode("utf-8", "replace").strip()
            if "not a git repository" not in stderr_msg.lower() and any(
                (p / ".git").exists() for p in root_path.resolve().parents
            ):
                raise LayoutError(f"git ls-files failed: {stderr_msg or exc}") from exc
        return _walk_library_files(root_path)


def _scan_file(
    path: Path,
    *,
    check_tag: bool = False,
    tag: bytes = b"",
    compute_hash: bool = False,
    private_hashes: set[str] | frozenset[str] | None = None,
) -> tuple[int, bool, str | None, list[int]]:
    """Read `path` in bounded chunks, returning (crlf_normalized_size, has_tag, sha256_or_None, hash_lines)."""
    n = path.stat().st_size
    scan_text = bool(private_hashes)
    if n > TAG_SCAN_LIMIT and not (check_tag and tag) and not compute_hash and not scan_text:
        return n, False, None, []
    h = hashlib.sha256() if (compute_hash and n >= MIN_PRIVATE_MATCH_BYTES) else None
    crlf = 0
    prev_cr = False
    has_tag = False
    tail = b""
    keep_tail = max(len(tag) - 1, 0)
    total = 0
    decoder = codecs.getincrementaldecoder("utf-8")(errors="strict") if scan_text else None
    line_buf = ""
    line_no = 0
    hash_lines: list[int] = []
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(SCAN_CHUNK_BYTES), b""):
            total += len(chunk)
            if h is not None:
                h.update(chunk)
            if total <= TAG_SCAN_LIMIT:
                crlf += chunk.count(b"\r\n")
                if prev_cr and chunk.startswith(b"\n"):
                    crlf += 1
                prev_cr = chunk.endswith(b"\r")
            if check_tag and not has_tag and tag:
                window = tail + chunk
                if tag in window:
                    has_tag = True
                elif keep_tail:
                    tail = window[-keep_tail:]
            if decoder is not None:
                try:
                    decoded = decoder.decode(chunk, final=False)
                except UnicodeDecodeError:
                    decoder = None
                    line_buf = ""
                    hash_lines = []
                else:
                    if decoded:
                        line_buf += decoded
                        if "\n" in line_buf:
                            parts = line_buf.split("\n")
                            line_buf = parts.pop()
                            for raw_line in parts:
                                line_no += 1
                                line = raw_line.rstrip("\r")
                                if any(m.group(0) in private_hashes for m in SHA256_HEX_RE.finditer(line)):
                                    hash_lines.append(line_no)
    if decoder is not None:
        try:
            final_text = decoder.decode(b"", final=True)
        except UnicodeDecodeError:
            hash_lines = []
        else:
            line_buf += final_text
            if line_buf:
                line_no += 1
                line = line_buf.rstrip("\r")
                if any(m.group(0) in private_hashes for m in SHA256_HEX_RE.finditer(line)):
                    hash_lines.append(line_no)
    if total > TAG_SCAN_LIMIT:
        return total, has_tag, (h.hexdigest() if h is not None else None), hash_lines
    return total - crlf, has_tag, (h.hexdigest() if h is not None else None), hash_lines


def size_of(path: Path) -> int:
    """A file's size with each CRLF counted as one byte, so a Windows checkout (CRLF) and a Linux one (LF) measure
    the same; files over the scan limit are bulk anyway and are measured as they stand."""
    return _scan_file(path)[0]


def experiment_of(path: str) -> str | None:
    parts = path.split("/")
    return parts[1] if len(parts) > 2 and parts[0] == "experiments" else None


def load_baseline(root: Path) -> tuple[dict, list[str]]:
    p = root / BASELINE
    empty = {"files": {}, "experiments": {}, "no_record": [], "private_allow": {}}
    if not p.exists():
        return empty, []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return empty, [f"not valid JSON ({exc})"]
    problems = []
    if not isinstance(data, dict) or data.get("schema") != BASELINE_SCHEMA:
        return empty, [f"schema must be {BASELINE_SCHEMA!r}"]
    for key, kind in (("files", dict), ("experiments", dict), ("no_record", list), ("private_allow", dict)):
        if not isinstance(data.get(key), kind):
            problems.append(f"{key!r} must be a {kind.__name__}")
            data[key] = kind()
    for key in ("files", "experiments"):
        clean = {}
        for name, val in data[key].items():
            if not isinstance(val, int) or isinstance(val, bool) or val < 0:
                problems.append(f"{key} {name!r} must be a non-negative integer")
            else:
                clean[name] = val
        data[key] = clean
    clean_no_record = []
    for idx, exp_name in enumerate(data["no_record"]):
        if not isinstance(exp_name, str) or not exp_name:
            problems.append(f"no_record[{idx}] must be a non-empty string")
        else:
            clean_no_record.append(exp_name)
    data["no_record"] = clean_no_record
    clean_allow = {}
    for path, why in data["private_allow"].items():
        if not isinstance(why, str):
            problems.append(f"private_allow {path!r} must be a string reason")
        elif not why.strip():
            problems.append(f"private_allow {path!r} needs a reason")
            clean_allow[path] = why
        else:
            clean_allow[path] = why
    data["private_allow"] = clean_allow
    return data, problems


def baseline(root: Path, files: list[str] | None = None) -> dict:
    """The baseline as the library stands: every oversize file and folder, every folder without a record, and every
    file whose name looks private (each needs a reason added by hand before it passes)."""
    files = library_files(root) if files is None else files
    sizes = {}
    for p in files:
        try:
            sizes[p] = size_of(root / p)
        except OSError as exc:
            raise LayoutError(f"could not read {p}: {exc}") from exc
    big_files, per_exp = {}, {}
    for p, n in sizes.items():
        exp = experiment_of(p)
        if exp is None:
            continue
        per_exp[exp] = per_exp.get(exp, 0) + n
        if n > FILE_LIMIT:
            big_files[p] = n
    exps = sorted({experiment_of(p) for p in files if experiment_of(p)})
    return {
        "schema": BASELINE_SCHEMA,
        "made": date.today().isoformat(),
        "limits": {"file_bytes": FILE_LIMIT, "experiment_bytes": EXPERIMENT_LIMIT},
        "files": dict(sorted(big_files.items())),
        "experiments": {e: n for e, n in sorted(per_exp.items()) if n > EXPERIMENT_LIMIT},
        "no_record": [e for e in exps if f"experiments/{e}/experiment.json" not in sizes],
        "private_allow": {p: "" for p in files if private_name(p)},
    }


def private_name(path: str) -> bool:
    name = path.rsplit("/", 1)[-1].lower()
    return any(fnmatch.fnmatchcase(name, g) for g in PRIVATE_NAMES)


def private_root(root: Path) -> Path:
    """The private companion's checkout: $RND_DATA_PRIVATE, else ../rnd-data-private beside the library."""
    return Path(os.environ["RND_DATA_PRIVATE"]) if os.environ.get("RND_DATA_PRIVATE") else Path(root).resolve().parent / "rnd-data-private"


def private_hashes_from_manifest(data: dict) -> set[str]:
    """Extract non-trivial SHA-256 and source_sha256 digests (bytes >= MIN_PRIVATE_MATCH_BYTES) from a private manifest."""
    if not isinstance(data, dict) or not isinstance(data["files"], list):
        raise TypeError("manifest must contain a 'files' list")
    hashes: set[str] = set()
    for f in data["files"]:
        size = f.get("bytes")
        if isinstance(size, int) and not isinstance(size, bool) and size < MIN_PRIVATE_MATCH_BYTES:
            continue
        for h in (f["sha256"], f.get("source_sha256")):
            if isinstance(h, str) and h:
                hashes.add(h)
    return hashes


def private_manifest(root: Path, *, require_private: bool = False) -> tuple[set[str], str | None]:
    """SHA-256s from rnd-data-private's manifest, when a checkout is present. A tagged file's source_sha256 (the
    original's hash) is included, since a leak of the untagged original would match it. Entries smaller than
    MIN_PRIVATE_MATCH_BYTES are ignored so trivial files such as `{}` do not cause false positives."""
    p = private_root(root) / "manifest.json"
    if not p.exists():
        if require_private:
            return set(), f"rnd-data-private's manifest missing ({p}); the exact private check did not run"
        return set(), None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return private_hashes_from_manifest(data), None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, AttributeError) as exc:
        return set(), f"rnd-data-private's manifest unreadable ({type(exc).__name__}); the exact private check did not run"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check(root: Path, files: list[str] | None = None, registry_ids: set[str] | None = None,
          *, require_private: bool = False) -> list[tuple[str, str, str]]:
    """Every layout problem as (level, where, message)."""
    if files is None:
        try:
            files = library_files(root)
        except LayoutError as exc:
            return [("error", "git", str(exc))]
    base, base_problems = load_baseline(root)
    out = [("error", BASELINE, m) for m in base_problems]
    hashes, manifest_problem = private_manifest(root, require_private=require_private)
    if manifest_problem:
        out.append(("error", "rnd-data", manifest_problem))
    tag = PRIVATE_TAG.encode()
    sizes = {}
    unreadable = set()
    private_flags = {}

    for p in files:
        why = base["private_allow"].get(p)
        allowed = isinstance(why, str) and bool(why.strip())
        priv_name = False if allowed else private_name(p)
        need_scan = not allowed and not priv_name
        try:
            norm_size, has_tag, digest, hash_lines = _scan_file(
                root / p,
                check_tag=need_scan,
                tag=tag,
                compute_hash=need_scan and bool(hashes),
                private_hashes=hashes if need_scan and hashes else None,
            )
        except OSError as exc:
            unreadable.add(p)
            out.append(("error", p, f"could not read file ({exc})"))
            continue
        sizes[p] = norm_size
        private_flags[p] = (allowed, priv_name, has_tag, digest, hash_lines)

    # Size.
    per_exp = {}
    for p, n in sizes.items():
        exp = experiment_of(p)
        if exp is None:
            continue
        per_exp[exp] = per_exp.get(exp, 0) + n
        if n > FILE_LIMIT:
            allowed = base["files"].get(p)
            if allowed is None:
                out.append(("error", p, f"{n:,} bytes is over the {FILE_LIMIT // 1024} KB limit for a file in "
                                        "experiments/; put bulk data in a data pack (build it from staging/) or raw "
                                        "output in rnd-data"))
            elif n > allowed:
                out.append(("error", p, f"grew from {allowed:,} to {n:,} bytes; a grandfathered file may not grow"))
    for exp, n in sorted(per_exp.items()):
        if n > EXPERIMENT_LIMIT:
            allowed = base["experiments"].get(exp)
            if allowed is None:
                out.append(("error", f"experiments/{exp}", f"{n:,} bytes is over the "
                                                           f"{EXPERIMENT_LIMIT // (1024 * 1024)} MB limit for an experiment"))
            elif n > allowed:
                out.append(("error", f"experiments/{exp}", f"grew from {allowed:,} to {n:,} bytes; a grandfathered "
                                                           "experiment may not grow"))
    for p in base["files"]:
        if p not in sizes and p not in unreadable:
            out.append(("warning", BASELINE, f"{p} is gone; drop it from the baseline"))

    # Private files.
    for p in files:
        if p in unreadable:
            continue
        allowed, priv_name, has_tag, digest, hash_lines = private_flags[p]
        if allowed:
            continue
        if priv_name:
            out.append(("error", p, "the name looks private (blind, sealed, gold key, item text, review items); "
                                    "private files live in rnd-data-private, or list a published one in the "
                                    "baseline's private_allow with a reason"))
            continue
        if has_tag:
            out.append(("error", p, "carries the private tag; private files live in rnd-data-private"))
            continue
        if hashes and sizes[p] >= MIN_PRIVATE_MATCH_BYTES and digest in hashes:
            out.append(("error", p, "matches a file in rnd-data-private's manifest"))
        for line_no in hash_lines:
            out.append(("error", f"{p}:{line_no}", "contains a SHA-256 hash from rnd-data-private's manifest"))

    # Experiment records.
    exps = sorted({experiment_of(p) for p in files if experiment_of(p)})
    for exp in exps:
        rec = f"experiments/{exp}/experiment.json"
        if rec in sizes:
            out += [("error", rec, m) for m in validate_record(root, exp, registry_ids)]
        elif rec not in unreadable and exp not in base["no_record"]:
            out.append(("error", f"experiments/{exp}", "no experiment.json; `rnd new-experiment` makes one"))
    for exp in base["no_record"]:
        if f"experiments/{exp}/experiment.json" in sizes:
            out.append(("warning", BASELINE, f"{exp} now has experiment.json; drop it from no_record"))
    return out


def _machine_paths(value, where=""):
    if isinstance(value, str):
        return [where] if has_machine_path(value) else []
    if isinstance(value, dict):
        return [w for k, v in value.items() for w in _machine_paths(v, f"{where}.{k}" if where else k)]
    if isinstance(value, list):
        return [w for i, v in enumerate(value) for w in _machine_paths(v, f"{where}[{i}]")]
    return []


def _number(v):
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    if isinstance(v, float):
        return math.isfinite(v)
    return False


def _resolve_contained_file(base: Path, rel: str) -> Path | None:
    """Return resolved path when `rel` stays inside `base` and names an existing file, else None."""
    if not isinstance(rel, str) or not rel:
        return None
    if rel.startswith(("/", "\\")) or os.path.splitdrive(rel)[0] or Path(rel).is_absolute():
        return None
    if ".." in PurePosixPath(rel.replace("\\", "/")).parts:
        return None
    base_res = base.resolve()
    target = (base_res / rel).resolve()
    if target == base_res or not target.is_relative_to(base_res) or not target.is_file():
        return None
    return target


def _is_valid_template_name(root: Path, template) -> bool:
    if not isinstance(template, str) or not template:
        return False
    if "/" in template or "\\" in template or template in (".", "..") or os.path.splitdrive(template)[0]:
        return False
    handbook = Path(root) / "site" / "src" / "content" / "docs" / "handbook"
    if not handbook.is_dir():
        return True
    return _resolve_contained_file(handbook, f"{template}.md") is not None


def _valid_date(val) -> bool:
    if not isinstance(val, str) or not DATE_RE.match(val):
        return False
    try:
        date.fromisoformat(val)
    except ValueError:
        return False
    return True


def validate_record(root: Path, exp: str, registry_ids: set[str] | None = None) -> list[str]:
    """Problems in experiments/<exp>/experiment.json."""
    try:
        data = json.loads((root / "experiments" / exp / "experiment.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"not valid JSON ({exc})"]
    return validate_data(root, exp, data, registry_ids)


def validate_data(root: Path, exp: str, data, registry_ids: set[str] | None = None) -> list[str]:
    """Problems in an experiment record held in memory (what `rnd runs record` checks before it writes)."""
    if not isinstance(data, dict):
        return ["must be a JSON object"]
    p = []
    unknown = sorted(set(data) - TOP_KEYS)
    if unknown:
        p.append(f"unknown keys: {', '.join(unknown)}")
    if data.get("schema") != SCHEMA:
        p.append(f"schema must be {SCHEMA!r}")
    if data.get("name") != exp:
        p.append(f"name must be the folder name, {exp!r}")
    if data.get("status") not in STATUSES:
        p.append(f"status must be one of {', '.join(STATUSES)}")
    design = data.get("design")
    if _resolve_contained_file(Path(root) / "experiments" / exp, design) is None:
        p.append("design must name a file in the experiment folder")
    template = data.get("template")
    if template is not None:
        if not _is_valid_template_name(Path(root), template):
            p.append("template must name a handbook page (site/src/content/docs/handbook/<template>.md), or be null")

    budgets = data.get("budgets", [])
    units = set()
    if not isinstance(budgets, list):
        p.append("budgets must be a list")
        budgets = []
    for i, b in enumerate(budgets):
        if not isinstance(b, dict):
            p.append(f"budgets[{i}] must be an object")
            continue
        extra = sorted(set(b) - BUDGET_KEYS)
        if extra:
            p.append(f"budgets[{i}]: unknown keys {', '.join(extra)} (spending is computed from runs, never typed)")
        if b.get("cost_unit") not in COST_UNITS:
            p.append(f"budgets[{i}].cost_unit must be one of {', '.join(COST_UNITS)}")
        elif b["cost_unit"] in units:
            p.append(f"budgets[{i}]: a second budget in {b['cost_unit']}; keep one per unit")
        else:
            units.add(b["cost_unit"])
        if not _number(b.get("cap")) or b["cap"] <= 0:
            p.append(f"budgets[{i}].cap must be a positive number")
        if not isinstance(b.get("set_by"), str) or not b["set_by"].strip():
            p.append(f"budgets[{i}].set_by must say who set the cap")
        if "excludes" in b:
            if not isinstance(b["excludes"], list) or not all(isinstance(x, str) and x for x in b["excludes"]):
                p.append(f"budgets[{i}].excludes must be a list of run ids")
            elif not (isinstance(b.get("excludes_why"), str) and b["excludes_why"].strip()):
                p.append(f"budgets[{i}].excludes needs an excludes_why: which runs fall outside the cap, and why")
        elif "excludes_why" in b:
            p.append(f"budgets[{i}].excludes_why without excludes")
        if "reconciled" in b:
            groups = b["reconciled"]
            if not isinstance(groups, list):
                p.append(f"budgets[{i}].reconciled must be a list of groups")
                groups = []
            for j, g in enumerate(groups):
                where = f"budgets[{i}].reconciled[{j}]"
                if not isinstance(g, dict):
                    p.append(f"{where} must be an object")
                    continue
                if set(g) != RECONCILED_KEYS:
                    p.append(f"{where} needs exactly {', '.join(sorted(RECONCILED_KEYS))}")
                if not isinstance(g.get("runs"), list) or len(g.get("runs") or []) < 2 or \
                        not all(isinstance(x, str) and x for x in g["runs"]):
                    p.append(f"{where}.runs must list two or more run ids")
                if not _number(g.get("measured")) or g["measured"] < 0:
                    p.append(f"{where}.measured must be a number, 0 or more")
                if not (isinstance(g.get("why"), str) and g["why"].strip()):
                    p.append(f"{where}.why must say what was measured and why the runs share it")
        if "phases" in b:
            p += _phase_problems(b, i)
            p += _phase_in_force_problems(b, i)

    licences = data.get("licences", [])
    if not isinstance(licences, list) or not all(isinstance(x, str) for x in licences):
        p.append("licences must be a list of licence registry ids")
    elif registry_ids is not None:
        missing = sorted(set(licences) - registry_ids)
        if missing:
            p.append(f"licences not in licences/registry.json: {', '.join(missing)}")

    runs = data.get("runs", [])
    seen = set()
    if not isinstance(runs, list):
        p.append("runs must be a list")
        runs = []
    for i, r in enumerate(runs):
        if not isinstance(r, dict):
            p.append(f"runs[{i}] must be an object")
            continue
        extra = sorted(set(r) - RUN_KEYS)
        if extra:
            p.append(f"runs[{i}]: unknown keys {', '.join(extra)}")
        rid = r.get("id")
        if not isinstance(rid, str) or not rid:
            p.append(f"runs[{i}].id must be a non-empty string")
        elif rid in seen:
            p.append(f"runs[{i}]: id {rid!r} appears twice")
        else:
            seen.add(rid)
        if r.get("venue") not in VENUES:
            p.append(f"runs[{i}].venue must be one of {', '.join(VENUES)}")
        if not isinstance(r.get("hardware"), str):
            p.append(f"runs[{i}].hardware must be a string")
        if not isinstance(r.get("date"), str) or not DATE_RE.match(r["date"]):
            p.append(f"runs[{i}].date must be YYYY-MM-DD")
        elif not _valid_date(r["date"]):
            p.append(f"runs[{i}].date must be a valid YYYY-MM-DD calendar date")
        if not _number(r.get("cost")) or r["cost"] < 0:
            p.append(f"runs[{i}].cost must be a number, 0 or more")
        if r.get("cost_unit") not in COST_UNITS:
            p.append(f"runs[{i}].cost_unit must be one of {', '.join(COST_UNITS)}")
        if r.get("projected_cost") is not None and (not _number(r["projected_cost"]) or r["projected_cost"] < 0):
            p.append(f"runs[{i}].projected_cost must be a number, 0 or more, or null")
        if r.get("why") is not None and not isinstance(r.get("why"), str):
            p.append(f"runs[{i}].why must be a string or null")
        if isinstance(r.get("outcome"), str) and r["outcome"] in ALIASES:
            p.append(f"runs[{i}].outcome {r['outcome']!r} is an alias; record it as {ALIASES[r['outcome']]!r}")
        elif r.get("outcome") not in OUTCOMES:
            p.append(f"runs[{i}].outcome must be one of {', '.join(OUTCOMES)}")
        else:
            if r["outcome"] not in WHY_NOT_NEEDED and not (isinstance(r.get("why"), str) and r["why"].strip()):
                p.append(f"runs[{i}]: a {r['outcome']} run needs a why")
            if r["outcome"] in ZERO_COST and r.get("cost") != 0:
                p.append(f"runs[{i}]: a {r['outcome']} run costs nothing; its cost must be 0")
        if r.get("cost_basis") not in COST_BASES:
            p.append(f"runs[{i}].cost_basis must be one of {', '.join(COST_BASES)}")
        elif r["cost_basis"] in BASIS_VENUES and r.get("venue") in VENUES and r["venue"] not in BASIS_VENUES[r["cost_basis"]]:
            p.append(f"runs[{i}]: cost_basis {r['cost_basis']} fits only venue {', '.join(BASIS_VENUES[r['cost_basis']])}, "
                     f"not {r['venue']}")
        if r.get("cap") is not None and (not _number(r["cap"]) or r["cap"] <= 0):
            p.append(f"runs[{i}].cap must be a positive number or null")
        if r.get("raw_manifest_id") is not None and not isinstance(r["raw_manifest_id"], str):
            p.append(f"runs[{i}].raw_manifest_id must be a string or null")
        if not isinstance(r.get("pins", {}), dict):
            p.append(f"runs[{i}].pins must be an object")

    # An excluded run must be a recorded run in the budget's unit, so a typo can't hide spending.
    unit_of = {r.get("id"): r.get("cost_unit") for r in runs if isinstance(r, dict) and isinstance(r.get("id"), str)}
    for i, b in enumerate(budgets):
        if not isinstance(b, dict):
            continue
        named = []
        if isinstance(b.get("excludes"), list):
            named += [("excludes", rid) for rid in b["excludes"]]
        for j, g in enumerate(b.get("reconciled") or [] if isinstance(b.get("reconciled"), list) else []):
            if isinstance(g, dict) and isinstance(g.get("runs"), list):
                named += [(f"reconciled[{j}]", rid) for rid in g["runs"]]
        seen_once = {}
        for where, rid in named:
            if not isinstance(rid, str):
                continue
            if rid not in unit_of:
                p.append(f"budgets[{i}].{where} names {rid!r}, which is not a recorded run")
            elif unit_of[rid] != b.get("cost_unit"):
                p.append(f"budgets[{i}].{where} names {rid!r}, a run in {unit_of[rid]}, not {b.get('cost_unit')}")
            if rid in seen_once:
                p.append(f"budgets[{i}]: {rid!r} is named in both {seen_once[rid]} and {where}; a run counts once")
            else:
                seen_once[rid] = where
        phases = b.get("phases") if "phases" in b and not _phase_problems(b, i) else None
        if phases:
            date_of = {r["id"]: r["date"] for r in runs if isinstance(r, dict) and isinstance(r.get("id"), str)
                       and _valid_date(r.get("date"))}
            # Every counted run falls in a phase: a run from before the first one belongs in excludes, with its why.
            excluded = {x for x in b["excludes"] if isinstance(x, str)} if isinstance(b.get("excludes"), list) else set()
            for r in runs:
                if not isinstance(r, dict) or not isinstance(r.get("id"), str):
                    continue
                if r.get("cost_unit") != b.get("cost_unit") or r["id"] in excluded:
                    continue
                if _valid_date(r.get("date")) and phase_of(phases, r["date"]) is None:
                    p.append(f"budgets[{i}]: run {r.get('id')!r} ({r['date']}) comes before the first phase; "
                             "list it in excludes, with an excludes_why")
            # A reconciled group's measured total is one figure, so all its runs must fall in one phase.
            for j, g in enumerate(b.get("reconciled") or [] if isinstance(b.get("reconciled"), list) else []):
                if not (isinstance(g, dict) and isinstance(g.get("runs"), list)):
                    continue
                spans = {phase_of(phases, date_of.get(rid)) for rid in g["runs"]
                         if isinstance(rid, str) and isinstance(date_of.get(rid), str)}
                spans.discard(None)  # a run before the first phase is reported above
                if len(spans) > 1:
                    p.append(f"budgets[{i}].reconciled[{j}] spans phases {', '.join(sorted(str(s) for s in spans))}; "
                             "a measured group must fall in one phase")

    for where in _machine_paths(data):
        p.append(f"{where} holds a machine path; experiment.json is public, so keep paths relative or in rnd-data")
    return p


def _phase_problems(b: dict, i: int) -> list[str]:
    """What is wrong with a budget's phases: each names its cap, who set it and the date it starts; dates rise, and
    the budget's own cap is the current (last) phase's cap, so it always means the cap in force."""

    p = []
    phases = b["phases"]
    if not isinstance(phases, list) or not phases:
        return [f"budgets[{i}].phases must be a non-empty list"]
    names, last = set(), None
    for j, ph in enumerate(phases):
        where = f"budgets[{i}].phases[{j}]"
        if not isinstance(ph, dict):
            p.append(f"{where} must be an object")
            continue
        if not PHASE_KEYS <= set(ph) or set(ph) - PHASE_KEYS - {"closed"}:
            p.append(f"{where} needs {', '.join(sorted(PHASE_KEYS))}, and may add closed (spending is computed, never typed)")
        if not (isinstance(ph.get("name"), str) and ph["name"].strip()) or ph.get("name") in names:
            p.append(f"{where}.name must be a non-empty name of its own")
        else:
            names.add(ph["name"])
        if not _number(ph.get("cap")) or ph["cap"] <= 0:
            p.append(f"{where}.cap must be a positive number")
        if not (isinstance(ph.get("set_by"), str) and ph["set_by"].strip()):
            p.append(f"{where}.set_by must say who set the cap")
        if not (isinstance(ph.get("from"), str) and DATE_RE.match(ph["from"])):
            p.append(f"{where}.from must be YYYY-MM-DD, the first date the phase covers")
        elif not _valid_date(ph["from"]):
            p.append(f"{where}.from must be a valid YYYY-MM-DD calendar date")
        elif last is not None and ph["from"] <= last:
            p.append(f"{where}.from must come after the phase before it")
        else:
            last = ph["from"]
        if "closed" in ph and not isinstance(ph["closed"], bool):
            p.append(f"{where}.closed must be true or false")
        elif j < len(phases) - 1 and ph.get("closed") is not True:
            p.append(f"{where} must be closed: only the last phase is open")
    return p


def _phase_in_force_problems(b: dict, i: int) -> list[str]:
    """The budget's own cap and set_by are the current (last) phase's, so they always mean the cap in force."""

    cur = b["phases"][-1] if isinstance(b.get("phases"), list) and b["phases"] else None
    if not isinstance(cur, dict):
        return []
    p = []
    if b.get("cap") != cur.get("cap"):
        p.append(f"budgets[{i}].cap must equal its current phase's cap ({cur.get('cap')})")
    if b.get("set_by") != cur.get("set_by"):
        p.append(f"budgets[{i}].set_by must equal its current phase's set_by")
    return p


def phase_of(phases: list[dict], date: str | None) -> str | None:
    """The phase a run dated `date` falls in: the last one starting on or before it; None if it predates them all."""

    found = None
    for ph in phases:
        if date is not None and ph["from"] <= date:
            found = ph["name"]
    return found


def registry_ids(root: Path) -> set[str] | None:
    p = root / "licences" / "registry.json"
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data["entries"], list):
            return None
        return {e["id"] for e in data["entries"]}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None


README_TEMPLATE = """# {title}

**Status: designing.** Template: {template_line}.

## The question

<What decision this experiment informs, in one or two sentences.>

## Design

<Fill in the template's sections, or link the design file.>

## Result

<Not run yet.>

Promoted: not yet.
"""


def new_experiment(root: Path, name: str, title: str, template: str | None) -> list[str]:
    """Scaffold experiments/<name>/ and return the paths written. Raises ValueError on a bad name or a clash."""
    if not NAME_RE.match(name):
        raise ValueError(f"name {name!r} is not valid; use lower-case letters, digits, '.', '_' and '-'")
    folder = root / "experiments" / name
    if folder.exists():
        raise ValueError(f"experiments/{name} already exists")
    if template is not None:
        if not _is_valid_template_name(Path(root), template):
            raise ValueError(f"no handbook page {template!r}; templates are the pages under site/src/content/docs/handbook/")
    record = {
        "schema": SCHEMA, "name": name, "status": "designing", "design": "README.md", "template": template,
        "budgets": [], "licences": [], "runs": [],
    }
    written = {
        "README.md": README_TEMPLATE.format(
            title=title, template_line=f"the handbook's `{template}` page" if template else "none chosen yet"),
        "experiment.json": json.dumps(record, indent=1) + "\n",
        "data/.gitkeep": "", "results/.gitkeep": "", "scripts/.gitkeep": "",
    }
    for rel, text in written.items():
        target = folder / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    (folder / "staging").mkdir()
    return [f"experiments/{name}/{rel}" for rel in written]
