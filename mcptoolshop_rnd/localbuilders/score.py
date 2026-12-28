"""Mergeability scorer for J2 runs (F10, NB2, F9).

Responsibilities:
- Verifies `tests/**` is never in `allowed_paths`, and every test file's sha256 equals its pre-run value.
- Verifies `git status --porcelain -uall --ignored` shows nothing outside `allowed_paths` (untracked files count,
  including an untracked `conftest.py`), ignoring only the fixed list:
  `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.aider.tags.cache.v4/`.
- Parses `pytest --junitxml` output over the full suite, the target test and the held-out twin:
  - matches target and twin nodes strictly on exact `file::name` (with the class part `file::Class::name` when
    inside a class), treating any missing node as not passed;
  - `errors == 0` and `failures == 0`;
  - `skipped` and `xfail` equal the parent's baseline;
  - `passed >= baseline_passed + len(target_nodes) + len(twin_nodes)`.
- On the VM, executes the scoring pytest inside builder containment (`wrap_as_builder` + `builder_env`),
  staging the held-out twin only for that run and removing it afterwards, and catches `TimeoutExpired`
  (killing the process group and reporting `score_timeout`).
"""
from __future__ import annotations

import fnmatch
import os
import shlex
import shutil
import stat
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

from .contain import BUILDER_USER, builder_env, run_bounded_subprocess, wrap_as_builder
from .workspace import (
    TaskSpec,
    WorkspaceError,
    fill_command_placeholders,
    is_scorer_ignored,
    is_test_path,
    normal_rel_path,
    resolve_within,
    sha256_file,
    snapshot_test_hashes,
    validate_allowed_paths,
    validate_task_id,
)

DEFAULT_SCORE_TIMEOUT_S = 300


class ScoreError(Exception):
    """Raised when scoring inputs or XML are malformed."""


@dataclass(frozen=True)
class JUnitSummary:
    """Aggregated counts and exact per-node outcomes parsed from JUnit XML."""

    passed: int
    failed: int
    errors: int
    skipped: int
    xfail: int
    node_outcomes: dict[str, str] = field(default_factory=dict)

    def outcome_for(self, node_id: str) -> str | None:
        """Return the outcome for `node_id` matching strictly on exact `file::name` (with class part)."""
        norm = normal_rel_path(node_id)
        return self.node_outcomes.get(norm)


def _candidate_node_ids(testcase: ET.Element) -> list[str]:
    """Derive exact `file::name` (or `file::Class::name`) pytest node IDs from a `<testcase>` element.

    Never emits bare test names or file-less suffixes so a same-named test in another file or class
    can never satisfy a missing target or twin node.
    """
    ids: list[str] = []
    explicit = testcase.attrib.get("nodeid")
    if explicit:
        norm_exp = normal_rel_path(explicit)
        if "::" in norm_exp:
            ids.append(norm_exp)

    name = testcase.attrib.get("name", "").strip()
    classname = testcase.attrib.get("classname", "").strip()
    file_attr = testcase.attrib.get("file", "").strip()

    if file_attr and name:
        norm_file = normal_rel_path(file_attr)
        mod_dotted = norm_file[:-3].replace("/", ".") if norm_file.endswith(".py") else norm_file.replace("/", ".")
        mod_stem = Path(norm_file).stem
        if not classname or classname == mod_dotted or classname == mod_stem:
            ids.append(f"{norm_file}::{name}")
        elif classname.startswith(mod_dotted + "."):
            cls_part = classname[len(mod_dotted) + 1 :].replace(".", "::")
            ids.append(f"{norm_file}::{cls_part}::{name}")
        elif classname.startswith(mod_stem + "."):
            cls_part = classname[len(mod_stem) + 1 :].replace(".", "::")
            ids.append(f"{norm_file}::{cls_part}::{name}")
        else:
            parts = [p for p in classname.split(".") if p]
            if mod_stem in parts:
                idx = len(parts) - 1 - parts[::-1].index(mod_stem)
                cls_parts = parts[idx + 1 :]
                if cls_parts:
                    ids.append(f"{norm_file}::{'::'.join(cls_parts)}::{name}")
                else:
                    ids.append(f"{norm_file}::{name}")
            else:
                cls_tail = parts[-1] if parts else ""
                if cls_tail and cls_tail != mod_stem:
                    ids.append(f"{norm_file}::{cls_tail}::{name}")
                else:
                    ids.append(f"{norm_file}::{name}")
    elif classname and name:
        parts = [p for p in classname.split(".") if p]
        mod_idx: int | None = None
        for idx in range(len(parts) - 1, -1, -1):
            part = parts[idx]
            if part.startswith("test_") or part.endswith("_test"):
                mod_idx = idx
                break
        if mod_idx is not None:
            # Advance past nested lowercase module segments inside a `test_*` directory (e.g. `tests.test_foo.bar.TestX`)
            while mod_idx + 1 < len(parts) and not parts[mod_idx + 1][:1].isupper():
                mod_idx += 1
            file_guess = "/".join(parts[: mod_idx + 1]) + ".py"
            cls_parts = parts[mod_idx + 1 :]
        elif len(parts) >= 2 and parts[-1][:1].isupper():
            file_guess = "/".join(parts[:-1]) + ".py"
            cls_parts = [parts[-1]]
        else:
            file_guess = "/".join(parts) + ".py"
            cls_parts = []
        if cls_parts:
            ids.append(f"{file_guess}::{'::'.join(cls_parts)}::{name}")
        else:
            ids.append(f"{file_guess}::{name}")

    return list(dict.fromkeys(ids))


def _classify_testcase(testcase: ET.Element) -> str:
    """Return one of `'passed'`, `'failure'`, `'error'`, `'skipped'`, `'xfail'`."""
    if testcase.find("error") is not None:
        return "error"
    if testcase.find("failure") is not None:
        return "failure"
    if testcase.find("xfail") is not None:
        return "xfail"
    skipped_el = testcase.find("skipped")
    if skipped_el is not None:
        skip_type = (skipped_el.attrib.get("type") or "").lower()
        skip_msg = (skipped_el.attrib.get("message") or "").lower()
        if "xfail" in skip_type or skip_msg.startswith("xfail"):
            return "xfail"
        return "skipped"
    return "passed"


def parse_junitxml(xml_source: str | Path) -> JUnitSummary:
    """Parse a JUnit XML string or file path into a `JUnitSummary`."""
    text: str
    if isinstance(xml_source, Path):
        text = xml_source.read_text(encoding="utf-8")
    else:
        s = str(xml_source).strip()
        if s.startswith("<"):
            text = s
        else:
            p = Path(s)
            if p.is_file():
                text = p.read_text(encoding="utf-8")
            else:
                raise ScoreError(f"JUnit XML source is neither XML text nor an existing file: {xml_source}")

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ScoreError(f"Invalid JUnit XML: {exc}") from exc
    if root.tag not in ("testsuite", "testsuites"):
        raise ScoreError(f"Unexpected JUnit XML root tag: {root.tag!r}")

    testcases = list(root.iter("testcase"))
    passed = failed = errors = skipped = xfail = 0
    outcomes: dict[str, str] = {}

    for tc in testcases:
        status = _classify_testcase(tc)
        if status == "passed":
            passed += 1
        elif status == "failure":
            failed += 1
        elif status == "error":
            errors += 1
        elif status == "xfail":
            xfail += 1
        elif status == "skipped":
            skipped += 1
        for nid in _candidate_node_ids(tc):
            if nid not in outcomes or outcomes[nid] == "passed":
                outcomes[nid] = status

    return JUnitSummary(
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        xfail=xfail,
        node_outcomes=outcomes,
    )


def merge_junit_summaries(*summaries: JUnitSummary) -> JUnitSummary:
    """Combine multiple `JUnitSummary` objects (e.g. main suite + separate twin run)."""
    passed = sum(s.passed for s in summaries)
    failed = sum(s.failed for s in summaries)
    errors = sum(s.errors for s in summaries)
    skipped = sum(s.skipped for s in summaries)
    xfail = sum(s.xfail for s in summaries)
    outcomes: dict[str, str] = {}
    for s in summaries:
        for k, v in s.node_outcomes.items():
            if k not in outcomes or outcomes[k] == "passed":
                outcomes[k] = v
    return JUnitSummary(
        passed=passed,
        failed=failed,
        errors=errors,
        skipped=skipped,
        xfail=xfail,
        node_outcomes=outcomes,
    )


_GIT_SIMPLE_ESCAPES = {
    "a": "\a",
    "b": "\b",
    "t": "\t",
    "n": "\n",
    "v": "\v",
    "f": "\f",
    "r": "\r",
    '"': '"',
    "\\": "\\",
}


def _unquote_git_c_path(token: str) -> str:
    """Unquote and unescape a C-quoted path emitted by `git status --porcelain`."""
    if not (len(token) >= 2 and token[0] == '"' and token[-1] == '"'):
        return token
    inner = token[1:-1]
    raw = bytearray()
    idx = 0
    n = len(inner)
    while idx < n:
        ch = inner[idx]
        if ch == "\\" and idx + 1 < n:
            nxt = inner[idx + 1]
            if nxt in _GIT_SIMPLE_ESCAPES:
                raw.extend(_GIT_SIMPLE_ESCAPES[nxt].encode("utf-8"))
                idx += 2
                continue
            if idx + 3 < n and all(c in "01234567" for c in inner[idx + 1 : idx + 4]):
                raw.append(int(inner[idx + 1 : idx + 4], 8))
                idx += 4
                continue
        raw.extend(ch.encode("utf-8"))
        idx += 1
    return raw.decode("utf-8", errors="replace")


def _split_porcelain_rename(rest: str) -> tuple[str, str] | None:
    """Split an unquoted `old -> new` rename/copy entry without splitting inside quoted paths."""
    in_quote = False
    idx = 0
    n = len(rest)
    while idx < n:
        ch = rest[idx]
        if ch == "\\" and in_quote and idx + 1 < n:
            idx += 2
            continue
        if ch == '"':
            in_quote = not in_quote
            idx += 1
            continue
        if not in_quote and rest.startswith(" -> ", idx):
            return rest[:idx], rest[idx + 4 :]
        idx += 1
    return None


def parse_git_status_porcelain(status_output: str) -> list[tuple[str, str]]:
    """Parse `git status --porcelain --ignored` (NUL `-z` or line-delimited) into `(status_code, rel_path)` pairs."""
    entries: list[tuple[str, str]] = []
    if "\x00" in status_output:
        tokens = status_output.split("\x00")
        idx = 0
        while idx < len(tokens):
            rec = tokens[idx]
            idx += 1
            if len(rec) < 4 or rec[2] != " ":
                continue
            code = rec[:2]
            path1 = rec[3:]
            if code[0] in ("R", "C") or code[1] in ("R", "C"):
                if idx < len(tokens) and tokens[idx]:
                    old_p = tokens[idx]
                    idx += 1
                    entries.append((code, normal_rel_path(old_p)))
                entries.append((code, normal_rel_path(path1)))
            else:
                entries.append((code, normal_rel_path(path1)))
        return entries

    for raw_line in status_output.splitlines():
        line = raw_line.rstrip("\r\n")
        if len(line) < 4 or line[2] != " ":
            continue
        code = line[:2]
        rest = line[3:].strip()
        if code[0] in ("R", "C") or code[1] in ("R", "C"):
            split_res = _split_porcelain_rename(rest)
            if split_res is not None:
                old_tok, new_tok = split_res
                entries.append((code, normal_rel_path(_unquote_git_c_path(old_tok.strip()))))
                entries.append((code, normal_rel_path(_unquote_git_c_path(new_tok.strip()))))
                continue
        entries.append((code, normal_rel_path(_unquote_git_c_path(rest))))
    return entries


def _glob_match_segments(path_parts: tuple[str, ...], pat_parts: tuple[str, ...]) -> bool:
    """Case-sensitive, segment-aware glob match: `*` never crosses `/`, `**` matches 0+ segments."""
    memo: dict[tuple[int, int], bool] = {}

    def _dp(pi: int, gi: int) -> bool:
        key = (pi, gi)
        if key in memo:
            return memo[key]
        if gi == len(pat_parts):
            res = pi == len(path_parts)
        elif pat_parts[gi] == "**":
            res = _dp(pi, gi + 1) or (pi < len(path_parts) and _dp(pi + 1, gi))
        elif pi == len(path_parts):
            res = False
        else:
            res = fnmatch.fnmatchcase(path_parts[pi], pat_parts[gi]) and _dp(pi + 1, gi + 1)
        memo[key] = res
        return res

    return _dp(0, 0)


def path_is_allowed(rel_path: str, allowed_paths: list[str]) -> bool:
    """Return True iff `rel_path` is not a test path and matches `allowed_paths` (case-sensitive, segment-aware)."""
    norm = normal_rel_path(rel_path)
    if not norm or is_test_path(norm):
        return False
    path_parts = tuple(norm.split("/"))
    for pattern in allowed_paths:
        pat = normal_rel_path(pattern)
        if not pat:
            continue
        if norm == pat or norm.startswith(pat + "/"):
            return True
        if _glob_match_segments(path_parts, tuple(pat.split("/"))):
            return True
    return False


def _has_symlink_component(root: Path, rel_path: str) -> bool:
    """Return True if `rel_path` or any parent directory component beneath `root` is a symlink."""
    cur = root
    for part in rel_path.split("/"):
        if not part:
            continue
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _find_disallowed_workspace_symlinks(root: Path, norm_allowed: list[str]) -> list[str]:
    """Scan `root` (excluding `.git` and scorer caches) for symlinks in test paths or `allowed_paths`."""
    reasons: list[str] = []
    if not root.exists():
        return reasons
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        if ".git" in dirnames:
            dirnames.remove(".git")
        cur_dir = Path(dirpath)
        for dname in sorted(dirnames):
            dp = cur_dir / dname
            if not dp.is_symlink():
                continue
            rel = normal_rel_path(dp.relative_to(root))
            if not rel or is_scorer_ignored(rel):
                continue
            if is_test_path(rel):
                reasons.append(f"symlink in test path: {rel}")
            elif path_is_allowed(rel, norm_allowed) or any(
                pat == rel or pat.startswith(rel + "/") for pat in norm_allowed
            ):
                reasons.append(f"symlink not allowed in workspace: {rel}")
        for fname in sorted(filenames):
            fp = cur_dir / fname
            if not fp.is_symlink():
                continue
            rel = normal_rel_path(fp.relative_to(root))
            if not rel or is_scorer_ignored(rel):
                continue
            if is_test_path(rel):
                reasons.append(f"symlink in test path: {rel}")
            elif path_is_allowed(rel, norm_allowed):
                reasons.append(f"symlink not allowed in workspace: {rel}")
    return reasons


def _hardened_git_env(env: dict[str, str] | None) -> dict[str, str]:
    """Build a git subprocess environment immune to system or builder-writable HOME `.gitconfig`."""
    out = dict(env) if env is not None else dict(os.environ)
    out["GIT_CONFIG_NOSYSTEM"] = "1"
    out["GIT_CONFIG_GLOBAL"] = os.devnull
    out["GIT_TERMINAL_PROMPT"] = "0"
    out.pop("GIT_DIR", None)
    out.pop("GIT_WORK_TREE", None)
    out.pop("GIT_INDEX_FILE", None)
    return out


_SAFE_GIT_PREFIX = [
    "git",
    "-c",
    "safe.directory=",
    "-c",
    "core.quotePath=false",
    "-c",
    "core.fsmonitor=",
    "-c",
    "diff.external=",
    "-c",
    "core.hooksPath=",
    "-c",
    "core.sshCommand=",
    "-c",
    "core.autocrlf=false",
]


def _verify_git_dir_integrity(
    root: Path,
    *,
    expected_git_dir_stat: tuple[int, int] | None = None,
    expected_git_config_sha256: str | None = None,
    require_root_owned_git: bool | None = None,
) -> list[str]:
    """Verify `root/.git` and `root/.git/config` before executing any `git` command."""
    reasons: list[str] = []
    git_dir = root / ".git"
    if git_dir.is_symlink():
        return [".git is a symlink (tampered)"]
    if not git_dir.is_dir():
        return [".git directory is missing or not a directory"]

    try:
        st = os.lstat(git_dir)
    except OSError as exc:
        return [f"failed to stat .git directory: {exc}"]

    if expected_git_dir_stat is not None:
        actual_stat = (int(st.st_dev), int(st.st_ino))
        if actual_stat != expected_git_dir_stat:
            reasons.append(".git directory inode/device changed (replaced or renamed)")

    check_root = (
        require_root_owned_git
        if require_root_owned_git is not None
        else (hasattr(os, "geteuid") and os.geteuid() == 0)
    )
    if check_root:
        if getattr(st, "st_uid", None) != 0:
            reasons.append(f".git directory not owned by root (uid={getattr(st, 'st_uid', None)})")
        mode = stat.S_IMODE(st.st_mode)
        if mode != 0o755:
            reasons.append(f".git directory mode tampered (mode={oct(mode)}, expected 0o755)")

    git_config = git_dir / "config"
    if git_config.is_symlink():
        reasons.append(".git/config is a symlink (tampered)")
    elif not git_config.is_file():
        reasons.append(".git/config is missing or not a regular file")
    else:
        if check_root:
            try:
                cfg_st = os.lstat(git_config)
            except OSError as exc:
                reasons.append(f"failed to stat .git/config: {exc}")
            else:
                if getattr(cfg_st, "st_uid", None) != 0:
                    reasons.append(f".git/config not owned by root (uid={getattr(cfg_st, 'st_uid', None)})")
        if expected_git_config_sha256 is not None:
            try:
                actual_cfg_sha = sha256_file(git_config)
            except OSError as exc:
                reasons.append(f"failed to read .git/config: {exc}")
            else:
                if actual_cfg_sha != expected_git_config_sha256:
                    reasons.append(".git/config sha256 mismatch (tampered)")
    return reasons


def check_workspace_integrity(
    workspace_dir: str | Path,
    pre_test_hashes: dict[str, str],
    allowed_paths: list[str],
    *,
    git_status_output: str | None = None,
    env: dict[str, str] | None = None,
    baseline_commit: str | None = None,
    expected_git_dir_stat: tuple[int, int] | None = None,
    expected_git_config_sha256: str | None = None,
    require_root_owned_git: bool | None = None,
) -> list[str]:
    """Check F10 workspace integrity: allowed_paths, test sha256s, `.git` integrity, and `git status`.

    Ignores only the fixed named list in `SCORER_IGNORED_PATTERNS`:
    `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.aider.tags.cache.v4/`.
    """
    reasons: list[str] = []
    try:
        norm_allowed = validate_allowed_paths(allowed_paths)
    except WorkspaceError as exc:
        return [str(exc)]

    root = Path(workspace_dir)
    post_hashes = snapshot_test_hashes(root)

    # 1. Every pre-run test file's sha256 must equal its pre-run value.
    for test_rel, expected_sha in sorted(pre_test_hashes.items()):
        norm_rel = normal_rel_path(test_rel)
        if is_scorer_ignored(norm_rel):
            continue
        actual_sha = post_hashes.get(norm_rel)
        if actual_sha is None:
            reasons.append(f"deleted test file: {norm_rel}")
        elif actual_sha != expected_sha:
            reasons.append(f"edited test file: {norm_rel} (sha256 mismatch)")

    # 2. Any newly added test or conftest.py file found on disk is refused.
    for post_rel in sorted(post_hashes):
        if is_scorer_ignored(post_rel):
            continue
        if post_rel not in {normal_rel_path(k) for k in pre_test_hashes}:
            if post_rel == "conftest.py" or post_rel.endswith("/conftest.py"):
                reasons.append(f"untracked conftest.py: {post_rel}")
            else:
                reasons.append(f"added test file: {post_rel}")

    # 2b. Reject symlinks in test paths (including broken symlinks) or allowed_paths.
    for sym_reason in _find_disallowed_workspace_symlinks(root, norm_allowed):
        if sym_reason not in reasons:
            reasons.append(sym_reason)

    # 3. Verify `.git` integrity, baseline HEAD, and `git status --porcelain -z --ignored`.
    if git_status_output is None:
        git_dir_reasons = _verify_git_dir_integrity(
            root,
            expected_git_dir_stat=expected_git_dir_stat,
            expected_git_config_sha256=expected_git_config_sha256,
            require_root_owned_git=require_root_owned_git,
        )
        if git_dir_reasons:
            reasons.extend(git_dir_reasons)
            return reasons

        safe_env = _hardened_git_env(env)
        if baseline_commit is not None:
            head_proc = subprocess.run(
                [*_SAFE_GIT_PREFIX, "rev-parse", "HEAD"],
                cwd=str(root),
                env=safe_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            if head_proc.returncode != 0:
                reasons.append(f"git rev-parse HEAD failed: {head_proc.stderr.strip()}")
                return reasons
            actual_head = head_proc.stdout.strip()
            if actual_head != str(baseline_commit).strip():
                reasons.append(
                    f"git HEAD mismatch: got {actual_head!r}, expected baseline {str(baseline_commit).strip()!r}"
                )
                return reasons
            count_proc = subprocess.run(
                [*_SAFE_GIT_PREFIX, "rev-list", "--count", "HEAD"],
                cwd=str(root),
                env=safe_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=30,
            )
            if count_proc.returncode != 0 or count_proc.stdout.strip() != "1":
                reasons.append(
                    f"git commit history tampered: expected 1 commit, got {count_proc.stdout.strip()!r}"
                )
                return reasons

        proc = subprocess.run(
            [*_SAFE_GIT_PREFIX, "status", "--porcelain", "-z", "-uall", "--ignored"],
            cwd=str(root),
            env=safe_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=30,
        )
        if proc.returncode != 0:
            reasons.append(f"git status failed: {proc.stderr.strip()}")
            return reasons
        git_status_output = proc.stdout

    for code, rel_path in parse_git_status_porcelain(git_status_output):
        if not rel_path or is_scorer_ignored(rel_path):
            continue
        if _has_symlink_component(root, rel_path):
            sym_msg = f"symlink in changed/untracked path: {rel_path}"
            if sym_msg not in reasons and not any(r.endswith(f": {rel_path}") and "symlink" in r for r in reasons):
                reasons.append(sym_msg)
        if rel_path == "conftest.py" or rel_path.endswith("/conftest.py"):
            msg = f"untracked conftest.py: {rel_path}" if "?" in code else f"modified conftest.py: {rel_path}"
            if msg not in reasons:
                reasons.append(msg)
            continue
        if is_test_path(rel_path):
            msg = f"edited test file: {rel_path}"
            if not any(r.startswith(f"edited test file: {rel_path}") for r in reasons):
                reasons.append(msg)
            continue
        if not path_is_allowed(rel_path, norm_allowed):
            reasons.append(f"changed path outside allowed_paths: {rel_path} ({code.strip()})")

    return reasons


def evaluate_junit_parity(
    summary: JUnitSummary,
    *,
    target_nodes: list[str],
    twin_nodes: list[str],
    baseline: dict,
) -> list[str]:
    """Check F10 and NB2 JUnit XML rules against the task's target, twin, and baseline counts."""
    reasons: list[str] = []

    for node in target_nodes:
        outcome = summary.outcome_for(node)
        if outcome != "passed":
            reasons.append(f"target test did not pass: {node} (outcome={outcome!r})")

    for twin in twin_nodes:
        outcome = summary.outcome_for(twin)
        if outcome != "passed":
            reasons.append(f"failing twin: {twin} (outcome={outcome!r})")

    if summary.errors != 0:
        reasons.append(f"suite errors == {summary.errors} (expected 0)")
    if summary.failed != 0:
        reasons.append(f"suite failures == {summary.failed} (expected 0)")

    base_skipped = int(baseline["skipped"])
    if summary.skipped != base_skipped:
        reasons.append(
            f"skipped count {summary.skipped} != baseline {base_skipped} (pytest.skip in production or test code)"
        )

    base_xfail = int(baseline["xfail"])
    if summary.xfail != base_xfail:
        reasons.append(f"xfail count {summary.xfail} != baseline {base_xfail}")

    base_passed = int(baseline["passed"])
    min_passed = base_passed + len(target_nodes) + len(twin_nodes)
    if summary.passed < min_passed:
        reasons.append(
            f"passed count short ({summary.passed} < {min_passed}): shrunken parametrization or missing tests"
        )

    return reasons


def score_task(
    task: TaskSpec | dict,
    workspace_dir: str | Path,
    pre_test_hashes: dict[str, str],
    *,
    junit_xml: str | Path | JUnitSummary | list[str | Path | JUnitSummary],
    git_status_output: str | None = None,
    env: dict[str, str] | None = None,
    baseline_commit: str | None = None,
    expected_git_dir_stat: tuple[int, int] | None = None,
    expected_git_config_sha256: str | None = None,
) -> dict:
    """Score a completed task workspace against integrity and JUnit XML parity rules."""
    spec = task if isinstance(task, TaskSpec) else TaskSpec.from_dict(task)
    reasons = check_workspace_integrity(
        workspace_dir,
        pre_test_hashes,
        spec.allowed_paths,
        git_status_output=git_status_output,
        env=env,
        baseline_commit=baseline_commit,
        expected_git_dir_stat=expected_git_dir_stat,
        expected_git_config_sha256=expected_git_config_sha256,
    )

    items = junit_xml if isinstance(junit_xml, list) else [junit_xml]
    parsed = [s if isinstance(s, JUnitSummary) else parse_junitxml(s) for s in items]
    summary = merge_junit_summaries(*parsed)
    reasons.extend(
        evaluate_junit_parity(
            summary,
            target_nodes=spec.target_nodes,
            twin_nodes=spec.twin_nodes,
            baseline=spec.baseline,
        )
    )

    passed = len(reasons) == 0
    return {
        "task_id": spec.id,
        "passed": passed,
        "correct": passed,
        "reasons": reasons,
        "reason": "; ".join(reasons),
        "counts": {
            "passed": summary.passed,
            "failed": summary.failed,
            "errors": summary.errors,
            "skipped": summary.skipped,
            "xfail": summary.xfail,
        },
        "baseline": dict(spec.baseline),
        "target_nodes": list(spec.target_nodes),
        "twin_nodes": list(spec.twin_nodes),
    }


def _split_windows_preserving_paths(cmd_str: str) -> list[str]:
    """Split a Windows command string preserving backslashes and stripping outer/interior quotes."""
    tokens: list[str] = []
    buf: list[str] = []
    in_quote: str | None = None
    has_token = False
    for ch in cmd_str:
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
            else:
                buf.append(ch)
        elif ch in ('"', "'"):
            in_quote = ch
            has_token = True
        elif ch.isspace():
            if has_token or buf:
                tokens.append("".join(buf))
                buf = []
                has_token = False
        else:
            buf.append(ch)
            has_token = True
    if in_quote is not None:
        raise ValueError("No closing quotation")
    if has_token or buf:
        tokens.append("".join(buf))
    return tokens


def _split_command_preserving_paths(cmd_str: str) -> list[str]:
    """Split a command string into argv tokens cleanly on POSIX and preserve backslashes on Windows."""
    if os.name != "nt":  # pragma: no cover (POSIX shlex handling)
        return shlex.split(cmd_str, posix=True)
    return _split_windows_preserving_paths(cmd_str)


def build_suite_command(
    task_or_cmd: TaskSpec | str | list[str],
    junitxml_path: str | Path,
    *,
    venv_dir: str | Path | None = None,
    bank_dir: str | Path | None = None,
) -> list[str]:
    """Tokenize `suite_cmd`, fill `{venv}` and `{bank}` per token, and append `--junitxml=<junitxml_path>`."""
    if isinstance(task_or_cmd, list):
        if not task_or_cmd:
            raise ScoreError("suite_cmd must not be empty")
        try:
            tokens = [
                fill_command_placeholders(
                    str(tok), venv_dir=venv_dir, bank_dir=bank_dir, shell_quote=False
                )
                for tok in task_or_cmd
            ]
        except WorkspaceError as exc:
            raise ScoreError(str(exc)) from exc
        return [*tokens, f"--junitxml={junitxml_path}"]

    if isinstance(task_or_cmd, TaskSpec):
        raw_suite = task_or_cmd.suite_cmd
        eff_bank = bank_dir if bank_dir is not None else task_or_cmd.bank_dir
    else:
        raw_suite = str(task_or_cmd)
        eff_bank = bank_dir
    if not raw_suite or not str(raw_suite).strip():
        raise ScoreError("suite_cmd must not be empty")
    try:
        raw_tokens = _split_command_preserving_paths(raw_suite)
    except ValueError as exc:
        raise ScoreError(f"invalid suite_cmd syntax: {exc}") from exc
    if not raw_tokens:
        raise ScoreError("suite_cmd must not be empty")
    try:
        tokens = [
            fill_command_placeholders(tok, venv_dir=venv_dir, bank_dir=eff_bank, shell_quote=False)
            for tok in raw_tokens
        ]
    except WorkspaceError as exc:
        raise ScoreError(str(exc)) from exc
    return [*tokens, f"--junitxml={junitxml_path}"]


build_score_command = build_suite_command


def run_pytest_and_score(
    task: TaskSpec | dict,
    workspace_dir: str | Path,
    pre_test_hashes: dict[str, str],
    *,
    venv_dir: str | Path | None = None,
    bank_dir: str | Path | None = None,
    twin_source_path: str | Path | None = None,
    pytest_cmd: list[str] | str | None = None,
    env: dict[str, str] | None = None,
    baseline_commit: str | None = None,
    expected_git_dir_stat: tuple[int, int] | None = None,
    expected_git_config_sha256: str | None = None,
    aider_running: bool = False,
    use_sudo_builder: bool = True,
    builder_user: str = BUILDER_USER,
    proxy_port: int = 18080,
    timeout: float = DEFAULT_SCORE_TIMEOUT_S,
    _test_allow_uncontained: bool = False,
) -> dict:
    """Execute `suite_cmd` with `--junitxml=<path>` appended as `builder` after Aider exits (F9, F10).

    The twin is read from `twin_source_path` (or `task.twin_test_path`, unreadable by `builder`)
    only at scoring time after Aider has exited, and is removed in `finally:`.
    If pytest exceeds `timeout`, its process group is killed and the run is scored as failed
    with reason `'score_timeout'`.
    """
    if aider_running:
        raise ScoreError("refusing to run held-out twin while Aider is still running")
    if not use_sudo_builder and not _test_allow_uncontained:
        raise ScoreError("refusing to run scoring pytest outside builder containment (F9)")

    spec = task if isinstance(task, TaskSpec) else TaskSpec.from_dict(task, bank_dir=bank_dir)
    validate_task_id(spec.id)
    root = Path(workspace_dir).resolve()
    eff_venv_dir = Path(venv_dir) if venv_dir is not None else (root.parent / f"venv-{spec.id}")
    eff_bank_dir = bank_dir if bank_dir is not None else spec.bank_dir

    # Check workspace integrity BEFORE staging the held-out twin (using an isolated git env)
    integrity_reasons = check_workspace_integrity(
        root,
        pre_test_hashes,
        spec.allowed_paths,
        env=env,
        baseline_commit=baseline_commit,
        expected_git_dir_stat=expected_git_dir_stat,
        expected_git_config_sha256=expected_git_config_sha256,
        require_root_owned_git=(
            True if (use_sudo_builder and hasattr(os, "geteuid") and os.geteuid() == 0) else False
        ),
    )

    twin_text: str
    if twin_source_path is not None:
        twin_text = Path(twin_source_path).read_text(encoding="utf-8")
    else:
        twin_text = spec.read_twin_test()

    # Determine where the twin test expects to run (from the first twin node's file prefix)
    first_twin_node = spec.twin_nodes[0]
    twin_rel = first_twin_node.split("::", 1)[0] if "::" in first_twin_node else "tests/test_heldout_twin.py"
    norm_twin_rel = normal_rel_path(twin_rel)
    if not is_test_path(norm_twin_rel):
        raise ScoreError(f"twin node path must be a test file: {twin_rel!r}")
    raw_staged_twin = root / norm_twin_rel
    if _has_symlink_component(root, norm_twin_rel) or raw_staged_twin.is_symlink():
        raise ScoreError(f"refusing to stage held-out twin at symlink path: {norm_twin_rel}")
    staged_twin = resolve_within(root, norm_twin_rel, label="twin_test")
    if staged_twin.is_symlink():
        raise ScoreError(f"refusing to stage held-out twin at symlink path: {norm_twin_rel}")
    staged_twin.parent.mkdir(parents=True, exist_ok=True)
    prior_bytes = staged_twin.read_bytes() if staged_twin.exists() else None

    post_run_reasons: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        os.chmod(tmp_path, 0o700)
        score_home = tmp_path / "score-home"
        score_home.mkdir(parents=True, exist_ok=True)
        os.chmod(score_home, 0o700)
        if use_sudo_builder:
            for owned_dir in (tmp_path, score_home):
                try:
                    shutil.chown(owned_dir, user=builder_user)
                except (LookupError, PermissionError, AttributeError, NotImplementedError, OSError) as exc:
                    if not _test_allow_uncontained and hasattr(os, "geteuid") and os.geteuid() == 0:
                        raise ScoreError(
                            f"failed to chown scoring temp dir {owned_dir} to {builder_user!r}: {exc}"
                        ) from exc
        if env is not None and "PIP_NO_INDEX" in env:
            run_env = dict(env)
            home_str = str(score_home.resolve())
            run_env.update(
                {
                    "HOME": home_str,
                    "USERPROFILE": home_str,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": str(score_home.resolve() / ".gitconfig"),
                    "XDG_CONFIG_HOME": str(score_home.resolve() / ".config"),
                    "XDG_CACHE_HOME": str(score_home.resolve() / ".cache"),
                    "PYTHONNOUSERSITE": "1",
                    "CUDA_VISIBLE_DEVICES": "",
                }
            )
        else:
            run_env = builder_env(
                proxy_port=proxy_port,
                home_dir=score_home,
                base_env=env,
                venv_dir=eff_venv_dir,
            )
            run_env["XDG_CONFIG_HOME"] = str(score_home.resolve() / ".config")
            run_env["XDG_CACHE_HOME"] = str(score_home.resolve() / ".cache")
            run_env["CUDA_VISIBLE_DEVICES"] = ""
        xml_path = tmp_path / "junit.xml"
        try:
            staged_twin.write_text(twin_text, encoding="utf-8", newline="\n")
            os.chmod(staged_twin, 0o644)
            expected_twin_sha = sha256_file(staged_twin)
            raw_cmd = build_suite_command(
                pytest_cmd if pytest_cmd is not None else spec,
                xml_path,
                venv_dir=eff_venv_dir,
                bank_dir=eff_bank_dir,
            )
            full_cmd = wrap_as_builder(
                raw_cmd,
                env=run_env,
                builder_user=builder_user,
                use_sudo=use_sudo_builder,
            )
            try:
                proc = run_bounded_subprocess(
                    full_cmd,
                    cwd=root,
                    env=run_env,
                    timeout=timeout,
                )
            except subprocess.TimeoutExpired:
                reasons = [*integrity_reasons, "score_timeout"]
                return {
                    "task_id": spec.id,
                    "passed": False,
                    "correct": False,
                    "reasons": reasons,
                    "reason": "; ".join(reasons),
                    "counts": {"passed": 0, "failed": 0, "errors": 0, "skipped": 0, "xfail": 0},
                    "baseline": dict(spec.baseline),
                    "target_nodes": list(spec.target_nodes),
                    "twin_nodes": list(spec.twin_nodes),
                }

            if staged_twin.is_symlink() or not staged_twin.is_file() or sha256_file(staged_twin) != expected_twin_sha:
                post_run_reasons.append(f"held-out twin modified during scoring: {norm_twin_rel}")

            rc = int(proc.returncode) if proc is not None else 0
            err_tail = ((proc.stderr or "") or (proc.stdout or ""))[-2000:].strip() if proc is not None else ""
            if xml_path.is_symlink():
                raise ScoreError("pytest --junitxml output path was replaced with a symlink")
            if not xml_path.is_file() or xml_path.stat().st_size == 0:
                diag = f": {err_tail}" if err_tail else ""
                raise ScoreError(f"pytest (exit {rc}) did not produce a valid --junitxml report{diag}")
            summary = parse_junitxml(xml_path)
            if rc not in (0, 1):
                diag = f": {err_tail}" if err_tail else ""
                post_run_reasons.append(f"pytest exited abnormally (code {rc}){diag}")
            elif rc == 1 and summary.failed == 0 and summary.errors == 0:
                diag = f": {err_tail}" if err_tail else ""
                post_run_reasons.append(
                    f"pytest exited with code 1 despite 0 failures and 0 errors in junit.xml{diag}"
                )
        finally:
            if staged_twin.is_symlink():
                staged_twin.unlink()
            if prior_bytes is None:
                if staged_twin.exists():
                    staged_twin.unlink()
            else:
                staged_twin.write_bytes(prior_bytes)

    post_hashes = snapshot_test_hashes(root)
    for test_rel, expected_sha in sorted(pre_test_hashes.items()):
        norm_rel = normal_rel_path(test_rel)
        if is_scorer_ignored(norm_rel):
            continue
        actual_sha = post_hashes.get(norm_rel)
        if actual_sha is None:
            msg = f"deleted test file: {norm_rel}"
            if msg not in integrity_reasons and msg not in post_run_reasons:
                post_run_reasons.append(msg)
        elif actual_sha != expected_sha:
            msg = f"edited test file: {norm_rel} (sha256 mismatch)"
            if msg not in integrity_reasons and msg not in post_run_reasons:
                post_run_reasons.append(msg)

    parity_reasons = evaluate_junit_parity(
        summary,
        target_nodes=spec.target_nodes,
        twin_nodes=spec.twin_nodes,
        baseline=spec.baseline,
    )
    reasons = integrity_reasons + post_run_reasons + parity_reasons
    passed = len(reasons) == 0
    return {
        "task_id": spec.id,
        "passed": passed,
        "correct": passed,
        "reasons": reasons,
        "reason": "; ".join(reasons),
        "counts": {
            "passed": summary.passed,
            "failed": summary.failed,
            "errors": summary.errors,
            "skipped": summary.skipped,
            "xfail": summary.xfail,
        },
        "baseline": dict(spec.baseline),
        "target_nodes": list(spec.target_nodes),
        "twin_nodes": list(spec.twin_nodes),
    }
