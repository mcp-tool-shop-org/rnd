"""Data packs: processed research data offered in bulk without living in the library's clone.

The bytes are hosted elsewhere (a Hugging Face dataset repo by default). The library keeps only
`datapacks/<name>/datapack.json`, a small manifest that says what the pack holds and lets anyone
check a downloaded copy byte for byte:

- every file's path, size and SHA-256;
- the licence and notice for each part (model outputs carry their model's terms);
- the models that produced the data, pinned by digest or revision;
- where it lives (repo and the exact revision that was uploaded);
- `manifest_sha256`, the hash of the manifest's canonical JSON without that field.

The integrity model comes from research-packs (a manifest, a receipt of hashes, a one-command
verify, a catalogue), without its research-os admission contract: these are experiment data,
not frozen claim packs.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
from collections.abc import Iterable
from datetime import date
from pathlib import Path, PureWindowsPath

SCHEMA = "rnd-datapack/v1"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
HOST_KINDS = ("huggingface", "github-release", "none")
DIR = "datapacks"
MANIFEST = "datapack.json"
# Written after an upload: {"revision", "uploaded", "manifest_sha256"}. Separate from the manifest so the
# copy uploaded and the copy in the library stay byte-identical.
HOSTED = "hosted.json"


class DatapackError(Exception):
    """Structured error raised by data pack operations."""

    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def canonical(obj) -> bytes:
    """Serialize `obj` as canonical sorted compact UTF-8 JSON bytes."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 digest of the file at `path`."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def manifest_hash(manifest: dict) -> str:
    """Return the SHA-256 digest of `manifest` excluding `manifest_sha256`."""
    body = {k: v for k, v in manifest.items() if k != "manifest_sha256"}
    return hashlib.sha256(canonical(body)).hexdigest()


def _normalize_globs(globs, label: str, *, allow_none: bool = False) -> list[str]:
    if globs is None and allow_none:
        return []
    if isinstance(globs, (str, bytes, dict)) or not isinstance(globs, Iterable):
        raise DatapackError(
            "BAD_GLOBS",
            f"{label} must be a list of glob strings, not {type(globs).__name__}",
            f'pass a list of strings like ["data/*.json"] for {label}',
        )
    out = []
    for i, g in enumerate(globs):
        if not isinstance(g, str) or not g:
            raise DatapackError(
                "BAD_GLOBS",
                f"{label}[{i}] must be a non-empty glob string",
                f'pass glob strings like "data/*.json" in {label}',
            )
        out.append(g)
    return out


def collect(source: Path, include: list[str], exclude: list[str] | None = None) -> list[Path]:
    """Files under `source` matching any include glob (relative, POSIX) and no exclude glob."""
    include = _normalize_globs(include, "include", allow_none=False)
    exclude = _normalize_globs(exclude, "exclude", allow_none=True)
    source_res = source.resolve()
    out = []
    for p in sorted(source.rglob("*")):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            p_res = p.resolve()
        except OSError:
            continue
        if not p_res.is_relative_to(source_res):
            continue
        rel = p.relative_to(source).as_posix()
        if any(fnmatch.fnmatchcase(rel, g) for g in include) and not any(fnmatch.fnmatchcase(rel, g) for g in exclude):
            out.append(p)
    return out


def build(source: Path, *, name: str, title: str, description: str, include: list[str],
          exclude: list[str] | None = None, licences: list[dict], generators: list[dict],
          host: dict, origin: dict, version: str = "1", today: str | None = None) -> dict:
    """A manifest for the matching files under `source`. Raises DatapackError on bad input."""
    if not isinstance(name, str) or not NAME_RE.match(name):
        raise DatapackError(
            "BAD_NAME",
            f"pack name {name!r} must be 2-63 lowercase ASCII letters, digits, or hyphens, starting with a letter or digit",
            "e.g. natural-errors",
        )
    if not source.is_dir():
        raise DatapackError("NO_SOURCE", f"{source} is not a directory",
                            "pass an existing source directory containing the pack files")
    inc = _normalize_globs(include, "include", allow_none=False)
    exc = _normalize_globs(exclude, "exclude", allow_none=True)
    files = collect(source, inc, exc)
    if not files:
        if exc:
            raise DatapackError(
                "NO_FILES",
                f"no files under {source} match include={inc} after exclude={exc}",
                "check the --include and --exclude globs",
            )
        raise DatapackError("NO_FILES", f"no files under {source} match {inc}", "check the --include globs")
    try:
        entries = [{"path": p.relative_to(source).as_posix(), "bytes": p.stat().st_size, "sha256": sha256_file(p)}
                   for p in files]
    except OSError as exc:
        raise DatapackError("UNREADABLE", f"cannot read file in {source}: {exc}",
                            "check file permissions in the source directory") from exc
    manifest = {
        "schema": SCHEMA,
        "name": name,
        "version": version,
        "title": title,
        "description": description,
        "created": today or date.today().isoformat(),
        "origin": origin,
        "licences": licences,
        "generators": generators,
        "host": host,
        "files": entries,
        "totals": {"files": len(entries), "bytes": sum(e["bytes"] for e in entries)},
    }
    problems = validate(manifest, hashed=False)
    if problems:
        raise DatapackError("INVALID", "; ".join(problems),
                            "fix the manifest spec or source files so validation passes")
    manifest["manifest_sha256"] = manifest_hash(manifest)
    return manifest


def _is_safe_relpath(p) -> bool:
    if not isinstance(p, str) or not p or "\x00" in p or "\\" in p or ":" in p:
        return False
    if os.path.splitdrive(p)[0] or PureWindowsPath(p).drive or PureWindowsPath(p).is_absolute() or p.startswith("/"):
        return False
    return not any(part in ("", ".", "..") for part in p.split("/"))


def _is_nonneg_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def validate(m: dict, hashed: bool = True) -> list[str]:
    """Problems with a manifest's shape (not its files). Empty when it is well formed."""
    out = []
    if not isinstance(m, dict):
        return ["manifest must be a JSON object"]
    if m.get("schema") != SCHEMA:
        out.append(f"schema must be {SCHEMA}")
    if not isinstance(m.get("name"), str) or not NAME_RE.match(m["name"]):
        out.append("name must be 2-63 lowercase ASCII letters, digits, or hyphens, starting with a letter or digit")
    for key in ("title", "description", "version", "created"):
        if not isinstance(m.get(key), str) or not m[key].strip():
            out.append(f"{key} is required")
    lic = m.get("licences")
    if not isinstance(lic, list) or not lic:
        out.append("licences must list at least one entry")
    else:
        for i, l in enumerate(lic):
            if not isinstance(l, dict) or not all(isinstance(l.get(k), str) and l[k].strip()
                                                  for k in ("applies_to", "licence")):
                out.append(f"licences[{i}] needs applies_to and licence")
    gens = m.get("generators")
    if not isinstance(gens, list):
        out.append("generators must be a list (empty only for human-made data)")
    else:
        for i, g in enumerate(gens):
            if not isinstance(g, dict) or not all(isinstance(g.get(k), str) and g[k].strip()
                                                  for k in ("model", "pin", "role")):
                out.append(f"generators[{i}] needs model, pin and role")
    host = m.get("host")
    if not isinstance(host, dict) or host.get("kind") not in HOST_KINDS:
        out.append(f"host.kind must be one of {', '.join(HOST_KINDS)}")
    elif host["kind"] != "none" and not (isinstance(host.get("repo"), str) and host["repo"].strip()):
        out.append("host.repo is required unless host.kind is none")
    files = m.get("files")
    if not isinstance(files, list) or not files:
        out.append("files must list at least one file")
    else:
        seen = set()
        valid_files = []
        for i, f in enumerate(files):
            if not isinstance(f, dict) or not isinstance(f.get("path"), str) \
                    or not isinstance(f.get("sha256"), str) \
                    or not re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) \
                    or not _is_nonneg_int(f.get("bytes")):
                out.append(f"files[{i}] needs path, bytes and a sha256")
                continue
            if not _is_safe_relpath(f["path"]):
                out.append(f"files[{i}] path must stay inside the pack: {f['path']}")
                continue
            if f["path"] in seen:
                out.append(f"files[{i}] repeats {f['path']}")
            seen.add(f["path"])
            valid_files.append(f)
        for i, l in enumerate(lic if isinstance(lic, list) else []):
            if isinstance(l, dict) and isinstance(l.get("applies_to"), str) \
                    and not any(fnmatch.fnmatchcase(f["path"], l["applies_to"]) for f in valid_files):
                out.append(f"licences[{i}] applies_to {l['applies_to']!r} matches no file")
        unlicensed = [f["path"] for f in valid_files
                      if not any(isinstance(l, dict) and isinstance(l.get("applies_to"), str)
                                 and fnmatch.fnmatchcase(f["path"], l["applies_to"])
                                 for l in (lic if isinstance(lic, list) else []))]
        if unlicensed:
            extra = f" (+{len(unlicensed) - 5} more)" if len(unlicensed) > 5 else ""
            out.append(f"no licence covers: {', '.join(unlicensed[:5])}{extra}")
        tot = m.get("totals")
        if not isinstance(tot, dict):
            out.append("totals must be an object")
        else:
            tf, tb = tot.get("files"), tot.get("bytes")
            if not _is_nonneg_int(tf) or not _is_nonneg_int(tb) \
                    or tf != len(files) or tb != sum(f["bytes"] for f in valid_files):
                out.append("totals do not match the file list")
    if hashed:
        try:
            expected_sha = manifest_hash(m)
        except UnicodeEncodeError:
            out.append("manifest contains unpaired UTF-16 surrogates (invalid UTF-8)")
        else:
            if m.get("manifest_sha256") != expected_sha:
                out.append("manifest_sha256 does not match the manifest (edited after build?)")
    return out


def verify(manifest: dict, copy: Path) -> dict:
    """Recompute every file under `copy` against the manifest. Returns a report; `ok` is the verdict."""
    problems = validate(manifest)
    if problems:
        return {"ok": False, "manifest_problems": problems, "files_ok": 0, "missing": [], "changed": []}
    copy = Path(copy)
    if not copy.is_dir():
        return {"ok": False, "manifest_problems": [f"copy directory does not exist: {copy}"],
                "files_ok": 0, "missing": [], "changed": []}
    copy_root = copy.resolve()
    missing, changed, ok_files = [], [], 0
    for f in manifest["files"]:
        p = copy / f["path"]
        try:
            p_res = p.resolve()
        except OSError:
            missing.append(f["path"])
            continue
        if not p_res.is_relative_to(copy_root):
            problems.append(f"files path escapes copy directory: {f['path']}")
            continue
        if not p_res.is_file():
            missing.append(f["path"])
            continue
        try:
            size_ok = p_res.stat().st_size == f["bytes"]
            matches = size_ok and sha256_file(p_res) == f["sha256"]
        except OSError as exc:
            problems.append(f"cannot read {f['path']}: {exc}")
            continue
        if not matches:
            changed.append(f["path"])
        else:
            ok_files += 1
    return {"ok": not (problems or missing or changed), "manifest_problems": problems,
            "files_ok": ok_files, "missing": missing, "changed": changed}


def load(path: Path) -> dict:
    """Read and decode a JSON manifest or hosted receipt from `path`."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DatapackError("UNREADABLE", f"cannot read {path}: {exc}",
                            "verify the JSON file exists, is readable, and contains valid UTF-8 JSON")


def write(manifest: dict, out_dir: Path) -> Path:
    """Atomically write `manifest` as `datapack.json` inside `out_dir`."""
    path = out_dir / MANIFEST
    tmp = path.with_name(path.name + ".tmp")
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(path)
    except OSError as exc:
        raise DatapackError(
            "WRITE_FAILED",
            f"cannot write {path}: {exc}",
            "check directory permissions and free disk space",
        ) from exc
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return path


def manifests(root: Path) -> list[Path]:
    """Return sorted `datapack.json` paths under `root/datapacks/`."""
    d = root / DIR
    return sorted(d.glob(f"*/{MANIFEST}")) if d.is_dir() else []


def check_all(root: Path) -> list[tuple[str, str]]:
    """(pack, problem) for every manifest in datapacks/ (shape and hash only; no download)."""
    out = []
    for path in manifests(root):
        try:
            m = load(path)
        except DatapackError as exc:
            out.append((path.parent.name, str(exc)))
            continue
        for p in validate(m):
            out.append((path.parent.name, p))
        if isinstance(m, dict) and m.get("name") != path.parent.name:
            out.append((path.parent.name, f"name {m.get('name')!r} differs from its folder"))
        hosted = path.parent / HOSTED
        if hosted.is_file() and isinstance(m, dict):
            try:
                h = load(hosted)
            except DatapackError as exc:
                out.append((path.parent.name, str(exc)))
                continue
            if not isinstance(h, dict):
                out.append((path.parent.name, "hosted.json must be a JSON object"))
                continue
            rev = h.get("revision")
            if not isinstance(rev, str) or not rev.strip():
                out.append((path.parent.name, "hosted.json needs a non-empty string revision"))
            h_sha = h.get("manifest_sha256")
            m_sha = m.get("manifest_sha256")
            if not isinstance(h_sha, str) or not h_sha.strip():
                out.append((path.parent.name, "hosted.json needs a non-empty string manifest_sha256"))
            elif h_sha != m_sha:
                out.append((path.parent.name, "hosted.json records a different manifest: rebuild and re-upload, or update it"))
    return out
