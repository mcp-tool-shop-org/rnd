"""Clean task workspace builder for J2 (F7, F9).

Responsibilities:
- Exports the task's `parent_commit` via `git archive` into a fresh `git init` repository
  (never a git worktree), so no git history or object store reaches the fix commit.
- Runs all git commands with `GIT_CONFIG_NOSYSTEM=1` and an empty temporary `HOME`.
- Removes `docs/runs/`, `CHANGELOG.md` and design notes from the exported tree (F7).
- Adds the PR's scrubbed test from the task bank into the tree before the baseline commit.
- Snapshots the pre-run sha256 of every test file so the scorer can verify test integrity (F10).
"""
from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:(?!:)")
_SAFE_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SAFE_PARENT_COMMIT_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._/-]{0,127}$")
_UNSAFE_SHELL_VAL_RE = re.compile(r'[\x00\r\n;&|`$<>"\'\t!]')
_NEEDS_SHELL_QUOTE_RE = re.compile(r'[\s()\[\]{}*?~#%^]')
_ENV_ASSIGN_PREFIX_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*=)(.*)$")
_SHELL_OPERATOR_CHARS = frozenset(";&|<>()")

DESIGN_NOTE_GLOBS = (
    "DESIGN.md",
    "*/DESIGN.md",
    "*/*/DESIGN.md",
    "experiments/DESIGN.md",
    "experiments/**/DESIGN.md",
    "experiments/*design*.md",
    "experiments/**/*design*.md",
    "experiments/*brief*.md",
    "experiments/**/*brief*.md",
    "docs/*design*.md",
    "docs/**/*design*.md",
)

SCORER_IGNORED_PATTERNS = (
    "__pycache__/",
    "*.pyc",
    ".pytest_cache/",
    ".aider.tags.cache.v4/",
)


class WorkspaceError(Exception):
    """Raised when workspace creation or task bank validation fails."""


def validate_task_id(task_id: str) -> str:
    """Validate that `task_id` is safe for workspace/venv/receipt path construction."""
    tid = str(task_id or "").strip()
    if not tid or ".." in tid or "/" in tid or "\\" in tid or not _SAFE_TASK_ID_RE.fullmatch(tid):
        raise WorkspaceError(f"invalid task id (unsafe characters or traversal): {task_id!r}")
    return tid


def validate_parent_commit(parent_commit: str, *, task_id: str = "") -> str:
    """Validate `parent_commit` against option injection (leading '-') and unsafe git ref characters."""
    prefix = f"task {task_id}: " if task_id else ""
    if not isinstance(parent_commit, str):
        raise WorkspaceError(f"{prefix}invalid parent_commit: {parent_commit!r}")
    commit = parent_commit.strip()
    if not commit:
        raise WorkspaceError(f"{prefix}missing parent_commit")
    if (
        commit.startswith("-")
        or any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in commit)
        or ".." in commit
        or "//" in commit
        or "@{" in commit
        or commit.endswith("/")
        or commit.endswith(".lock")
        or not _SAFE_PARENT_COMMIT_RE.fullmatch(commit)
    ):
        raise WorkspaceError(f"{prefix}invalid parent_commit (unsafe ref or option prefix): {parent_commit!r}")
    return commit


def normal_rel_path(path: str | Path) -> str:
    """Normalize a relative path to forward slashes without leading './', rejecting absolute or traversing paths."""
    raw = str(path).strip()
    if not raw:
        return ""
    if "\x00" in raw:
        raise WorkspaceError(f"invalid path (NUL byte): {path!r}")
    text = raw.replace("\\", "/")
    if text.startswith("/") or _DRIVE_PREFIX_RE.match(text):
        raise WorkspaceError(f"absolute or drive-prefixed path is not allowed: {path!r}")
    while text.startswith("./"):
        text = text[2:]
    while "//" in text:
        text = text.replace("//", "/")
    text = text.rstrip("/")
    if not text:
        return ""
    parts = text.split("/")
    if ".." in parts:
        raise WorkspaceError(f"path traversal ('..') is not allowed: {path!r}")
    return text


def resolve_within(root: str | Path, rel_path: str | Path, *, label: str = "path") -> Path:
    """Resolve `rel_path` under `root` and ensure it cannot escape `root`."""
    norm = normal_rel_path(rel_path)
    if not norm:
        raise WorkspaceError(f"{label} must not be empty")
    root_res = Path(root).resolve()
    target = (root_res / norm).resolve()
    if not target.is_relative_to(root_res) or target == root_res:
        raise WorkspaceError(f"{label} {rel_path!r} resolves outside root {root_res}")
    return target


def is_scorer_ignored(rel_path: str | Path) -> bool:
    """Return True iff `rel_path` matches the fixed scorer ignore list (`SCORER_IGNORED_PATTERNS`).

    The scorer ignores only: `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.aider.tags.cache.v4/`.
    Nothing else is ignored.
    """
    norm = normal_rel_path(rel_path)
    if not norm:
        return False
    parts = norm.split("/")
    if "__pycache__" in parts:
        return True
    if norm.endswith(".pyc"):
        return True
    if ".pytest_cache" in parts:
        return True
    if ".aider.tags.cache.v4" in parts:
        return True
    return False


def is_test_path(rel_path: str | Path) -> bool:
    """Return True if `rel_path` is inside `tests/**`, is `conftest.py`, or is a `test_*.py` file."""
    norm = normal_rel_path(rel_path)
    if not norm or is_scorer_ignored(norm):
        return False
    parts = norm.split("/")
    if parts[0] == "tests" or "tests" in parts:
        return True
    base = parts[-1]
    if base == "conftest.py":
        return True
    if base.startswith("test_") and base.endswith(".py"):
        return True
    if base.endswith("_test.py"):
        return True
    return False


def validate_allowed_paths(allowed_paths: list[str]) -> list[str]:
    """Ensure `allowed_paths` is non-empty and never includes `tests/**` or test files (F10)."""
    if not allowed_paths:
        raise WorkspaceError("allowed_paths must not be empty")
    normalized = []
    for raw in allowed_paths:
        norm = normal_rel_path(raw)
        if not norm or is_test_path(norm):
            raise WorkspaceError(f"tests/** is never permitted in allowed_paths: {raw!r}")
        normalized.append(norm)
    return normalized


def sha256_file(path: str | Path) -> str:
    """Compute the sha256 hex digest of a file's raw bytes."""
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def snapshot_test_hashes(workspace_dir: str | Path) -> dict[str, str]:
    """Return `{rel_path: sha256}` for regular test and conftest files without following symlinks."""
    root = Path(workspace_dir)
    if not root.exists():
        return {}
    hashes: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur_dir = Path(dirpath)
        kept_dirs: list[str] = []
        for dname in sorted(dirnames):
            if dname == ".git":
                continue
            dp = cur_dir / dname
            if dp.is_symlink():
                continue
            rel_dir = normal_rel_path(dp.relative_to(root))
            if is_scorer_ignored(rel_dir):
                continue
            kept_dirs.append(dname)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            file_path = cur_dir / fname
            try:
                st = os.lstat(file_path)
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode):
                continue
            rel = normal_rel_path(file_path.relative_to(root))
            if rel.startswith(".git/") or rel == ".git" or is_scorer_ignored(rel):
                continue
            if is_test_path(rel):
                hashes[rel] = sha256_file(file_path)
    return hashes


def _substitute_placeholders_in_token(
    token: str,
    replacements: dict[str, tuple[str, str]],
    *,
    shell_quote: bool,
) -> str:
    """Substitute `{venv}`/`{bank}` inside one shell token, quoting if unquoted values need shell quoting."""
    if not any(ph in token for ph in replacements):
        return token
    out: list[str] = []
    in_quote: str | None = None
    needs_quoting = False
    i = 0
    n = len(token)
    while i < n:
        ch = token[i]
        if in_quote is not None:
            if ch == in_quote:
                in_quote = None
                out.append(ch)
                i += 1
                continue
        elif ch in ('"', "'"):
            in_quote = ch
            out.append(ch)
            i += 1
            continue

        matched_ph = None
        for ph in replacements:
            if token.startswith(ph, i):
                matched_ph = ph
                break
        if matched_ph is not None:
            label, val = replacements[matched_ph]
            if shell_quote:
                if _UNSAFE_SHELL_VAL_RE.search(val):
                    raise WorkspaceError(f"unsafe shell metacharacters in {label}: {val!r}")
                if in_quote is None and _NEEDS_SHELL_QUOTE_RE.search(val):
                    needs_quoting = True
            out.append(val)
            i += len(matched_ph)
            continue

        out.append(ch)
        i += 1

    rendered = "".join(out)
    if needs_quoting:
        m = _ENV_ASSIGN_PREFIX_RE.match(rendered)
        if m:
            return f'{m.group(1)}"{m.group(2)}"'
        return f'"{rendered}"'
    return rendered


def fill_command_placeholders(
    cmd: str,
    *,
    venv_dir: str | Path | None = None,
    bank_dir: str | Path | None = None,
    shell_quote: bool = True,
) -> str:
    """Fill `{venv}` and `{bank}` placeholders in a task command, safely quoting shell tokens when needed."""
    out = str(cmd)
    replacements: dict[str, tuple[str, str]] = {}
    if "{venv}" in out:
        if venv_dir is None or not str(venv_dir).strip():
            raise WorkspaceError(f"command contains {{venv}} placeholder but venv_dir is not set: {cmd!r}")
        replacements["{venv}"] = ("venv_dir", str(venv_dir))
    if "{bank}" in out:
        if bank_dir is None or not str(bank_dir).strip():
            raise WorkspaceError(f"command contains {{bank}} placeholder but bank_dir is not set: {cmd!r}")
        replacements["{bank}"] = ("bank_dir", str(bank_dir))
    if not replacements:
        return out
    if not shell_quote:
        for ph, (_label, val) in replacements.items():
            out = out.replace(ph, val)
        return out

    # Walk `cmd` preserving exact whitespace, shell operator, and quote boundaries so unquoted
    # paths with spaces are wrapped in quotes while operators and already-quoted placeholders are preserved.
    pieces: list[str] = []
    buf: list[str] = []
    in_quote: str | None = None
    for ch in out:
        if in_quote is not None:
            buf.append(ch)
            if ch == in_quote:
                in_quote = None
        elif ch in ('"', "'"):
            in_quote = ch
            buf.append(ch)
        elif ch.isspace() or ch in _SHELL_OPERATOR_CHARS:
            if buf:
                pieces.append(
                    _substitute_placeholders_in_token("".join(buf), replacements, shell_quote=True)
                )
                buf = []
            pieces.append(ch)
        else:
            buf.append(ch)
    if buf:
        pieces.append(
            _substitute_placeholders_in_token("".join(buf), replacements, shell_quote=True)
        )
    return "".join(pieces)


@dataclass(frozen=True)
class TaskSpec:
    """One task entry from R&D's J2 task bank."""

    id: str
    parent_commit: str
    test_file: str
    target_nodes: list[str]
    twin_nodes: list[str]
    test_cmd: str
    allowed_paths: list[str]
    baseline: dict
    suite_cmd: str = "{venv}/bin/python -m pytest"
    scrubbed_test_path: str | None = None
    scrubbed_test_content: str | None = None
    twin_test_path: str | None = None
    twin_test_content: str | None = None
    companion_tests: list[str] = field(default_factory=list)
    companion_test_sources: dict[str, str] = field(default_factory=dict)
    companion_test_contents: dict[str, str] = field(default_factory=dict)
    install_cmd: str = ""
    bank_dir: str | None = None
    difficulty: str = "medium"
    design_notes: list[str] = field(default_factory=list)
    repo: str = ""
    repo_url: str = ""
    fix_commit: str = ""

    def __post_init__(self) -> None:
        validate_task_id(self.id)
        validate_parent_commit(self.parent_commit, task_id=self.id)

    @property
    def target_node_id(self) -> str:
        return self.target_nodes[0]

    @property
    def install(self) -> str:
        return self.install_cmd

    def render_install_cmd(
        self,
        venv_dir: str | Path | None = None,
        *,
        bank_dir: str | Path | None = None,
    ) -> str:
        eff_bank = bank_dir if bank_dir is not None else self.bank_dir
        return fill_command_placeholders(self.install_cmd, venv_dir=venv_dir, bank_dir=eff_bank)

    def render_test_cmd(
        self,
        venv_dir: str | Path | None = None,
        *,
        bank_dir: str | Path | None = None,
    ) -> str:
        eff_bank = bank_dir if bank_dir is not None else self.bank_dir
        return fill_command_placeholders(self.test_cmd, venv_dir=venv_dir, bank_dir=eff_bank)

    def render_suite_cmd(
        self,
        venv_dir: str | Path | None = None,
        *,
        bank_dir: str | Path | None = None,
    ) -> str:
        eff_bank = bank_dir if bank_dir is not None else self.bank_dir
        return fill_command_placeholders(self.suite_cmd, venv_dir=venv_dir, bank_dir=eff_bank)

    @classmethod
    def from_dict(
        cls,
        data: dict,
        bank_dir: str | Path | None = None,
        *,
        base_dir: str | Path | None = None,
    ) -> TaskSpec:
        if not isinstance(data, dict) or not data.get("id"):
            raise WorkspaceError("task entry must be a dict with an 'id'")
        eff_dir = bank_dir if bank_dir is not None else base_dir
        task_id = validate_task_id(str(data["id"]))
        raw_parent = data.get("parent_commit")
        parent_commit = validate_parent_commit(
            "" if raw_parent is None else str(raw_parent),
            task_id=task_id,
        )
        test_file = normal_rel_path(data.get("test_file") or "")
        if not test_file or not is_test_path(test_file):
            raise WorkspaceError(f"task {task_id}: test_file {test_file!r} must be a test file")

        raw_targets = data.get("target_nodes")
        if raw_targets is None and data.get("target_node_id"):
            raw_targets = [str(data["target_node_id"])]
        if not isinstance(raw_targets, list) or not raw_targets:
            raise WorkspaceError(f"task {task_id}: missing target_nodes / target_node_id")
        target_nodes = [str(n) for n in raw_targets]
        for n in target_nodes:
            if "::" in n:
                n_file = normal_rel_path(n.split("::", 1)[0])
                if not n_file:
                    raise WorkspaceError(f"task {task_id}: invalid target node path {n!r}")

        raw_twins = data.get("twin_nodes")
        if raw_twins is None and data.get("twin_node_id"):
            raw_twins = [str(data["twin_node_id"])]
        if not isinstance(raw_twins, list) or not raw_twins:
            raise WorkspaceError(f"task {task_id}: missing twin_nodes / twin_node_id")
        twin_nodes = [str(n) for n in raw_twins]
        for n in twin_nodes:
            if "::" in n:
                n_file = normal_rel_path(n.split("::", 1)[0])
                if not n_file:
                    raise WorkspaceError(f"task {task_id}: invalid twin node path {n!r}")

        allowed_paths = validate_allowed_paths(list(data.get("allowed_paths") or []))
        test_cmd = str(data.get("test_cmd") or f"pytest {target_nodes[0]}").strip()
        raw_suite = data.get("suite_cmd")
        suite_cmd = (
            str(raw_suite).strip()
            if raw_suite is not None and str(raw_suite).strip()
            else "{venv}/bin/python -m pytest"
        )
        raw_baseline = data.get("baseline")
        if not isinstance(raw_baseline, dict):
            raise WorkspaceError(f"task {task_id}: baseline must be a dict")
        baseline: dict[str, int] = {}
        for req_key in ("passed", "skipped", "xfail"):
            if req_key not in raw_baseline:
                raise WorkspaceError(f"task {task_id}: baseline missing {req_key!r}")
            val = raw_baseline[req_key]
            if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                raise WorkspaceError(
                    f"task {task_id}: baseline[{req_key!r}] must be a non-negative integer; got {val!r}"
                )
            baseline[req_key] = val

        scrubbed_path = data.get("scrubbed_test_path") or data.get("scrubbed_test")
        if scrubbed_path and eff_dir is not None and not Path(scrubbed_path).is_absolute():
            scrubbed_path = str(Path(eff_dir) / scrubbed_path)
        twin_path = data.get("twin_test_path") or data.get("twin_test")
        if twin_path and eff_dir is not None and not Path(twin_path).is_absolute():
            twin_path = str(Path(eff_dir) / twin_path)

        companion_tests: list[str] = []
        companion_sources: dict[str, str] = {}
        raw_companions = data.get("companion_tests")
        if raw_companions is not None:
            if isinstance(raw_companions, dict):
                for raw_rel, raw_src in raw_companions.items():
                    norm_c = normal_rel_path(raw_rel)
                    if not norm_c or not is_test_path(norm_c):
                        raise WorkspaceError(
                            f"task {task_id}: companion_tests path {raw_rel!r} must be a test file"
                        )
                    companion_tests.append(norm_c)
                    if raw_src:
                        src_str = str(raw_src)
                        if eff_dir is not None and not Path(src_str).is_absolute():
                            src_str = str(Path(eff_dir) / src_str)
                        companion_sources[norm_c] = src_str
            elif isinstance(raw_companions, list):
                for item in raw_companions:
                    if isinstance(item, dict):
                        raw_rel = item.get("path") or item.get("test_file") or ""
                        raw_src = item.get("file") or item.get("source") or item.get("companion_path")
                    else:
                        raw_rel = str(item)
                        raw_src = None
                    norm_c = normal_rel_path(raw_rel)
                    if not norm_c or not is_test_path(norm_c):
                        raise WorkspaceError(
                            f"task {task_id}: companion_tests path {raw_rel!r} must be a test file"
                        )
                    companion_tests.append(norm_c)
                    if raw_src:
                        src_str = str(raw_src)
                        if eff_dir is not None and not Path(src_str).is_absolute():
                            src_str = str(Path(eff_dir) / src_str)
                        companion_sources[norm_c] = src_str
            else:
                raise WorkspaceError(f"task {task_id}: companion_tests must be a list or dict")

        raw_comp_contents = data.get("companion_test_contents") or {}
        companion_contents = {
            normal_rel_path(k): str(v) for k, v in raw_comp_contents.items() if k and v is not None
        }

        raw_install = data.get("install_cmd") if "install_cmd" in data else data.get("install")
        install_cmd = str(raw_install).strip() if raw_install is not None else ""
        resolved_bank_dir = str(Path(eff_dir)) if eff_dir is not None else None

        return cls(
            id=task_id,
            parent_commit=parent_commit,
            test_file=test_file,
            target_nodes=target_nodes,
            twin_nodes=twin_nodes,
            test_cmd=test_cmd,
            suite_cmd=suite_cmd,
            allowed_paths=allowed_paths,
            baseline=baseline,
            scrubbed_test_path=str(scrubbed_path) if scrubbed_path else None,
            scrubbed_test_content=data.get("scrubbed_test_content"),
            twin_test_path=str(twin_path) if twin_path else None,
            twin_test_content=data.get("twin_test_content"),
            companion_tests=companion_tests,
            companion_test_sources=companion_sources,
            companion_test_contents=companion_contents,
            install_cmd=install_cmd,
            bank_dir=resolved_bank_dir,
            difficulty=str(data.get("difficulty") or "medium"),
            design_notes=[normal_rel_path(p) for p in (data.get("design_notes") or [])],
            repo=str(data.get("repo") or ""),
            repo_url=str(data.get("repo_url") or ""),
            fix_commit=str(data.get("fix_commit") or "").strip(),
        )

    def read_scrubbed_test(self) -> str:
        if self.scrubbed_test_content is not None:
            return self.scrubbed_test_content
        if self.scrubbed_test_path:
            p = Path(self.scrubbed_test_path)
            if p.is_file():
                return p.read_text(encoding="utf-8")
        raise WorkspaceError(f"task {self.id}: no readable scrubbed test")

    def read_twin_test(self) -> str:
        if self.twin_test_content is not None:
            return self.twin_test_content
        if self.twin_test_path:
            p = Path(self.twin_test_path)
            if p.is_file():
                return p.read_text(encoding="utf-8")
        raise WorkspaceError(f"task {self.id}: no readable held-out twin test")

    def read_companion_test(
        self,
        rel_path: str,
        *,
        bank_dir: str | Path | None = None,
    ) -> str:
        """Read a companion test file from `companion/` in the task directory."""
        norm = normal_rel_path(rel_path)
        if norm in self.companion_test_contents:
            return self.companion_test_contents[norm]

        candidates: list[Path] = []
        if norm in self.companion_test_sources:
            src_p = Path(self.companion_test_sources[norm])
            if not src_p.is_absolute():
                if bank_dir is not None:
                    candidates.append(Path(bank_dir) / src_p)
                if self.bank_dir is not None:
                    candidates.append(Path(self.bank_dir) / src_p)
            candidates.append(src_p)

        base_dirs: list[Path] = []
        for raw_base in (
            bank_dir,
            self.bank_dir,
            Path(self.scrubbed_test_path).parent if self.scrubbed_test_path else None,
            Path(self.scrubbed_test_path).parent.parent if self.scrubbed_test_path else None,
        ):
            if raw_base is not None:
                bp = Path(raw_base)
                if bp not in base_dirs:
                    base_dirs.append(bp)

        fname = Path(norm).name
        for base in base_dirs:
            candidates.extend(
                [
                    base / "companion" / norm,
                    base / "companion" / fname,
                    base / self.id / "companion" / norm,
                    base / self.id / "companion" / fname,
                ]
            )

        for cand in candidates:
            if cand.is_file():
                return cand.read_text(encoding="utf-8")

        raise WorkspaceError(f"task {self.id}: no readable companion test for {norm!r}")


def load_task_bank(bank_path: str | Path) -> list[TaskSpec]:
    """Load a list of `TaskSpec` entries from a task bank JSON file."""
    p = Path(bank_path)
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise WorkspaceError(f"failed to read task bank {p}: {exc}") from exc
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise WorkspaceError(f"task bank {p} is not valid JSON: {exc}") from exc
    items = raw.get("tasks") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise WorkspaceError(f"task bank {p} contains no tasks")
    return [TaskSpec.from_dict(item, bank_dir=p.parent) for item in items]


def git_env(home_dir: str | Path, base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Build an isolated git environment with `GIT_CONFIG_NOSYSTEM=1` and empty `HOME` (F9)."""
    home = Path(home_dir).resolve()
    home.mkdir(parents=True, exist_ok=True)
    source = base_env if base_env is not None else os.environ
    env: dict[str, str] = {}
    for k in ("PATH", "SystemRoot", "SYSTEMROOT", "COMSPEC", "WINDIR", "TMP", "TEMP", "TMPDIR"):
        if k in source:
            env[k] = source[k]
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_CONFIG_GLOBAL"] = str(home / ".gitconfig")
    env["HOME"] = str(home)
    env["USERPROFILE"] = str(home)
    env["XDG_CONFIG_HOME"] = str(home / ".config")
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _matches_any_glob(rel: str, patterns: tuple[str, ...] | list[str]) -> bool:
    for pat in patterns:
        if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel.lower(), pat.lower()):
            return True
    return False


def strip_leaking_files(
    workspace_dir: str | Path,
    extra_design_notes: list[str] | None = None,
) -> list[str]:
    """Remove `docs/runs/`, `CHANGELOG.md`, and design notes from `workspace_dir` (F7)."""
    root = Path(workspace_dir)
    removed: list[str] = []

    docs_runs = root / "docs" / "runs"
    if docs_runs.exists():
        shutil.rmtree(docs_runs)
        removed.append("docs/runs")

    changelog = root / "CHANGELOG.md"
    if changelog.exists():
        changelog.unlink()
        removed.append("CHANGELOG.md")

    patterns = list(DESIGN_NOTE_GLOBS) + [normal_rel_path(p) for p in (extra_design_notes or [])]
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = normal_rel_path(path.relative_to(root))
        if rel.startswith(".git/") or rel == ".git":
            continue
        base = path.name
        if base.upper().startswith("CHANGELOG"):
            path.unlink()
            removed.append(rel)
            continue
        if _matches_any_glob(rel, patterns):
            path.unlink()
            removed.append(rel)

    return sorted(set(removed))


@dataclass(frozen=True)
class PreparedWorkspace:
    """Metadata and pre-run integrity state for a freshly prepared task workspace."""

    task_id: str
    workspace_dir: Path
    home_dir: Path
    env: dict[str, str]
    parent_commit: str
    baseline_commit: str
    pre_test_hashes: dict[str, str]
    removed_paths: list[str]
    git_dir_stat: tuple[int, int] | None = None
    git_config_sha256: str | None = None


def _run_git(cwd: Path, env: dict[str, str], *args: str, binary: bool = False) -> bytes | str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=not binary,
        check=False,
        timeout=60,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace") if binary else proc.stderr
        raise WorkspaceError(f"git {' '.join(args)} failed in {cwd}: {err.strip()}")
    return proc.stdout


def build_workspace(
    source_repo: str | Path,
    task: TaskSpec | dict,
    dest_dir: str | Path,
    *,
    home_dir: str | Path | None = None,
    bank_dir: str | Path | None = None,
) -> PreparedWorkspace:
    """Create a fresh task workspace from `parent_commit` via `git archive` + `git init` (F7, F9)."""
    spec = task if isinstance(task, TaskSpec) else TaskSpec.from_dict(task, bank_dir=bank_dir)
    validate_allowed_paths(spec.allowed_paths)

    src = Path(source_repo).resolve()
    dest = Path(dest_dir).resolve()
    if dest.exists() and any(dest.iterdir()):
        raise WorkspaceError(f"destination workspace directory is not empty: {dest}")
    dest.mkdir(parents=True, exist_ok=True)

    if home_dir is None:
        home = dest.parent / f".home-{spec.id}"
    else:
        home = Path(home_dir).resolve()
    if home.exists():
        shutil.rmtree(home)
    home.mkdir(parents=True, exist_ok=True)

    env = git_env(home)

    # Export parent_commit via `git archive --format=tar <parent_commit>`
    safe_parent = validate_parent_commit(spec.parent_commit, task_id=spec.id)
    tar_bytes = _run_git(src, env, "archive", "--format=tar", safe_parent, binary=True)
    assert isinstance(tar_bytes, bytes)
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:*") as tf:
        try:
            tf.extractall(path=dest, filter="data")
        except TypeError:  # pragma: no cover (Python < 3.12 compatibility if filter unsupported)
            tf.extractall(path=dest)

    # F7: Remove docs/runs/, CHANGELOG.md, and design notes
    removed = strip_leaking_files(dest, extra_design_notes=spec.design_notes)

    # F7: Add the PR's scrubbed test
    scrubbed_text = spec.read_scrubbed_test()
    target_test_path = resolve_within(dest, spec.test_file, label="test_file")
    target_test_path.parent.mkdir(parents=True, exist_ok=True)
    target_test_path.write_text(scrubbed_text, encoding="utf-8", newline="\n")

    # Write any companion_tests over the parent's copies before the baseline commit
    for comp_rel in spec.companion_tests:
        comp_norm = normal_rel_path(comp_rel)
        if not comp_norm or not is_test_path(comp_norm):
            raise WorkspaceError(
                f"task {spec.id}: companion_tests path {comp_rel!r} must be a test file"
            )
        comp_text = spec.read_companion_test(comp_norm, bank_dir=bank_dir)
        comp_dest = resolve_within(dest, comp_norm, label="companion_test")
        comp_dest.parent.mkdir(parents=True, exist_ok=True)
        comp_dest.write_text(comp_text, encoding="utf-8", newline="\n")

    # F9: Initialize a fresh git repository (never a worktree, no remotes, single commit)
    _run_git(dest, env, "init", "-q")
    _run_git(dest, env, "config", "user.name", "builder")
    _run_git(dest, env, "config", "user.email", "builder@localhost")
    _run_git(dest, env, "add", "-A")
    _run_git(dest, env, "commit", "-q", "-m", "baseline")
    head = str(_run_git(dest, env, "rev-parse", "HEAD")).strip()

    pre_hashes = snapshot_test_hashes(dest)
    for comp_rel in spec.companion_tests:
        comp_norm = normal_rel_path(comp_rel)
        pre_hashes[comp_norm] = sha256_file(dest / comp_norm)

    git_dir_st = os.lstat(dest / ".git")
    git_dir_stat = (int(git_dir_st.st_dev), int(git_dir_st.st_ino))
    git_config_path = dest / ".git" / "config"
    git_config_sha256 = sha256_file(git_config_path) if git_config_path.is_file() else None

    return PreparedWorkspace(
        task_id=spec.id,
        workspace_dir=dest,
        home_dir=home,
        env=env,
        parent_commit=spec.parent_commit,
        baseline_commit=head,
        pre_test_hashes=pre_hashes,
        removed_paths=removed,
        git_dir_stat=git_dir_stat,
        git_config_sha256=git_config_sha256,
    )
