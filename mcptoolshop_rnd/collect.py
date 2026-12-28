"""Collect experiment records from the studio's tool repositories into the public library.

A tool repository commits its own pre-registered specs and run records (interlock's receipts),
the way every repository commits its Atlas map. The library keeps only a trimmed copy of the
numbers it publishes. This module makes that copy repeatable and checkable:

- `experiments/<name>/collect.json` names the source repository, the sibling clone to read it
  from, and each source: a path, the commit to read it at, the SHA-256 of its bytes, the output
  file, and the trim function that turns the bytes into the published record.
- The bytes are read with `git show <commit>:<path>`, so the clone needs that commit and nothing
  else; its working tree and branch don't matter.
- A source whose bytes no longer hash to the pinned SHA-256 is refused, never re-trimmed.
- The trim function lives in the experiment's own module (default `extract.py`), because what a
  record keeps is the experiment's decision. It must return a record whose `provenance` names
  the source repository, the source path and the SHA-256 of the bytes it read.
- Every output passes the public guard before anything is written: no machine path, no home
  directory, no environment dump. A module may add its own stricter `assert_public`.
- `--check` recomputes every output and compares it byte for byte with the committed file, so
  drift between a source and its published copy is found, not assumed away.

Outputs are written as indented JSON with LF line endings on every OS.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from . import layout

SPEC = "collect.json"
SHA_RE = re.compile(r"^[0-9a-f]{40}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
FN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# A trimmed record is public. These shapes mean a machine detail survived the trim.
PRIVATE = (
    (re.compile(r"(?<![A-Za-z0-9+.-])[A-Za-z]:[\\/]"), "a drive path"),
    (re.compile(r"\\\\"), "a backslash path"),
    (layout.HOME_PATH_RE, "a home directory"),
    (layout.MACHINE_PATH_RE, "a machine path"),
    (re.compile(r"(?i)(?<![A-Za-z0-9_.-])/mnt/[a-z]/"), "a WSL mount path"),
    (re.compile(r"(?i)appdata|localappdata"), "an AppData path"),
    (re.compile(r'(?i)"(argv|environment|env|server_config_line)"\s*:'), "an environment field"),
)


class CollectError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


@dataclass(frozen=True)
class Context:
    """What a trim function may use: the source's identity and a reader for other files at a commit."""

    repo: str
    clone: Path
    source: str
    commit: str

    def show(self, commit: str, path: str) -> bytes:
        return git_show(self.clone, commit, path)


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _is_safe_relpath(val) -> bool:
    if not isinstance(val, str) or not val or "\x00" in val or "\\" in val or ":" in val:
        return False
    if os.path.splitdrive(val)[0] or PureWindowsPath(val).drive or PureWindowsPath(val).is_absolute() or val.startswith("/"):
        return False
    return not any(part in ("", ".", "..") for part in val.split("/"))


def git_show(clone: Path, commit: str, path: str) -> bytes:
    if not isinstance(commit, str) or not commit or commit.startswith("-") or "\x00" in commit or any(c.isspace() for c in commit):
        raise CollectError("COLLECT_BAD_SPEC", f"invalid git commit {commit!r}",
                           "use a full 40-character hexadecimal git commit SHA")
    if not isinstance(path, str) or not path or "\x00" in path:
        raise CollectError("COLLECT_BAD_SPEC", f"invalid git path {path!r}",
                           "use a non-empty repository-relative path without NUL bytes")
    try:
        got = subprocess.run(["git", "-C", str(clone), "show", "--end-of-options", f"{commit}:{path}"],
                             stdin=subprocess.DEVNULL, capture_output=True, timeout=60)
    except FileNotFoundError as exc:
        raise CollectError(
            "COLLECT_SOURCE_UNREADABLE",
            f"git is not on PATH while reading {commit[:7]}:{path}",
            "install git and ensure it is available on PATH",
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise CollectError(
            "COLLECT_SOURCE_UNREADABLE",
            f"git show {commit[:7]}:{path} timed out after 60s",
            "verify the clone repository is responsive and not locked by another git process, then retry",
        ) from exc
    except (OSError, subprocess.SubprocessError) as exc:
        raise CollectError(
            "COLLECT_SOURCE_UNREADABLE",
            f"{commit[:7]}:{path} could not be read from the clone ({exc})",
            "check that the clone path is readable and git can run in it, or pass --clone",
        ) from exc
    if got.returncode != 0:
        detail = got.stderr.decode("utf-8", "replace").strip().splitlines()
        raise CollectError("COLLECT_SOURCE_UNREADABLE",
                           f"{commit[:7]}:{path} could not be read from the clone ({detail[-1] if detail else 'no output'})",
                           "fetch the source repository in the clone so it holds that commit, or pass --clone")
    return got.stdout


def experiments(root: Path) -> list[Path]:
    return sorted(p.parent for p in (root / "experiments").glob(f"*/{SPEC}"))


def load_spec(exp_dir: Path) -> dict:
    path = exp_dir / SPEC
    try:
        raw_text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CollectError("COLLECT_NO_SPEC", f"{path.as_posix()} does not exist",
                           "add experiments/<name>/collect.json (see `rnd collect --help`)") from None
    except (OSError, UnicodeDecodeError) as exc:
        raise CollectError("COLLECT_SPEC_UNREADABLE",
                           f"experiments/{exp_dir.name}/{SPEC} could not be read: {exc}",
                           f"check file permissions and UTF-8 encoding of {path.as_posix()}") from exc
    try:
        spec = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise CollectError("COLLECT_BAD_SPEC",
                           f"experiments/{exp_dir.name}/{SPEC} is not valid JSON: {exc}",
                           f"fix the JSON syntax in {path.as_posix()}") from exc
    problems = spec_problems(spec)
    if problems:
        hint = "; ".join(problems[1:]) if len(problems) > 1 else f"fix the spec field in {path.as_posix()} (see `rnd collect --help`)"
        raise CollectError("COLLECT_BAD_SPEC", f"{exp_dir.name}/{SPEC}: {problems[0]}", hint)
    return spec


def spec_problems(spec) -> list[str]:
    if not isinstance(spec, dict):
        return ["the spec is a JSON object"]
    out = []
    repo = spec.get("repo")
    if not isinstance(repo, str) or not REPO_RE.match(repo) or any(p in (".", "..") for p in repo.split("/")):
        out.append("repo is owner/name")
    if not isinstance(spec.get("sibling"), str) or not NAME_RE.match(spec.get("sibling", "") or ""):
        out.append("sibling is the clone's folder name next to the library (lower case, digits, hyphens)")
    module = spec.get("module", "extract.py")
    if (
        not isinstance(module, str)
        or not module.endswith(".py")
        or module in (".", "..", ".py")
        or "/" in module
        or "\\" in module
        or ":" in module
        or "\x00" in module
        or os.path.splitdrive(module)[0]
        or PureWindowsPath(module).drive
    ):
        out.append("module is a .py file name inside the experiment folder")
    sources = spec.get("sources")
    if not isinstance(sources, list) or not sources:
        out.append("sources lists at least one source")
        return out
    outs = set()
    for i, s in enumerate(sources):
        where = f"sources[{i}]"
        if not isinstance(s, dict):
            out.append(f"{where} is an object")
            continue
        path = s.get("path")
        if not _is_safe_relpath(path):
            out.append(f"{where}.path is a repository-relative path")
        if not isinstance(s.get("commit"), str) or not SHA_RE.match(s["commit"]):
            out.append(f"{where}.commit is a full 40-hex commit")
        if not isinstance(s.get("sha256"), str) or not SHA256_RE.match(s["sha256"]):
            out.append(f"{where}.sha256 is the 64-hex SHA-256 of the source bytes")
        o = s.get("out")
        if not _is_safe_relpath(o) or not o.endswith(".json") or o == ".json":
            out.append(f"{where}.out is a .json path inside the experiment folder")
        elif o in outs:
            out.append(f"{where}.out {o} is written twice")
        else:
            outs.add(o)
        if not isinstance(s.get("fn"), str) or not FN_RE.match(s["fn"]):
            out.append(f"{where}.fn names a function in the module")
    return out


def load_module(exp_dir: Path, spec: dict):
    mod_name = spec.get("module", "extract.py")
    exp_resolved = exp_dir.resolve()
    path = exp_dir / mod_name
    path_res = path.resolve()
    if not path_res.is_relative_to(exp_resolved):
        raise CollectError(
            "COLLECT_BAD_SPEC",
            f"{mod_name} escapes experiments/{exp_dir.name}/",
            f"set 'module' in {SPEC} to a .py file inside experiments/{exp_dir.name}/",
        )
    if not path.is_file():
        raise CollectError(
            "COLLECT_NO_MODULE",
            f"{path.as_posix()} does not exist",
            f"create {mod_name} inside experiments/{exp_dir.name}/ or update 'module' in {SPEC}",
        )
    module_spec = importlib.util.spec_from_file_location(f"rnd_collect_{exp_dir.name.replace('-', '_')}", path)
    if module_spec is None or module_spec.loader is None:
        raise CollectError(
            "COLLECT_NO_MODULE",
            f"{path.as_posix()} cannot be loaded as a Python module",
            f"ensure {mod_name} is a valid readable .py file inside experiments/{exp_dir.name}/",
        )
    module = importlib.util.module_from_spec(module_spec)
    try:
        module_spec.loader.exec_module(module)
    except CollectError:
        raise
    except (Exception, SystemExit) as exc:
        raise CollectError(
            "COLLECT_MODULE_FAILED",
            f"experiments/{exp_dir.name}/{mod_name} failed to load ({type(exc).__name__}: {exc})",
            f"fix the syntax or import error in {path.as_posix()}",
        ) from exc
    return module


def guard_public(text: str, name: str, module=None, *, exp_name: str | None = None) -> None:
    found = [label for pattern, label in PRIVATE if pattern.search(text)]
    if found:
        raise CollectError("COLLECT_NOT_PUBLIC", f"{name} still carries {', '.join(found)}",
                           "trim that field in the experiment's module; the library is public")
    extra = getattr(module, "assert_public", None)
    if callable(extra):
        mod_file = getattr(module, "__file__", None) or "extract module"
        where = f"experiments/{exp_name}: {name}" if exp_name else name
        try:
            extra(text, name)
        except SystemExit as exc:
            raise CollectError(
                "COLLECT_NOT_PUBLIC",
                str(exc),
                "trim the forbidden detail in the experiment's module; the library is public",
            ) from None
        except CollectError:
            raise
        except Exception as exc:
            raise CollectError(
                "COLLECT_NOT_PUBLIC",
                f"{where}: assert_public in {mod_file} failed ({type(exc).__name__}: {exc})",
                f"fix assert_public in {mod_file} or trim the output before publishing",
            ) from exc


def render(record: dict) -> str:
    return json.dumps(record, indent=2, allow_nan=False) + "\n"


def collect_one(exp_dir: Path, spec: dict, source: dict, clone: Path, module) -> tuple[str, str]:
    """(output path, rendered text) for one source. Raises CollectError on any refusal."""

    raw = git_show(clone, source["commit"], source["path"])
    digest = sha256(raw)
    if digest != source["sha256"]:
        raise CollectError("COLLECT_SOURCE_CHANGED",
                           f"{source['path']} at {source['commit'][:7]} hashes to {digest[:12]}…, "
                           f"not the pinned {source['sha256'][:12]}…",
                           "a pinned source never changes; pin the new commit and its SHA-256 on purpose")
    mod_name = spec.get("module", "extract.py")
    fn = getattr(module, source["fn"], None)
    if not callable(fn):
        raise CollectError(
            "COLLECT_NO_FUNCTION",
            f"{source['fn']} is not defined in {mod_name}",
            f"define {source['fn']}(raw, ctx) in experiments/{exp_dir.name}/{mod_name} or update 'fn' in {SPEC}",
        )
    ctx = Context(repo=spec["repo"], clone=clone, source=source["path"], commit=source["commit"])
    try:
        record = fn(raw, ctx)
    except SystemExit as exc:
        raise CollectError(
            "COLLECT_TRIM_REFUSED",
            f"experiments/{exp_dir.name}: {mod_name}:{source['fn']} refused {source['path']}: {exc}",
            f"inspect {source['path']} and {mod_name}:{source['fn']} to see why the record was refused",
        ) from None
    except CollectError:
        raise
    except Exception as exc:
        raise CollectError(
            "COLLECT_TRIM_FAILED",
            f"experiments/{exp_dir.name}: {mod_name}:{source['fn']} failed on {source['path']} ({type(exc).__name__}: {exc})",
            f"check {mod_name}:{source['fn']} against {source['path']} at {source['commit'][:7]}",
        ) from exc
    if not isinstance(record, dict):
        raise CollectError(
            "COLLECT_TRIM_REFUSED",
            f"{source['fn']} did not return a JSON object",
            f"return a dict carrying a 'provenance' object from {mod_name}:{source['fn']}",
        )
    prov = record.get("provenance")
    prov_issues = []
    if not isinstance(prov, dict):
        prov_issues.append("missing 'provenance' dict" if prov is None else f"'provenance' must be a dict, got {type(prov).__name__}")
    else:
        if prov.get("repo") != spec["repo"]:
            prov_issues.append(f"repo {prov.get('repo')!r} != {spec['repo']!r}")
        if prov.get("source") != source["path"]:
            prov_issues.append(f"source {prov.get('source')!r} != {source['path']!r}")
        if prov.get("sha256") != digest:
            prov_issues.append(f"sha256 {prov.get('sha256')!r} != {digest[:12]}…")
    if prov_issues:
        raise CollectError(
            "COLLECT_NO_PROVENANCE",
            f"{source['fn']}'s record failed provenance check: {'; '.join(prov_issues)}",
            "set record['provenance'] with required keys 'repo', 'source', and 'sha256' matching the pinned source",
        )
    try:
        text = render(record)
    except (TypeError, ValueError) as exc:
        raise CollectError(
            "COLLECT_TRIM_FAILED",
            f"experiments/{exp_dir.name}: {mod_name}:{source['fn']} produced non-JSON-serializable output ({type(exc).__name__}: {exc})",
            f"ensure {mod_name}:{source['fn']} returns finite JSON-serializable values",
        ) from exc
    guard_public(text, source["out"], module, exp_name=exp_dir.name)
    return source["out"], text


def run(root: Path, name: str, clone: Path | None = None, check: bool = False) -> dict:
    """Collect (or, with check, verify) every source of one experiment. Nothing is written on a refusal."""

    if not NAME_RE.match(name or ""):
        raise CollectError(
            "COLLECT_BAD_NAME",
            f"{name!r} is not an experiment folder name",
            "use 1-63 lower-case letters, digits, and hyphens starting with a letter or digit",
        )
    experiments_root = (root / "experiments").resolve()
    exp_dir = root / "experiments" / name
    exp_resolved = exp_dir.resolve()
    if exp_resolved == experiments_root or not exp_resolved.is_relative_to(experiments_root):
        raise CollectError(
            "COLLECT_BAD_SPEC",
            f"experiments/{name} escapes experiments/",
            "use an experiment directory located directly inside experiments/ without escaping symlinks",
        )
    spec = load_spec(exp_dir)
    inst_resolved = (root / "instruments").resolve()
    for source in spec["sources"]:
        out = source["out"]
        target_res = (exp_dir / out).resolve()
        if not target_res.is_relative_to(exp_resolved) or target_res.is_relative_to(inst_resolved):
            raise CollectError(
                "COLLECT_BAD_SPEC",
                f"{out} escapes experiments/{name}/",
                f"set 'out' in {SPEC} to a relative .json path inside experiments/{name}/",
            )
    clone = clone or (root.parent / spec["sibling"])
    if not (clone / ".git").exists():
        raise CollectError("COLLECT_NO_CLONE", f"no git clone of {spec['repo']} at {clone.as_posix()}",
                           f"clone it next to the library as {spec['sibling']}/, or pass --clone")
    module = load_module(exp_dir, spec)
    results = [collect_one(exp_dir, spec, source, clone, module) for source in spec["sources"]]
    planned = []
    for out, text in results:
        target = exp_dir / out
        target_res = target.resolve()
        if not target_res.is_relative_to(exp_resolved) or target_res.is_relative_to(inst_resolved):
            raise CollectError(
                "COLLECT_BAD_SPEC",
                f"{out} escapes experiments/{name}/",
                f"set 'out' in {SPEC} to a relative .json path inside experiments/{name}/",
            )
        planned.append((out, target, text))
    report = {"experiment": name, "repo": spec["repo"], "files": [], "drift": []}
    for out, target, text in planned:
        if check:
            try:
                current = target.read_bytes() if target.is_file() else None
            except OSError as exc:
                raise CollectError(
                    "COLLECT_IO_ERROR",
                    f"cannot read {target.as_posix()} for drift check: {exc}",
                    "check file permissions or unlock the file and retry",
                ) from exc
            if current != text.encode("utf-8"):
                report["drift"].append(out)
        else:
            tmp = target.with_name(target.name + ".tmp")
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp.write_text(text, encoding="utf-8", newline="\n")
                tmp.replace(target)
            except OSError as exc:
                raise CollectError(
                    "COLLECT_IO_ERROR",
                    f"cannot write {target.as_posix()}: {exc}",
                    "check directory permissions and available disk space, then retry",
                ) from exc
            finally:
                if tmp.exists():
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        pass
        report["files"].append(out)
    report["ok"] = not report["drift"]
    return report
