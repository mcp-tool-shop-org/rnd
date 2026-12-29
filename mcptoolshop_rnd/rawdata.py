"""rnd-data: ingest raw run outputs into the public store and its private companion, and verify every copy.

The stores (scale plan P3; the Director made rnd-data public on 2026-10-19, open research by default):
- **rnd-data (public git)** holds each run's manifest (`runs/<id>/manifest.json`, rnd-data-run/v1) and the run's small
  public files (at most SMALL_LIMIT bytes) under `runs/<id>/files/`.
- **rnd-data-private (private git)** holds only the named exceptions, under `runs/<id>/` (a public run's private
  files) and `private/<source>/` (private sources), listed in `manifest.json` (rnd-data-private/v1).
- **The blob store** holds every larger file once, by content, at `<root>/blobs/<sha[:2]>/<sha>`. A machine finds
  each store's root through the public checkout's `store.local.json` (gitignored) or `$RND_DATA_STORE_<NAME>`, so no
  machine path is ever committed.

**What a public manifest says about a private file:**
- **Private only for identity** (the studio's identity scan flags it): listed by path and size with its reason, but
  no hash, so the run stays complete.
- **Private for its content** (sealed, blind, item text, unapproved, private project): left out, and counted by
  reason in `private_files`.

No hash of a private file is ever published: a short label file's hash could be matched by guessing (Argon, round 3).

Ingest never deletes its source, and changes it only as `link` below describes. Blobs are copied and hash-checked by default. With `link` (only for a
read-only snapshot, such as the P0 backup, on the same volume as the store), a blob is hard-linked instead: the same
bytes under a second name, never counted as a second copy, and marked read-only so no in-place write can change it.
A live tree (the Publisher's working receipts) is always copied: an append to a linked log would change the blob.
"""

import codecs
import fnmatch
import functools
import hashlib
import json
import os
import re
import shutil
import stat
from datetime import date
from pathlib import Path, PureWindowsPath

from . import layout

SMALL_LIMIT = 256 * 1024
RUN_SCHEMA = "rnd-data-run/v1"
PRIVATE_SCHEMA = "rnd-data-private/v1"
RUN_SCHEMA_PATH = Path(__file__).resolve().parent / "schemas" / "run-v1.schema.json"
SEP = "--"
SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}\Z")
_COMMIT_RE = re.compile(r"^[0-9a-f]{7,40}\Z")
_DRIVE_RE = re.compile(r"^[A-Za-z]:")
REASONS = ("sealed", "blind", "item-text", "unapproved", "private-project", "identity")
LISTED_REASONS = ("identity",)  # listed (no hash) in a public manifest; every other reason is counted only
# Text files that take the private tag as a first-line comment. Data files (JSON, JSONL, CSV, tars) are never tagged:
# the tag would change their bytes or how they parse, and many are pinned by hash.
TAG_COMMENTS = {".md": "<!-- {tag} -->", ".txt": "# {tag}", ".py": "# {tag}", ".sh": "# {tag}"}


class RawError(Exception):
    """Structured error raised by raw-data ingest or verification operations."""

    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def _validate_name(val, label: str) -> None:
    if not isinstance(val, str) or not val or val in (".", "..") or not SAFE_ID_RE.match(val):
        raise RawError("BAD_NAME", f"invalid {label} {val!r}",
                       "use letters, digits, '.', '_' and '-' without path separators or drive prefixes")


def _is_safe_relpath(p) -> bool:
    if not isinstance(p, str) or not p:
        return False
    if any(ch in p for ch in ("\n", "\r", "\x00", "\\", ":")):
        return False
    if _DRIVE_RE.match(p) or os.path.splitdrive(p)[0] or PureWindowsPath(p).drive or PureWindowsPath(p).is_absolute() or p.startswith("/"):
        return False
    return not any(part in ("", ".", "..") for part in p.split("/"))


@functools.lru_cache(maxsize=1)
def load_run_schema() -> dict:
    """Return the vendored `rnd-data-run/v1` JSON Schema."""
    return json.loads(RUN_SCHEMA_PATH.read_text(encoding="utf-8"))


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _matches_schema_type(value, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return _is_int(value)
    if expected == "null":
        return value is None
    return False


def _resolve_schema_ref(ref: str, root_schema: dict) -> dict:
    if not ref.startswith("#/"):
        raise ValueError(f"unsupported schema reference: {ref}")
    node = root_schema
    for part in ref[2:].split("/"):
        node = node[part]
    return node


def _validate_schema_node(value, schema: dict, root_schema: dict, where: str, mid: str) -> list:
    """Validate `value` against `schema` using stdlib only, returning redacted Problem instances."""
    if "$ref" in schema:
        return _validate_schema_node(value, _resolve_schema_ref(schema["$ref"], root_schema), root_schema, where, mid)

    problems = []
    place = f"{mid}/{where}" if where != "<root>" else mid

    if "type" in schema and not _matches_schema_type(value, schema["type"]):
        if where.endswith(".sha256") and schema["type"] == "null":
            item_place = f"{mid}/{where.rsplit('.', 1)[0]}"
            problems.append(Problem("PRIVATE_HASH", item_place, f"{mid}: {where.rsplit('.', 1)[0]} is private but its hash is published"))
        elif where.endswith(".licence") and schema["type"] == "null":
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: private entry must have null licence"))
        else:
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: expected {schema['type']}"))
        return problems

    if "const" in schema and value != schema["const"]:
        problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must be {schema['const']!r}"))
        return problems

    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(repr(x) for x in schema["enum"])
        problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must be one of {allowed}"))
        return problems

    if "not" in schema and not _validate_schema_node(value, schema["not"], root_schema, where, mid):
        problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: value is not allowed"))
        return problems

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must be a non-empty string"))
        if "pattern" in schema:
            pat = schema["pattern"]
            trailing_nl_violation = pat.endswith("$") and not pat.endswith(r"\$") and value.endswith("\n")
            if trailing_nl_violation or not re.match(pat, value):
                if where.endswith((".path", ".location")):
                    item_place = f"{mid}/{where.rsplit('.', 1)[0]}"
                    problems.append(Problem(
                        "BAD_PATH",
                        item_place,
                        f"{mid}: {where}: unsafe path (must be a relative POSIX path with no leading '/', '..', backslash, colon or drive)",
                    ))
                else:
                    problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: does not match required pattern {pat}"))

    if _is_int(value):
        if "minimum" in schema and value < schema["minimum"]:
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must be >= {schema['minimum']}"))

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must contain at least {schema['minItems']} item(s)"))
        if "items" in schema:
            item_schema = schema["items"]
            for idx, item in enumerate(value):
                problems.extend(_validate_schema_node(item, item_schema, root_schema, f"{where}[{idx}]", mid))

    if isinstance(value, dict):
        if "minProperties" in schema and len(value) < schema["minProperties"]:
            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: must contain at least {schema['minProperties']} property"))

        for req in schema.get("required", ()):
            if req not in value:
                problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: missing required key {req!r}"))

        props = schema.get("properties", {})
        add_props = schema.get("additionalProperties", True)
        prop_names = schema.get("propertyNames")

        for k, v in value.items():
            child_where = f"{where}.{k}" if where != "<root>" else k
            if prop_names is not None:
                problems.extend(_validate_schema_node(k, prop_names, root_schema, f"{child_where} (key)", mid))
            if k in props:
                problems.extend(_validate_schema_node(v, props[k], root_schema, child_where, mid))
            elif add_props is False:
                problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: unknown key {k!r}"))
            elif isinstance(add_props, dict):
                problems.extend(_validate_schema_node(v, add_props, root_schema, child_where, mid))

        if "if" in schema and "then" in schema:
            cond_problems = _validate_schema_node(value, schema["if"], root_schema, where, mid)
            if not cond_problems:
                for req in schema["then"].get("required", ()):
                    if req not in value:
                        if req == "kind":
                            problems.append(Problem(
                                "BAD_MANIFEST",
                                place,
                                f"{mid}: {where}: missing required key 'kind' (only rnd-watch manifests may omit kind)",
                            ))
                        else:
                            problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: missing required key {req!r}"))

        if "oneOf" in schema and not problems:
            vis = value.get("visibility")
            if vis == "public":
                problems.extend(_validate_schema_node(value, schema["oneOf"][0], root_schema, where, mid))
            elif vis == "private":
                problems.extend(_validate_schema_node(value, schema["oneOf"][1], root_schema, where, mid))
            else:
                branch_ok = any(not _validate_schema_node(value, sub, root_schema, where, mid) for sub in schema["oneOf"])
                if not branch_ok:
                    problems.append(Problem("BAD_MANIFEST", place, f"{mid}: {where}: does not match any allowed file entry variant"))

    return problems


def _validate_run_manifest(data: dict, *, expected_id: str | None = None) -> list:
    """Validate a run manifest against the vendored `run-v1.schema.json`, returning redacted Problems."""
    mid = expected_id or (data.get("id") if isinstance(data, dict) and isinstance(data.get("id"), str) and data.get("id") else "<manifest>")
    if not isinstance(data, dict):
        return [Problem("BAD_MANIFEST", mid, f"{mid}: manifest must be a JSON object")]

    schema = load_run_schema()
    problems = _validate_schema_node(data, schema, schema, "<root>", mid)

    if expected_id is not None and data.get("id") != expected_id:
        problems.append(Problem(
            "BAD_MANIFEST",
            f"{mid}/id",
            f"{mid}: manifest id {data.get('id')!r} does not match directory {expected_id!r}",
        ))

    seen = {(getattr(p, "rule", ""), getattr(p, "where", ""), str(p)) for p in problems}

    def _add(p):
        key = (getattr(p, "rule", ""), getattr(p, "where", ""), str(p))
        if key not in seen:
            seen.add(key)
            problems.append(p)

    files = data.get("files")
    if isinstance(files, list):
        for idx, entry in enumerate(files):
            if not isinstance(entry, dict):
                continue
            p = entry.get("path")
            if isinstance(p, str) and not _is_safe_relpath(p):
                _add(Problem(
                    "BAD_PATH",
                    f"{mid}/files[{idx}]",
                    f"{mid}: files[{idx}].path: unsafe path (must be a relative POSIX path with no leading '/', '..', backslash, colon or drive)",
                ))

    copies = data.get("copies")
    if isinstance(copies, list):
        for idx, copy in enumerate(copies):
            if not isinstance(copy, dict):
                continue
            cloc = copy.get("location")
            if isinstance(cloc, str) and not _is_safe_relpath(cloc):
                _add(Problem(
                    "BAD_PATH",
                    f"{mid}/copies[{idx}]",
                    f"{mid}: copies[{idx}].location: unsafe path (must be a relative POSIX path with no leading '/', '..', backslash, colon or drive)",
                ))

    return problems


def _validate_run_manifest_or_raise(data: dict, *, expected_id: str | None = None) -> None:
    problems = _validate_run_manifest(data, expected_id=expected_id)
    if problems:
        raise RawError(
            "BAD_MANIFEST",
            "; ".join(str(p) for p in problems),
            "ensure the manifest conforms to run-v1.schema.json before writing",
        )


def _make_writable(path: Path) -> None:
    try:
        if not path.is_symlink():
            mode = path.stat().st_mode
            if not (mode & stat.S_IWRITE):
                os.chmod(path, mode | stat.S_IWRITE)
    except OSError:
        pass


def _unlink_force(path: Path) -> None:
    try:
        _make_writable(path)
        path.unlink(missing_ok=True)
    except PermissionError:
        if not path.is_symlink():
            os.chmod(path, stat.S_IWRITE)
        path.unlink(missing_ok=True)


def _write_json_atomic(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    _unlink_force(tmp)
    try:
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        if path.exists():
            _make_writable(path)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            _unlink_force(tmp)


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 digest of the file at `path`."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def store_root(public: Path, name: str = "d") -> Path:
    """Resolve the local blob store root directory from env vars or `store.local.json`."""
    env_var = f"RND_DATA_STORE_{name.upper()}"
    env = os.environ.get(env_var)
    if env is not None and env != "":
        if not env.strip():
            raise RawError("NO_STORE_ROOT", f"{env_var} is blank",
                           f"set ${env_var} to an existing store directory, or unset it to use store.local.json")
        root = Path(env)
        if not root.is_dir():
            raise RawError("NO_STORE_ROOT", f"store {name!r} root from ${env_var} is not an existing directory: {root}",
                           f"mount the drive or update ${env_var} to point to the store root")
        return root
    local = public / "store.local.json"
    if local.exists():
        try:
            roots = json.loads(local.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RawError("STORE_LOCAL", f"store.local.json is not valid JSON ({exc})",
                           f'rewrite store.local.json as a JSON object like {{"{name}": "<root>"}}')
        if not isinstance(roots, dict):
            raise RawError("STORE_LOCAL", "store.local.json must be a JSON object",
                           f'write {{"{name}": "<root>"}} to store.local.json')
        if name in roots and roots[name] is not None and roots[name] != "":
            val = roots[name]
            if not isinstance(val, str) or not val.strip():
                raise RawError("STORE_LOCAL", f"store.local.json[{name!r}] must be a non-empty string path",
                               f'set "{name}" in store.local.json to an existing directory path')
            root = Path(val)
            if not root.is_dir():
                raise RawError("NO_STORE_ROOT",
                               f"store {name!r} root from store.local.json is not an existing directory: {root}",
                               f'mount the drive, update "{name}" in store.local.json, or override with ${env_var}')
            return root
    raise RawError("NO_STORE_ROOT", f"no root for store {name!r} on this machine",
                   f"set ${env_var}, or write {{\"{name}\": \"<root>\"}} to rnd-data's store.local.json")


def blob_rel(sha: str) -> str:
    """Return the content-addressed relative blob path `blobs/<sha[:2]>/<sha>` for a 64-hex SHA-256."""
    if not isinstance(sha, str) or not _SHA256_RE.match(sha):
        raise RawError(
            "BAD_SHA256",
            "blob path requires a 64-character lowercase hex SHA-256",
            "provide a full 64-character lowercase hex SHA-256 digest",
        )
    return f"blobs/{sha[:2]}/{sha}"


def run_id(rel_dir: str) -> str:
    """Convert a relative POSIX directory path into a double-hyphen run id."""
    return rel_dir.strip("/").replace("/", SEP)


def group_of(rel: str, run_dirs: set[str]) -> str:
    """The run a file belongs to: its nearest ancestor folder holding an outcome.json, else its window folder (two
    levels, for Colab), else its top folder; '.' for a file at the source's top."""
    parts = rel.split("/")
    for i in range(len(parts) - 1, 0, -1):
        d = "/".join(parts[:i])
        if d in run_dirs:
            return d
    if len(parts) > 2 and parts[0] == "colab":
        return "/".join(parts[:2])
    return parts[0] if len(parts) > 1 else "."


def _iter_source_files(source: Path, exclude: tuple = ()) -> tuple[list[tuple[Path, str]], int]:
    """Enumerate regular non-excluded files strictly contained inside `source`, refusing symlinks and escapes."""
    source_res = source.resolve()
    kept: list[tuple[Path, str]] = []
    excluded_count = 0
    for p in sorted(source.rglob("*")):
        rel = p.relative_to(source).as_posix()
        if any(rel == x or rel.startswith(x.rstrip("/") + "/") for x in exclude):
            if not p.is_symlink() and p.is_file():
                excluded_count += 1
            continue
        if p.is_symlink():
            raise RawError("BAD_PATH", f"{rel}: symlinks are not allowed in ingest source",
                           "replace the symlink with a regular file or exclude it")
        if not p.is_file():
            continue
        try:
            p_res = p.resolve()
        except OSError as exc:
            raise RawError(
                "BAD_PATH",
                f"{rel}: cannot resolve source path ({exc})",
                "check file permissions and ensure all source files stay inside the source directory",
            ) from exc
        if not p_res.is_relative_to(source_res):
            raise RawError(
                "BAD_PATH",
                f"{rel}: resolved path escapes source directory",
                "replace escaping paths or symlinks with regular files inside the source directory, or exclude them",
            )
        kept.append((p, rel))
    return kept, excluded_count


def plan_runs(source: Path, exclude: tuple = ()) -> dict[str, list[str]]:
    """Group all non-excluded files under `source` into run or collection directories."""
    kept, _ = _iter_source_files(source, exclude)
    files = [rel for _p, rel in kept]
    run_dirs = {f.rsplit("/", 1)[0] for f in files if f.endswith("/outcome.json")}
    groups = {}
    for f in files:
        groups.setdefault(group_of(f, run_dirs), []).append(f)
    return groups


def run_dirs_of(groups: dict[str, list[str]]) -> set[str]:
    """The groups that are runs (their folder holds an outcome.json); every other group is a collection."""
    return {g for g, files in groups.items()
            if any(f == f"{g}/outcome.json" or (g == "." and f == "outcome.json") for f in files)}


# ------------------------------------------------------------------ rules (what may be public)

RULES_SCHEMA = "rnd-data-rules/v1"


def load_rules(path: Path) -> dict:
    """A rules file: deny by default for content (see docs/raw-data-rules/)."""
    try:
        rules = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RawError(
            "RULES_UNREADABLE",
            f"{path}: {exc}",
            "check that the rules file exists and is valid UTF-8 JSON (see docs/raw-data-rules/)",
        )
    if not isinstance(rules, dict):
        raise RawError(
            "RULES_SCHEMA",
            f"{path}: rules must be a JSON object",
            f"write a JSON object with schema {RULES_SCHEMA!r}; see docs/raw-data-rules/",
        )
    if rules.get("schema") != RULES_SCHEMA:
        raise RawError(
            "RULES_SCHEMA",
            f"{path}: schema must be {RULES_SCHEMA!r}",
            f'set "schema" to {RULES_SCHEMA!r}; see docs/raw-data-rules/',
        )
    for key in ("private", "public", "content_markers", "licences"):
        if key in rules:
            val = rules[key]
            if not isinstance(val, list):
                raise RawError(
                    "RULES_SCHEMA",
                    f"{path}: {key!r} must be a list of objects",
                    f'set "{key}" to a JSON array of rule objects; see docs/raw-data-rules/',
                )
            for idx, item in enumerate(val):
                if not isinstance(item, dict):
                    raise RawError(
                        "RULES_SCHEMA",
                        f"{path}: {key}[{idx}] must be an object",
                        f"each entry in {key} must be a JSON object; see docs/raw-data-rules/",
                    )
    if rules.get("default") not in REASONS:
        raise RawError(
            "RULES_REASON",
            f"{path}: default {rules.get('default')!r} is not one of {', '.join(REASONS)}",
            f'set "default" to one of: {", ".join(REASONS)}; see docs/raw-data-rules/',
        )
    for section in ("private", "content_markers"):
        for idx, r in enumerate(rules.get(section, [])):
            if r.get("reason") not in REASONS:
                raise RawError(
                    "RULES_REASON",
                    f"{path}: {section}[{idx}].reason {r.get('reason')!r} is not one of {', '.join(REASONS)}",
                    f"set {section}[{idx}].reason to one of: {', '.join(REASONS)}; see docs/raw-data-rules/",
                )
    for idx, m in enumerate(rules.get("content_markers", [])):
        marker = m.get("marker")
        if not isinstance(marker, str) or not marker:
            raise RawError(
                "RULES_PATTERN",
                f"{path}: content_markers[{idx}] needs a non-empty 'marker' string",
                "set 'marker' to a non-empty text substring to scan for; see docs/raw-data-rules/",
            )
    for section in ("private", "public", "licences"):
        for idx, r in enumerate(rules.get(section, [])):
            name_pat = r.get("name")
            path_pat = r.get("path")
            has_name = isinstance(name_pat, str) and bool(name_pat)
            has_path = isinstance(path_pat, str) and bool(path_pat)
            if (
                not (has_name or has_path)
                or (name_pat is not None and not isinstance(name_pat, str))
                or (path_pat is not None and not isinstance(path_pat, str))
            ):
                raise RawError(
                    "RULES_PATTERN",
                    f"{path}: {section}[{idx}] needs a 'name' or 'path' pattern",
                    f"set a non-empty glob string in 'name' and/or 'path' on {section}[{idx}]; see docs/raw-data-rules/",
                )
    for idx, r in enumerate(rules.get("licences", [])):
        lic = r.get("licence")
        if not isinstance(lic, str) or not lic.strip():
            raise RawError(
                "RULES_PATTERN",
                f"{path}: licences[{idx}] needs a non-empty 'licence' string",
                f"set 'licence' to a non-empty string on licences[{idx}]; see docs/raw-data-rules/",
            )
    return rules


def _rule_matches(rule: dict, rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1]
    if rule.get("name") and not fnmatch.fnmatchcase(name, rule["name"]):
        return False
    if rule.get("path") and not fnmatch.fnmatchcase(rel, rule["path"]):
        return False
    return True


def _has_marker(path: Path, marker: bytes, *, raise_on_error: bool = False) -> bool:
    if not marker:
        return False
    tail = b""
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(8 << 20), b""):
                if marker in tail + chunk:
                    return True
                tail = chunk[-(len(marker) - 1):] if len(marker) > 1 else b""
    except OSError:
        if raise_on_error:
            raise
        return False
    return False


def rules_classifier(rules: dict, source: Path, reasons: dict):
    """(classify, licence_for) for ingest_tree. classify(rel) -> None (public) or a reason, in the rules' order:
    the reasons file (identity), a private-looking name, the private rules, the content markers, the public rules,
    then the default."""
    keys = sorted(reasons, key=len, reverse=True)

    def classify(rel):
        for k in keys:
            if rel == k or (k.endswith("/") and rel.startswith(k)):
                return reasons[k]
        if layout.private_name(rel):
            return "sealed" if "sealed" in rel.lower() else "blind"
        for r in rules.get("private", []):
            if _rule_matches(r, rel):
                return r["reason"]
        for m in rules.get("content_markers", []):
            try:
                found = _has_marker(source / rel, m["marker"].encode(), raise_on_error=True)
            except OSError as exc:
                raise RawError(
                    "UNREADABLE_FILE",
                    f"{rel}: cannot read file to scan for content marker {m['marker']!r} ({exc})",
                    "check file permissions or unlock the file before ingesting",
                ) from exc
            if found:
                return m["reason"]
        for r in rules.get("public", []):
            if _rule_matches(r, rel):
                return None
        return rules["default"]

    def licence_for(rel):
        for r in rules.get("licences", []):
            if _rule_matches(r, rel):
                return r["licence"]
        return None
    return classify, licence_for


def _place_blob(src: Path, sha: str, root: Path, link: bool) -> str:
    target = root / blob_rel(sha)
    if target.exists():
        if target.stat().st_size != src.stat().st_size:
            raise RawError("BLOB_CLASH", f"{blob_rel(sha)} exists with a different size", "the blob store needs repair")
        return "present"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    _unlink_force(tmp)
    try:
        if link:
            # Only for a read-only snapshot (the P0 backup): a hard link shares the file, so an in-place write through
            # either name would change the blob. The shared file is marked read-only, so such a write fails instead.
            try:
                os.link(src, tmp)
            except OSError as exc:
                raise RawError("NO_HARDLINK", f"can't hard-link {src.name} into the blob store ({exc})",
                               "a hard link needs the source and the store on one NTFS volume; drop --link to copy")
            os.chmod(tmp, stat.S_IREAD)
            os.replace(tmp, target)
            return "linked"
        shutil.copy2(src, tmp)
        _make_writable(tmp)
        if sha256_file(tmp) != sha:
            raise RawError(
                "COPY_HASH",
                f"the copy of {src.name} doesn't hash to {sha[:12]}",
                "the source file changed during copy or the destination disk errored; stop writers to the source and retry",
            )
        os.chmod(tmp, stat.S_IREAD)
        os.replace(tmp, target)
        return "copied"
    finally:
        if tmp.exists():
            _unlink_force(tmp)


def _safe_private_run_path(
    private: Path,
    private_res: Path,
    private_runs_res: Path,
    run_priv_res: Path,
    rel: str,
) -> Path:
    if not _is_safe_relpath(rel):
        raise RawError(
            "BAD_PATH",
            f"unsafe private manifest path {rel!r}",
            "repair the path in private/manifest.json or restore it from git",
        )
    cur = private
    for part in rel.split("/")[:-1]:
        cur = cur / part
        if cur.is_symlink():
            try:
                cur_res = cur.resolve()
            except OSError as exc:
                raise RawError(
                    "BAD_PATH",
                    f"unresolvable private path {rel!r}: {exc}",
                    "repair broken symlinks or paths in the private store before retrying",
                ) from exc
            if not cur_res.is_relative_to(private_res) or (
                cur_res != private_runs_res and not cur_res.is_relative_to(private_runs_res)
            ):
                raise RawError(
                    "BAD_PATH",
                    f"private path {rel!r} traverses symlink outside private store",
                    "remove escaping symlinks under private/runs/ before retrying",
                )
    fp = private / rel
    try:
        fp_res = fp.resolve()
    except OSError as exc:
        raise RawError(
            "BAD_PATH",
            f"unresolvable private path {rel!r}: {exc}",
            "repair broken symlinks or paths in the private store before retrying",
        ) from exc
    if not fp_res.is_relative_to(private_runs_res) or not fp_res.is_relative_to(run_priv_res):
        raise RawError(
            "BAD_PATH",
            f"private path {rel!r} escapes private runs directory",
            "repair the path in private/manifest.json or remove escaping symlinks",
        )
    return fp


def _load_private(private: Path) -> dict:
    p = private / "manifest.json"
    if p.exists():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RawError(
                "BAD_MANIFEST",
                f"private/manifest.json: {exc}",
                "repair private/manifest.json or restore it from git before ingesting",
            ) from exc
        if not isinstance(data, dict) or not isinstance(data.get("files"), list) or not isinstance(data.get("copies"), list):
            raise RawError(
                "BAD_MANIFEST",
                "private/manifest.json must contain files and copies lists",
                "restore private/manifest.json from git or repair its top-level 'files' and 'copies' arrays",
            )
        for i, entry in enumerate(data["files"]):
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str) or not entry["path"]:
                raise RawError(
                    "BAD_MANIFEST",
                    f"private/manifest.json: files[{i}] must be an object with string 'path'",
                    "repair the malformed files entry in private/manifest.json or restore it from git",
                )
            if not _is_safe_relpath(entry["path"]):
                raise RawError(
                    "BAD_PATH",
                    f"private/manifest.json: unsafe files[{i}].path {entry['path']!r}",
                    "repair unsafe paths in private/manifest.json or restore it from git",
                )
        for i, copy in enumerate(data["copies"]):
            if (
                not isinstance(copy, dict)
                or not isinstance(copy.get("location"), str) or not copy["location"]
                or not isinstance(copy.get("store"), str) or not copy["store"]
            ):
                raise RawError(
                    "BAD_MANIFEST",
                    f"private/manifest.json: copies[{i}] must be an object with 'store' and 'location'",
                    "repair the malformed copies entry in private/manifest.json or restore it from git",
                )
            if not _is_safe_relpath(copy["location"]):
                raise RawError(
                    "BAD_PATH",
                    f"private/manifest.json: unsafe copies[{i}].location {copy['location']!r}",
                    "repair unsafe copy locations in private/manifest.json or restore it from git",
                )
        return data
    return {"schema": PRIVATE_SCHEMA, "files": [], "copies": []}


def _save_private(private: Path, m: dict) -> None:
    m["files"].sort(key=lambda f: f["path"])
    m["copies"] = sorted(m["copies"], key=lambda c: (c["location"], c["store"]))
    _write_json_atomic(private / "manifest.json", m)


def _stage_copy(src: Path, dst: Path, sha: str) -> Path:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    _unlink_force(tmp)
    try:
        shutil.copy2(src, tmp)
        _make_writable(tmp)
        if sha256_file(tmp) != sha:
            raise RawError(
                "COPY_HASH",
                f"{dst.name} doesn't hash to its source",
                "the source file changed during copy or the destination disk errored; stop writers to the source and retry",
            )
        return tmp
    except BaseException:
        if tmp.exists():
            _unlink_force(tmp)
        raise


def _copy_checked(src: Path, dst: Path, sha: str) -> None:
    tmp = _stage_copy(src, dst, sha)
    try:
        if dst.exists():
            _make_writable(dst)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            _unlink_force(tmp)


def ingest_tree(source: Path, public: Path, private: Path, prefix: str, classify, *, exclude: tuple = (),
                link: bool = False, dry_run: bool = False, commit: str | None = None, update: bool = False,
                licence_for=None) -> dict:
    """Ingest every file under `source` as runs `<prefix>--<group>`. `classify(rel)` returns None for a public file
    or a reason from REASONS. Idempotent: a run whose manifest exists and matches is left alone; one that differs is
    refused, since its source changed after it was ingested, unless `update` replaces it."""
    _validate_name(prefix, "prefix")
    source = Path(source)
    if not source.is_dir():
        raise RawError("NO_SOURCE", f"{source} is not an existing directory",
                       "pass an existing source directory containing run outputs to ingest")
    if not (public / "store.json").is_file():
        raise RawError(
            "NOT_A_STORE",
            f"{public} is not an rnd-data checkout (no store.json)",
            "pass --public <path> or set $RND_DATA to an rnd-data checkout containing store.json",
        )
    if not (private / "README.md").is_file():
        raise RawError(
            "NOT_A_STORE",
            f"{private} is not an rnd-data-private checkout (no README.md)",
            "pass --private <path> or set $RND_DATA_PRIVATE to an rnd-data-private checkout containing README.md",
        )
    if not isinstance(commit, str) or not _COMMIT_RE.match(commit):
        raise RawError(
            "BAD_COMMIT",
            f"invalid rnd_commit {commit!r} (must match ^[0-9a-f]{{7,40}}$)",
            "pass a valid 7-40 character lowercase hex git commit SHA via commit=",
        )
    root = None if dry_run else store_root(public, "d")
    pm = _load_private(private)
    known_private = {f["path"] for f in pm["files"] if isinstance(f, dict) and isinstance(f.get("path"), str)}
    stats = {"runs": 0, "unchanged": 0, "public": 0, "private": 0, "blobs_linked": 0, "blobs_copied": 0,
             "blobs_present": 0, "bytes": 0}
    groups = plan_runs(source, exclude)
    is_run = run_dirs_of(groups)
    licence_for = licence_for or (lambda rel: None)
    public_res = public.resolve()
    private_res = private.resolve()
    public_runs_res = (public / "runs").resolve()
    private_runs_res = (private / "runs").resolve()

    staged = []
    seen_rids: dict[str, str] = {}
    for group, files in sorted(groups.items()):
        rid = run_id(f"{prefix}/{group}" if group != "." else prefix)
        if rid in (".", "..") or not SAFE_ID_RE.match(rid):
            raise RawError("BAD_NAME", f"invalid run id {rid!r} for group {group!r}",
                           "group folder names must use letters, digits, '.', '_' and '-'")
        if rid in seen_rids:
            raise RawError(
                "RUN_ID_COLLISION",
                f"groups {seen_rids[rid]!r} and {group!r} both map to run id {rid!r}",
                "rename one of the source directories so each group maps to a unique run id",
            )
        seen_rids[rid] = group
        run_pub_res = (public / "runs" / rid).resolve()
        run_priv_res = (private / "runs" / rid).resolve()
        if not run_pub_res.is_relative_to(public_runs_res) or not run_priv_res.is_relative_to(private_runs_res):
            raise RawError("BAD_NAME", f"run id {rid!r} escapes runs directory",
                           "rename the source group directory so its run id stays inside runs/")
        entries, copies, counted, private_rows = [], [], {}, []
        for rel in files:
            src = source / rel
            try:
                sha, size = sha256_file(src), src.stat().st_size
            except OSError as exc:
                raise RawError(
                    "UNREADABLE_FILE",
                    f"{rel}: cannot read source file ({exc})",
                    "check file permissions or unlock the file before ingesting",
                ) from exc
            inner = rel if group == "." else rel[len(group) + 1:]
            if not _is_safe_relpath(inner):
                raise RawError("BAD_PATH", f"{rel}: unsafe relative path {inner!r}",
                               "rename the file to a clean relative path without drive prefixes or traversal")
            reason = classify(rel)
            if reason is not None and reason not in REASONS:
                raise RawError("BAD_REASON", f"{rel}: {reason!r} is not one of {', '.join(REASONS)}",
                               f"use one of the allowed reasons: {', '.join(REASONS)}")
            if reason is None:
                lic = licence_for(rel)
                if not isinstance(lic, str) or not lic.strip():
                    raise RawError(
                        "MISSING_LICENCE",
                        f"{rel}: public file has no licence",
                        "pass a rules file with --rules (or licence_for) that assigns a non-empty licence to every public file",
                    )
                entries.append({"path": inner, "sha256": sha, "bytes": size, "tier": "T4",
                                "licence": lic, "visibility": "public"})
                store_, loc = ("rnd-data", f"runs/{rid}/files/{inner}") if size <= SMALL_LIMIT else ("d", blob_rel(sha))
                if store_ == "rnd-data" and not (public / loc).resolve().is_relative_to(public_res):
                    raise RawError("BAD_PATH", f"{loc} escapes public store",
                                   "ensure destination paths stay inside the public store directory")
                copies.append({"sha256": sha, "store": store_, "location": loc})
            else:
                if reason in LISTED_REASONS:
                    entries.append({"path": inner, "sha256": None, "bytes": size, "tier": "T4", "licence": None,
                                    "visibility": "private", "private_why": reason})
                else:
                    counted[reason] = counted.get(reason, 0) + 1
                ppath = f"runs/{rid}/{inner}"
                if not (private / ppath).resolve().is_relative_to(private_res):
                    raise RawError("BAD_PATH", f"{ppath} escapes private store",
                                   "ensure destination paths stay inside the private store directory")
                store_, loc = ("rnd-data-private", ppath) if size <= SMALL_LIMIT else ("d", blob_rel(sha))
                private_rows.append(({"path": ppath, "sha256": sha, "bytes": size, "reason": reason, "tagged": False},
                                     {"sha256": sha, "store": store_, "location": loc}, src, size))
        manifest = {"schema": RUN_SCHEMA, "id": rid, "kind": "run" if group in is_run else "collection",
                    "source": f"{prefix}/{group}" if group != "." else prefix,
                    "models": [], "licence_note": "generating models not yet recorded for this run",
                    "files": entries, "copies": copies, "private_files": dict(sorted(counted.items())),
                    "ingested": date.today().isoformat(), "rnd_commit": commit}
        _validate_run_manifest_or_raise(manifest, expected_id=rid)
        mpath = public / "runs" / rid / "manifest.json"
        updating = False
        if mpath.exists():
            try:
                old = json.loads(mpath.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise RawError(
                    "BAD_MANIFEST",
                    f"{mpath}: {exc}",
                    f"repair {mpath.name} or restore it from git before re-ingesting",
                ) from exc
            if isinstance(old, dict) and all(old.get(k) == manifest[k] for k in ("kind", "files", "copies", "private_files")):
                stats["unchanged"] += 1
                continue
            if not update:
                raise RawError("RUN_CHANGED", f"run {rid} was ingested before, and its source has changed since",
                               "compare the source with the manifest; pass --update to replace it (git keeps the old)")
            updating = True
        stats["updated" if updating else "runs"] = stats.get("updated" if updating else "runs", 0) + 1
        stats["public"] += sum(1 for e in entries if e["visibility"] == "public")
        stats["private"] += len(private_rows)
        stats["bytes"] += sum(r[3] for r in private_rows) + sum(e["bytes"] for e in entries if e["visibility"] == "public")
        staged.append((rid, group, mpath, manifest, updating, entries, copies, private_rows))

    if dry_run or not staged:
        return stats

    effective_known = set(known_private)
    for rid, _group, _mpath, _manifest, updating, _entries, _copies, _private_rows in staged:
        if updating:
            prefix_ = f"runs/{rid}/"
            effective_known = {p for p in effective_known if not p.startswith(prefix_)}

    pending_replacements = []
    group_actions = []
    try:
        for rid, group, mpath, manifest, updating, entries, copies, private_rows in staged:
            group_replacements = []
            for e, c in zip([e for e in entries if e["visibility"] == "public"], copies):
                src = source / (e["path"] if group == "." else f"{group}/{e['path']}")
                if c["store"] == "rnd-data":
                    dst = public / c["location"]
                    tmp = _stage_copy(src, dst, e["sha256"])
                    pending_replacements.append(tmp)
                    group_replacements.append((tmp, dst))
                else:
                    stats["blobs_" + _place_blob(src, e["sha256"], root, link)] += 1
            added_private = []
            for entry, copy, src, _size in private_rows:
                if entry["path"] in effective_known:
                    continue
                if copy["store"] == "rnd-data-private":
                    dst = private / copy["location"]
                    tmp = _stage_copy(src, dst, entry["sha256"])
                    pending_replacements.append(tmp)
                    group_replacements.append((tmp, dst))
                else:
                    stats["blobs_" + _place_blob(src, entry["sha256"], root, link)] += 1
                effective_known.add(entry["path"])
                added_private.append((entry, copy))
            group_actions.append((rid, mpath, manifest, updating, copies, group_replacements, added_private))
        for rid, _mpath, _manifest, updating, _copies, _group_replacements, _added_private in group_actions:
            if updating:
                run_priv_res = (private / "runs" / rid).resolve()
                prefix_ = f"runs/{rid}/"
                for f in pm["files"]:
                    if f["path"].startswith(prefix_):
                        _safe_private_run_path(private, private_res, private_runs_res, run_priv_res, f["path"])
    except BaseException:
        for tmp in pending_replacements:
            _unlink_force(tmp)
        raise

    for rid, mpath, manifest, updating, copies, group_replacements, added_private in group_actions:
        if updating:
            # The run's previous small files and private entries give way to the new ones; git keeps the old. Blobs are
            # content-addressed and shared, so they're never removed here.
            keep = {c["location"] for c in copies if c["store"] == "rnd-data"}
            staged_tmps = {tmp.resolve() for tmp, _ in group_replacements}
            files_dir = public / "runs" / rid / "files"
            if files_dir.is_dir():
                for p in sorted(files_dir.rglob("*"), reverse=True):
                    if p.is_file():
                        rel_loc = p.relative_to(public).as_posix()
                        if rel_loc not in keep and p.resolve() not in staged_tmps:
                            _unlink_force(p)
            run_priv_res = (private / "runs" / rid).resolve()
            prefix_ = f"runs/{rid}/"
            removed_entries = [f for f in pm["files"] if isinstance(f, dict) and isinstance(f.get("path"), str)
                               and f["path"].startswith(prefix_)]
            pm["files"] = [f for f in pm["files"]
                           if not (isinstance(f, dict) and isinstance(f.get("path"), str) and f["path"].startswith(prefix_))]
            for f in removed_entries:
                known_private.discard(f["path"])
                fp = _safe_private_run_path(private, private_res, private_runs_res, run_priv_res, f["path"])
                if fp.is_file() or fp.is_symlink():
                    _unlink_force(fp)
            pm["copies"] = [c for c in pm["copies"]
                            if not (isinstance(c, dict) and isinstance(c.get("location"), str) and c["location"].startswith(prefix_))]
            removed_blob_shas = {
                f["sha256"] for f in removed_entries
                if isinstance(f.get("sha256"), str)
                and isinstance(f.get("bytes"), int) and not isinstance(f.get("bytes"), bool)
                and f["bytes"] > SMALL_LIMIT
            }
        else:
            removed_blob_shas = set()
        for tmp, dst in group_replacements:
            if dst.exists():
                _make_writable(dst)
            os.replace(tmp, dst)
        existing_copy_keys = {
            (c.get("store"), c.get("location"), c.get("sha256"))
            for c in pm["copies"]
            if isinstance(c, dict)
        }
        for entry, copy in added_private:
            pm["files"].append(entry)
            key = (copy.get("store"), copy.get("location"), copy.get("sha256"))
            if key not in existing_copy_keys:
                pm["copies"].append(copy)
                existing_copy_keys.add(key)
            known_private.add(entry["path"])
        if removed_blob_shas:
            active_blob_shas = {
                rf["sha256"] for rf in pm["files"]
                if isinstance(rf, dict) and isinstance(rf.get("sha256"), str)
                and isinstance(rf.get("bytes"), int) and not isinstance(rf.get("bytes"), bool)
                and rf["bytes"] > SMALL_LIMIT
            }
            prune_shas = removed_blob_shas - active_blob_shas
            if prune_shas:
                pm["copies"] = [
                    c for c in pm["copies"]
                    if not (
                        isinstance(c, dict)
                        and c.get("store") == "d"
                        and c.get("sha256") in prune_shas
                        and c.get("location") == blob_rel(c["sha256"])
                    )
                ]
        deduped_copies = []
        seen_copy_keys = set()
        for c in pm["copies"]:
            if isinstance(c, dict):
                key = (c.get("store"), c.get("location"), c.get("sha256"))
                if key in seen_copy_keys:
                    continue
                seen_copy_keys.add(key)
            deduped_copies.append(c)
        pm["copies"] = deduped_copies
        manifest["ingested"] = date.today().isoformat()
        manifest["rnd_commit"] = commit
        _validate_run_manifest_or_raise(manifest, expected_id=rid)
        _write_json_atomic(mpath, manifest)
    _save_private(private, pm)
    return stats


def ingest_private(source: Path, private: Path, name: str, classify, *, pinned_text: str = "",
                   exclude: tuple = (), dry_run: bool = False) -> dict:
    """Copy the files under `source` that `classify(rel)` gives a reason into `private/<name>/` and list them.
    A file it returns None for is public, and is skipped here (it belongs in a public store).

    A note-type text file (TAG_COMMENTS) whose hash isn't pinned in `pinned_text` gets the private tag as its first
    line, and its entry keeps the original's hash as source_sha256. Data files, and any file whose hash is pinned,
    are stored byte-exact."""
    _validate_name(name, "name")
    source = Path(source)
    if not source.is_dir():
        raise RawError("NO_SOURCE", f"{source} is not an existing directory",
                       "pass an existing source directory of private files to ingest")
    if not (private / "README.md").is_file():
        raise RawError(
            "NOT_A_STORE",
            f"{private} is not an rnd-data-private checkout (no README.md)",
            "pass --private <path> or set $RND_DATA_PRIVATE to an rnd-data-private checkout containing README.md",
        )
    pm = _load_private(private)
    known = {f["path"] for f in pm["files"] if isinstance(f, dict) and isinstance(f.get("path"), str)}
    private_res = private.resolve()
    stats = {"private": 0, "public_skipped": 0, "tagged": 0, "pinned_untagged": 0, "data_untagged": 0, "excluded": 0}
    source_files, excluded_count = _iter_source_files(source, exclude)
    stats["excluded"] = excluded_count
    staged_writes = []
    for src, rel in source_files:
        reason = classify(rel)
        if reason is None:
            stats["public_skipped"] += 1
            continue
        if reason not in REASONS:
            raise RawError("BAD_REASON", f"{rel}: {reason!r} is not one of {', '.join(REASONS)}",
                           f"use one of the allowed reasons: {', '.join(REASONS)}")
        if not _is_safe_relpath(rel):
            raise RawError("BAD_PATH", f"{rel}: unsafe relative path",
                           "rename the file to a clean relative path without drive prefixes or traversal")
        path = f"private/{name}/{rel}"
        if not (private / path).resolve().is_relative_to(private_res):
            raise RawError("BAD_PATH", f"{path} escapes private store",
                           "ensure destination paths stay inside the private store directory")
        if path in known:
            raise RawError(
                "PRIVATE_EXISTS",
                f"{path} is already in the store",
                "nothing more was written; pass a distinct --as name or skip existing paths with --exclude",
            )
        try:
            raw = src.read_bytes()
        except OSError as exc:
            raise RawError(
                "UNREADABLE_FILE",
                f"{rel}: cannot read source file ({exc})",
                "check file permissions or unlock the file before ingesting",
            ) from exc
        sha = hashlib.sha256(raw).hexdigest()
        form = TAG_COMMENTS.get(src.suffix.lower())
        entry = {"path": path, "sha256": sha, "bytes": len(raw), "reason": reason}
        if layout.PRIVATE_TAG.encode() in raw:
            stored = raw
            entry["tagged"] = True
            stats["tagged"] += 1
        elif form and sha[:8] not in pinned_text:
            stored = (form.format(tag=layout.PRIVATE_TAG) + "\n").encode() + raw
            entry.update(sha256=hashlib.sha256(stored).hexdigest(), bytes=len(stored), source_sha256=sha, tagged=True)
            stats["tagged"] += 1
        else:
            stored = raw
            entry["tagged"] = False
            entry["untagged_why"] = ("its hash is pinned elsewhere, so its bytes must not change" if form
                                     else "a data file: the tag would change its bytes or how it parses")
            stats["pinned_untagged" if form else "data_untagged"] += 1
        stats["private"] += 1
        known.add(path)
        staged_writes.append((entry, {"sha256": entry["sha256"], "store": "rnd-data-private", "location": path},
                              private / path, stored))
    if not dry_run:
        for entry, copy, dst, stored in staged_writes:
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_name(dst.name + ".tmp")
            _unlink_force(tmp)
            try:
                tmp.write_bytes(stored)
                if dst.exists():
                    _make_writable(dst)
                os.replace(tmp, dst)
            finally:
                if tmp.exists():
                    _unlink_force(tmp)
            pm["files"].append(entry)
            pm["copies"].append(copy)
        _save_private(private, pm)
    return stats


class Problem(str):
    """A verify problem: its text (what `rnd raw verify` prints), plus a stable rule code and a redacted place for
    `--json`. The place is a public path (with a line), or a manifest id with an index: never a hash, the matched text
    or a content-private file's name. It is a str, so every caller that printed problems still works."""

    def __new__(cls, rule: str, where: str, text: str):
        p = super().__new__(cls, text)
        p.rule, p.where = rule, where
        return p


# rnd-data's own pages that name the private tag to explain it (README, SECURITY.md, the handbook). Exact paths.
TAG_DOCS = ("README.md", "SECURITY.md", "site/src/content/docs/handbook/private-files.md",
            "site/src/content/docs/handbook/verifying.md")
DOC_SUFFIXES = (".md", ".mdx", ".txt", ".yml", ".yaml", ".toml", ".ts", ".mjs", ".js", ".astro", ".css", ".html", ".sh",
                ".py")


def _lines_matching(path: Path, pattern, *, raise_on_error: bool = False) -> list[int]:
    """Line numbers where `pattern` matches. Only the numbers are reported, never the text: it may be the leak."""
    if pattern is layout.HOME_PATH_RE:
        matcher = layout.has_home_path
    elif pattern is layout.MACHINE_PATH_RE:
        matcher = layout.has_machine_path
    else:
        matcher = pattern.search
    hits = []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            for i, line in enumerate(f, 1):
                if matcher(line.rstrip("\r\n")):
                    hits.append(i)
    except OSError:
        if raise_on_error:
            raise
        return []
    return hits


def _scan_public_file(
    path: Path,
    *,
    tag: bytes | None,
    markers: list[tuple[bytes, str]],
    check_machine: bool,
) -> tuple[bool, list[str], list[int], list[int]]:
    """Scan `path` once in binary chunks for exact byte markers and prefiltered line regex matches."""
    check_tag = bool(tag)
    pending_markers = [(mk, name) for mk, name in markers if mk]
    marker_lens = [len(mk) for mk, _ in pending_markers]
    if check_tag:
        marker_lens.append(len(tag))
    keep_tail = max(max(marker_lens, default=0) - 1, 0)
    tail = b""
    found_tag = False
    found_marker_names: set[str] = set()
    home_hits: list[int] = []
    machine_hits: list[int] = []
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    pending = ""
    prev_cr = False
    line_no = 0
    chunk_bytes = layout.SCAN_CHUNK_BYTES

    def _scan_lines(block: str, lines: list[str]) -> None:
        nonlocal line_no
        if not lines:
            return
        folded = block.casefold()
        block_has_home = "users" in folded or "home" in folded
        if not block_has_home and not check_machine:
            line_no += len(lines)
            return
        for line in lines:
            line_no += 1
            if block_has_home and layout.has_home_path(line):
                home_hits.append(line_no)
            if check_machine and layout.has_machine_path(line):
                machine_hits.append(line_no)

    def _feed_text(text: str) -> None:
        nonlocal pending, prev_cr
        if not text:
            return
        if prev_cr and text.startswith("\n"):
            text = text[1:]
            prev_cr = False
            if not text:
                return
        prev_cr = text.endswith("\r")
        norm = text.replace("\r\n", "\n").replace("\r", "\n")
        block = pending + norm
        parts = block.split("\n")
        pending = parts.pop()
        _scan_lines(block, parts)

    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(chunk_bytes), b""):
            if (check_tag and not found_tag) or pending_markers:
                window = tail + chunk
                if check_tag and not found_tag and tag in window:
                    found_tag = True
                if pending_markers:
                    remaining = []
                    for mk, name in pending_markers:
                        if mk in window:
                            found_marker_names.add(name)
                        else:
                            remaining.append((mk, name))
                    pending_markers = remaining
                if ((check_tag and not found_tag) or pending_markers) and keep_tail:
                    tail = window[-keep_tail:]
                else:
                    tail = b""

            _feed_text(decoder.decode(chunk, final=False))

    _feed_text(decoder.decode(b"", final=True))
    if pending:
        _scan_lines(pending, [pending])

    ordered_markers = [name for _, name in markers if name in found_marker_names]
    return found_tag, ordered_markers, home_hits, machine_hits


def _public_tree_problems(public: Path, manifests: list[dict], *, run: str | None = None) -> list[str]:
    """What only the public tree can show (rnd-data protection, Argon round 1, F1-F4):
    - under runs/: a file no manifest names, a git file over SMALL_LIMIT, a content marker;
    - anywhere: the private tag (except the pages that explain it), a private-looking name, a home-directory path;
    - outside raw run files: a drive or mount path, in manifests, store.json, the docs and the workflows.

    When `run` is given, scans only files under `runs/<run>/`.

    Raw run files (logs, scripts) may carry drive and WSL mount paths (`/mnt/e/...`): they show a folder layout, not a
    person, and the receipts rules publish them. A home-directory path names a person, so it fails everywhere.
    Problems name the file and line, never the matched text."""
    problems = []
    named = {
        c["location"]
        for m in manifests if isinstance(m, dict) and isinstance(m.get("copies"), list)
        for c in m["copies"]
        if isinstance(c, dict) and c.get("store") == "rnd-data" and isinstance(c.get("location"), str)
    }
    named |= {f"runs/{m.get('id')}/manifest.json" for m in manifests if isinstance(m, dict)}
    tag = layout.PRIVATE_TAG.encode()
    markers = [(x.encode(), x) for x in layout.CONTENT_MARKERS]
    run_prefix = f"runs/{run}/" if run else None
    for rel in layout.library_files(public):
        if run_prefix and not rel.startswith(run_prefix):
            continue
        p = public / rel
        in_runs = rel.startswith("runs/")
        unreadable_reported = False
        if in_runs and rel not in named:
            problems.append(Problem("UNNAMED_FILE", rel, f"{rel}: under runs/ but named by no manifest"))
        if in_runs and not rel.endswith("/manifest.json"):
            try:
                if p.stat().st_size > SMALL_LIMIT:
                    problems.append(Problem("OVERSIZE_GIT_FILE", rel,
                                            f"{rel}: over {SMALL_LIMIT // 1024} KB in git; a larger file belongs in the blob store"))
            except OSError as exc:
                problems.append(Problem("UNREADABLE_FILE", rel, f"{rel}: cannot stat file ({exc})"))
                unreadable_reported = True
        if layout.private_name(rel):
            problems.append(Problem("PRIVATE_NAME", rel,
                                    f"{rel}: the name looks private (blind, sealed, gold key, item text, review items)"))
        if unreadable_reported:
            continue
        raw_run_file = in_runs and not rel.endswith("/manifest.json")
        check_machine = not raw_run_file and (
            rel == "store.json" or rel.endswith("/manifest.json") or rel.endswith(DOC_SUFFIXES)
        )
        try:
            found_tag, found_markers, home_hits, machine_hits = _scan_public_file(
                p,
                tag=None if rel in TAG_DOCS else tag,
                markers=markers if in_runs else [],
                check_machine=check_machine,
            )
            if found_tag:
                problems.append(Problem("PRIVATE_TAG", rel, f"{rel}: carries the private tag"))
            for name in found_markers:
                problems.append(Problem("CONTENT_MARKER", rel, f"{rel}: carries a content marker ({name})"))
            for n in home_hits:
                problems.append(Problem("HOME_PATH", f"{rel}:{n}", f"{rel}:{n}: a home-directory path"))
            for n in machine_hits:
                problems.append(Problem("MACHINE_PATH", f"{rel}:{n}", f"{rel}:{n}: a drive or machine path"))
        except OSError as exc:
            problems.append(Problem("UNREADABLE_FILE", rel, f"{rel}: cannot read file ({exc})"))
    return problems


def _public_copy_problems(m: dict) -> list[str]:
    """F2: a public manifest's copies may name only its public files' hashes, never the private companion or a private
    entry's path. Ingest never writes such a copy; a hand-edited or damaged manifest could."""
    rid = m.get("id")
    files = m.get("files") if isinstance(m.get("files"), list) else []
    copies = m.get("copies") if isinstance(m.get("copies"), list) else []
    public_hashes = {
        f["sha256"] for f in files
        if isinstance(f, dict) and f.get("visibility") == "public" and isinstance(f.get("sha256"), str) and f["sha256"]
    }
    private_locs = {
        f"runs/{rid}/files/{f.get('path')}" for f in files
        if isinstance(f, dict) and f.get("visibility") == "private" and isinstance(f.get("path"), str)
    }
    out = []
    for i, c in enumerate(copies):
        if not isinstance(c, dict):
            continue
        if c.get("store") == "rnd-data-private":
            out.append(Problem("COPY_NAMES_COMPANION", f"{rid}/copies[{i}]", f"{rid}: copies[{i}] names the private companion"))
        elif isinstance(c.get("sha256"), str) and c["sha256"] not in public_hashes:
            out.append(Problem("COPY_HASH_NOT_PUBLIC", f"{rid}/copies[{i}]",
                               f"{rid}: copies[{i}] carries a hash that isn't a public file's"))
        if isinstance(c.get("location"), str) and c["location"] in private_locs:
            out.append(Problem("COPY_AT_PRIVATE_PATH", f"{rid}/copies[{i}]",
                               f"{rid}: copies[{i}] points at a private entry's path"))
    return out


HEX64_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")


def _private_copy_problems(m: dict, mid: str) -> list[str]:
    """Offline structural checks on rnd-data-private/manifest.json copies[] (runs before store-root lookup):
    - any copy whose sha256 is absent from files[];
    - any duplicate (store, location, sha256) tuple.
    Redacted: never prints a hash or a private location."""
    files = m.get("files") if isinstance(m.get("files"), list) else []
    copies = m.get("copies") if isinstance(m.get("copies"), list) else []
    file_hashes = {
        f["sha256"] for f in files
        if isinstance(f, dict) and isinstance(f.get("sha256"), str) and f["sha256"]
    }
    seen: set[tuple[str, str, str]] = set()
    out: list[str] = []
    for i, c in enumerate(copies):
        if not isinstance(c, dict):
            continue
        store_name = c.get("store")
        loc = c.get("location")
        c_sha = c.get("sha256")
        if not (isinstance(store_name, str) and store_name and isinstance(loc, str) and loc
                and isinstance(c_sha, str) and c_sha):
            continue
        if c_sha not in file_hashes:
            out.append(Problem("PRIVATE_ORPHAN_COPY", f"{mid}/copies[{i}]",
                               f"{mid}: copies[{i}] has no matching entry in files[]"))
        key = (store_name, loc, c_sha)
        if key in seen:
            out.append(Problem("PRIVATE_DUPLICATE_COPY", f"{mid}/copies[{i}]",
                               f"{mid}: copies[{i}] duplicates an earlier copy entry"))
        else:
            seen.add(key)
    return out


def _cross_repo_problems(
    public: Path,
    public_manifests: list[tuple[str, dict]],
    private_manifest: dict,
    *,
    run: str | None = None,
) -> list[str]:
    """Cross-repo privacy and parity checks between rnd-data and rnd-data-private:
    - public manifest entries >= MIN_PRIVATE_MATCH_BYTES whose sha256 appears in rnd-data-private;
    - 64-hex private-only SHA-256 tokens embedded in public text files under runs/*/files/;
    - parity between public visibility=='private' placeholders / private_files counts and private runs/<id>/ entries.
    Redacted: never prints matched hashes or content-private file names."""
    p_files = private_manifest.get("files")
    if not isinstance(p_files, list):
        return []
    private_hashes: set[str] = set()
    priv_by_run: dict[str, list[dict]] = {}
    for pf in p_files:
        if not isinstance(pf, dict):
            continue
        for key in ("sha256", "source_sha256"):
            h = pf.get(key)
            if isinstance(h, str) and h:
                private_hashes.add(h.lower())
        ppath = pf.get("path")
        if isinstance(ppath, str) and ppath.startswith("runs/"):
            parts = ppath.split("/", 2)
            if len(parts) == 3:
                priv_by_run.setdefault(parts[1], []).append(pf)

    problems: list[str] = []
    public_hashes: set[str] = set()
    public_ids: set[str] = set()

    for mid, m in public_manifests:
        public_ids.add(mid)
        m_files = m.get("files") if isinstance(m.get("files"), list) else []
        pub_listed: dict[str, tuple[object, object]] = {}
        for i, e in enumerate(m_files):
            if not isinstance(e, dict):
                continue
            vis = e.get("visibility")
            if vis == "public":
                sha = e.get("sha256")
                sz = e.get("bytes")
                if isinstance(sha, str) and sha:
                    sha_low = sha.lower()
                    public_hashes.add(sha_low)
                    if (
                        isinstance(sz, int)
                        and not isinstance(sz, bool)
                        and sz >= layout.MIN_PRIVATE_MATCH_BYTES
                        and sha_low in private_hashes
                    ):
                        epath = e.get("path") if isinstance(e.get("path"), str) else f"files[{i}]"
                        problems.append(Problem("PRIVATE_HASH_OVERLAP", f"{mid}/files[{i}]",
                                                f"{mid}: {epath} matches a hash in rnd-data-private"))
            elif vis == "private":
                epath = e.get("path")
                if isinstance(epath, str):
                    pub_listed[epath] = (e.get("bytes"), e.get("private_why"))

        actual_priv = priv_by_run.get(mid, [])
        actual_listed: dict[str, tuple[object, object]] = {}
        actual_counted: dict[str, int] = {}
        prefix_len = len(f"runs/{mid}/")
        for pf in actual_priv:
            reason = pf.get("reason")
            if reason in LISTED_REASONS:
                inner = pf["path"][prefix_len:]
                actual_listed[inner] = (pf.get("bytes"), reason)
            elif isinstance(reason, str):
                actual_counted[reason] = actual_counted.get(reason, 0) + 1
        if pub_listed != actual_listed:
            problems.append(Problem("PRIVATE_LIST_MISMATCH", f"{mid}/files",
                                    f"{mid}: private file placeholders do not match rnd-data-private"))
        raw_counted = m.get("private_files")
        pub_counted = (
            {k: v for k, v in raw_counted.items() if v}
            if isinstance(raw_counted, dict)
            else {}
        )
        if pub_counted != actual_counted:
            problems.append(Problem("PRIVATE_COUNT_MISMATCH", f"{mid}/private_files",
                                    f"{mid}: private_files counts do not match rnd-data-private"))

    if run is None:
        for rid in sorted(priv_by_run):
            if rid not in public_ids:
                problems.append(Problem("PRIVATE_ORPHAN_RUN", f"runs/{rid}",
                                        f"runs/{rid}: present in rnd-data-private but has no public manifest"))

    private_only_hashes = private_hashes - public_hashes
    if private_only_hashes:
        for mid, _m in public_manifests:
            files_dir = public / "runs" / mid / "files"
            if not files_dir.is_dir():
                continue
            for p in sorted(files_dir.rglob("*")):
                if not p.is_file():
                    continue
                rel = p.relative_to(public).as_posix()
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as fh:
                        for lineno, line in enumerate(fh, 1):
                            if any(tok.lower() in private_only_hashes for tok in HEX64_RE.findall(line)):
                                problems.append(Problem("PRIVATE_HASH_REF", f"{rel}:{lineno}",
                                                        f"{rel}:{lineno}: references a private-only hash"))
                except OSError as exc:
                    problems.append(Problem("UNREADABLE_FILE", rel, f"{rel}: cannot read file ({exc})"))
    return problems


def verify(public: Path, private: Path | None = None, *, deep: bool = False, run: str | None = None,
           public_only: bool = False, require_private: bool = False, skipped: dict | None = None,
           report: dict | None = None) -> list[str]:
    """Problems with the stores. Every git copy is re-hashed; a blob is checked by size, and re-hashed with `deep`.

    The public tree's own rules (see `_public_tree_problems`) always run, scoped to `runs/<run>/` when `run` is given.
    With `public_only` (what a public clone such as CI can check), the blob store and the private companion are
    skipped, and counted per store into `skipped`. With `require_private`, a missing private companion directory or
    missing `manifest.json` fails closed.

    With `report`, the dict is filled with what was checked: counts (manifests, public git files, declared blobs
    checked) and the sorted list of public git files re-hashed. That, with the problems' rule codes, is `--json`'s
    shape, shared with rnd-data's own verifier so the two can be compared file for file."""
    problems, roots, missing_stores = [], {}, set()
    report = {} if report is None else report
    checked, blobs_checked, n_manifests = set(), 0, 0
    skipped = {} if skipped is None else skipped
    if not (public / "store.json").is_file():
        report.update(_report(n_manifests, checked, blobs_checked))
        return [Problem("NOT_A_STORE", "public", f"{public} is not an rnd-data checkout (no store.json)")]
    if not public_only:
        if require_private and (private is None or not private.is_dir()):
            report.update(_report(n_manifests, checked, blobs_checked))
            where_priv = str(private) if private is not None else "rnd-data-private"
            return [Problem("MISSING_PRIVATE", "private", f"{where_priv} is missing (rnd-data-private checkout required)")]
        if private is not None and not (private / "README.md").is_file():
            report.update(_report(n_manifests, checked, blobs_checked))
            return [Problem("NOT_A_STORE", "private", f"{private} is not an rnd-data-private checkout (no README.md)")]
        if require_private and private is not None and not (private / "manifest.json").is_file():
            report.update(_report(n_manifests, checked, blobs_checked))
            return [Problem("MISSING_PRIVATE_MANIFEST", "private", f"{private / 'manifest.json'} is missing")]
    targets = []
    manifests = sorted((public / "runs").glob("*/manifest.json")) if (public / "runs").is_dir() else []
    if run:
        manifests = [m for m in manifests if m.parent.name == run]
        if not manifests:
            report.update(_report(n_manifests, checked, blobs_checked))
            return [Problem("NO_RUN", run, f"no run {run!r} in this store")]
    targets += [(m, public) for m in manifests]
    if public_only:
        private = None
    loaded = []
    for mpath in manifests:
        try:
            loaded.append(json.loads(mpath.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            pass  # reported below, with the other manifest problems
    problems += _public_tree_problems(public, loaded, run=run)
    if private is not None and not run and (private / "manifest.json").exists():
        targets.append((private / "manifest.json", private))
    parsed_public: list[tuple[str, dict]] = []
    parsed_private: dict | None = None
    resolved_bases: dict[Path, Path] = {}

    def _resolve_base(base_path: Path) -> Path:
        cached = resolved_bases.get(base_path)
        if cached is None:
            cached = base_path.resolve()
            resolved_bases[base_path] = cached
        return cached
    for mpath, base in targets:
        try:
            m = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems.append(Problem("BAD_MANIFEST", mpath.parent.name, f"{mpath.name}: not valid JSON ({exc})"))
            continue
        if not isinstance(m, dict):
            problems.append(Problem("BAD_MANIFEST", mpath.parent.name, f"{mpath.name}: manifest must be a JSON object"))
            continue
        if base == public:
            n_manifests += 1
        mid = m.get("id") if isinstance(m.get("id"), str) and m.get("id") else mpath.parent.name
        if base == public:
            parsed_public.append((mid, m))
        elif base == private:
            parsed_private = m
        schema_problems = _validate_run_manifest(m, expected_id=mpath.parent.name) if base == public else []
        schema_priv_hash_places = {getattr(p, "where", "") for p in schema_problems if getattr(p, "rule", "") == "PRIVATE_HASH"}
        problems.extend(schema_problems)
        m_files = m.get("files", [])
        if not isinstance(m_files, list):
            if base != public:
                problems.append(Problem("BAD_MANIFEST", mid, f"{mid}: files must be a list"))
            m_files = []
        sizes = {}
        for i, e in enumerate(m_files):
            if not isinstance(e, dict):
                if base != public:
                    problems.append(Problem("BAD_MANIFEST", f"{mid}/files[{i}]", f"{mid}: files[{i}] must be an object"))
                continue
            if e.get("visibility") == "private" and e.get("sha256"):
                priv_place = f"{mid}/files[{i}]"
                if priv_place not in schema_priv_hash_places:
                    epath = e.get("path") if isinstance(e.get("path"), str) else f"files[{i}]"
                    problems.append(Problem("PRIVATE_HASH", priv_place,
                                            f"{mid}: {epath} is private but its hash is published"))
            if (
                isinstance(e.get("sha256"), str)
                and isinstance(e.get("bytes"), int)
                and not isinstance(e.get("bytes"), bool)
            ):
                sizes[e["sha256"]] = e["bytes"]
        if base == public:
            problems += _public_copy_problems(m)
        elif base == private:
            problems += _private_copy_problems(m, mid)
        m_copies = m.get("copies", [])
        if not isinstance(m_copies, list):
            if base != public:
                problems.append(Problem("BAD_MANIFEST", mid, f"{mid}: copies must be a list"))
            m_copies = []
        for i, c in enumerate(m_copies):
            if not isinstance(c, dict):
                problems.append(Problem("BAD_MANIFEST", f"{mid}/copies[{i}]", f"{mid}: copies[{i}] must be an object"))
                continue
            store_name = c.get("store")
            loc = c.get("location")
            c_sha = c.get("sha256")
            if not isinstance(store_name, str) or not store_name or not isinstance(loc, str) or not loc:
                problems.append(Problem("BAD_MANIFEST", f"{mid}/copies[{i}]", f"{mid}: copies[{i}] missing store or location"))
                continue
            if store_name in (".", "..") or not SAFE_ID_RE.match(store_name):
                problems.append(Problem("BAD_PATH", f"{mid}/copies[{i}]", f"{mid}: invalid store {store_name!r}"))
                continue
            where = f"{mid}: {loc}"
            if not _is_safe_relpath(loc):
                problems.append(Problem("BAD_PATH", f"{mid}/copies[{i}]", f"{mid}: invalid copy location"))
                continue
            if not isinstance(c_sha, str) or not c_sha:
                problems.append(Problem("BAD_MANIFEST", f"{mid}/copies[{i}]", f"{mid}: copies[{i}] missing sha256"))
                continue
            if public_only and store_name != "rnd-data":
                skipped[store_name] = skipped.get(store_name, 0) + 1
                continue
            if store_name in ("rnd-data", "rnd-data-private"):
                target_base = public if store_name == "rnd-data" else (private or base)
                p = target_base / loc
                try:
                    p_res = p.resolve()
                    base_res = _resolve_base(target_base)
                except OSError as exc:
                    problems.append(Problem("BAD_PATH", f"{mid}/copies[{i}]", f"{where}: {exc}"))
                    continue
                if not p_res.is_relative_to(base_res):
                    problems.append(Problem("PATH_ESCAPE", f"{mid}/copies[{i}]", f"{mid}: copy location escapes store {store_name}"))
                    continue
                if store_name == "rnd-data" and base == public:
                    checked.add(loc)
                if not p_res.is_file():
                    problems.append(Problem("MISSING", loc, f"{where}: missing"))
                else:
                    try:
                        actual_sha = sha256_file(p_res)
                    except OSError as exc:
                        problems.append(Problem("UNREADABLE_FILE", loc, f"{where}: cannot read ({exc})"))
                    else:
                        if actual_sha != c_sha:
                            problems.append(Problem("HASH_DIFFERS", loc, f"{where}: hash differs"))
                continue
            if store_name in missing_stores:
                continue
            if store_name not in roots:
                try:
                    root_path = store_root(public, store_name)
                except RawError as exc:
                    missing_stores.add(store_name)
                    msg = f"{exc} (hint: {exc.hint})" if exc.hint else str(exc)
                    problems.append(Problem(exc.code, store_name, msg))
                    continue
                roots[store_name] = root_path
            target_base = roots[store_name]
            p = target_base / loc
            try:
                p_res = p.resolve()
                base_res = _resolve_base(target_base)
            except OSError as exc:
                problems.append(Problem("BAD_PATH", f"{mid}/copies[{i}]", f"{where}: {exc}"))
                continue
            if not p_res.is_relative_to(base_res):
                problems.append(Problem("PATH_ESCAPE", f"{mid}/copies[{i}]", f"{mid}: copy location escapes store {store_name}"))
                continue
            blobs_checked += 1
            if not p_res.is_file():
                problems.append(Problem("BLOB_MISSING", loc, f"{where}: missing from store {store_name}"))
                continue
            try:
                st_size = p_res.stat().st_size
            except OSError as exc:
                problems.append(Problem("BLOB_MISSING", loc, f"{where}: {exc}"))
                continue
            expected_size = sizes.get(c_sha)
            if expected_size is None:
                problems.append(Problem("BAD_MANIFEST", f"{mid}/copies[{i}]", f"{where}: no declared byte size for sha256 in files[]"))
                continue
            if st_size != expected_size:
                problems.append(Problem("SIZE_DIFFERS", loc, f"{where}: size differs"))
            elif deep:
                try:
                    actual_sha = sha256_file(p_res)
                except OSError as exc:
                    problems.append(Problem("UNREADABLE_FILE", loc, f"{where}: cannot read ({exc})"))
                else:
                    if actual_sha != c_sha:
                        problems.append(Problem("HASH_DIFFERS", loc, f"{where}: hash differs"))
    if private is not None and not public_only:
        if parsed_private is None and run and (private / "manifest.json").exists():
            try:
                pm_data = json.loads((private / "manifest.json").read_text(encoding="utf-8"))
                if isinstance(pm_data, dict):
                    parsed_private = pm_data
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                pass
        if parsed_private is not None:
            problems += _cross_repo_problems(public, parsed_public, parsed_private, run=run)
    report.update(_report(n_manifests, checked, blobs_checked))
    return problems


def _report(n_manifests: int, checked: set, blobs_checked: int) -> dict:
    return {"counts": {"manifests": n_manifests, "public_git_files": len(checked),
                       "declared_blobs_checked": blobs_checked},
            "checked": sorted(checked)}


def as_json(problems: list, report: dict, skipped: dict, *, public_only: bool) -> dict:
    """`rnd raw verify --json`: the shape rnd-data's verifier defines (counts, the checked list, problems as
    {rule, where}), plus what was skipped and the verdict."""
    return {"schema": "rnd-data-verify/v1", "public_only": public_only, "ok": not problems,
            **report, "skipped": dict(sorted(skipped.items())),
            "problems": [{"rule": getattr(p, "rule", "UNKNOWN"), "where": getattr(p, "where", "")} for p in problems]}


def relicense(public: Path, rules: dict, prefix: str, *, dry_run: bool = False) -> dict:
    """Reapply a rules file's `licences` to the manifests of runs ingested under `prefix`, in place.

    Only the `licence` field of public entries changes; every other field, and every file, stays as it is. A file is
    matched by its path under the ingest's source root, as `rnd raw ingest` matched it. Idempotent."""
    _validate_name(prefix, "prefix")
    _, licence_for = rules_classifier(rules, Path("."), {})
    stats = {"manifests": 0, "changed_manifests": 0, "files_changed": 0, "files_public": 0}
    planned_writes: list[tuple[Path, dict]] = []
    for mpath in sorted((public / "runs").glob("*/manifest.json")) if (public / "runs").is_dir() else []:
        manifest_hint = f"run `rnd raw verify` and repair or restore {mpath.name} from git before relicensing"
        try:
            m = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RawError("BAD_MANIFEST", f"{mpath}: {exc}", manifest_hint) from exc
        if not isinstance(m, dict):
            raise RawError("BAD_MANIFEST", f"{mpath}: manifest must be a JSON object", manifest_hint)
        source = m.get("source", "")
        if not isinstance(source, str):
            raise RawError("BAD_MANIFEST", f"{mpath}: 'source' must be a string", manifest_hint)
        if source != prefix and not source.startswith(prefix + "/"):
            continue
        stats["manifests"] += 1
        base = source[len(prefix) + 1:]
        files = m.get("files", [])
        if not isinstance(files, list):
            raise RawError("BAD_MANIFEST", f"{mpath}: 'files' must be a list", manifest_hint)
        changed = 0
        for i, e in enumerate(files):
            if not isinstance(e, dict):
                raise RawError("BAD_MANIFEST", f"{mpath}: files[{i}] must be an object", manifest_hint)
            if e.get("visibility") != "public":
                continue
            epath = e.get("path")
            if not isinstance(epath, str) or not epath:
                raise RawError("BAD_MANIFEST", f"{mpath}: files[{i}].path must be a non-empty string", manifest_hint)
            stats["files_public"] += 1
            new = licence_for(f"{base}/{epath}" if base else epath)
            if not isinstance(new, str) or not new.strip():
                raise RawError(
                    "MISSING_LICENCE",
                    f"{mpath}: public entry {epath!r} has no matching licence",
                    "add a matching licence rule to the rules file before relicensing",
                )
            if new != e.get("licence"):
                e["licence"] = new
                changed += 1
        if changed:
            _validate_run_manifest_or_raise(m, expected_id=mpath.parent.name)
            stats["changed_manifests"] += 1
            stats["files_changed"] += changed
            planned_writes.append((mpath, m))
    if not stats["manifests"]:
        raise RawError("NO_RUNS", f"no manifest in {public / 'runs'} came from {prefix!r}",
                       "the prefix is the first part of a manifest's source, e.g. receipts or rnd-watch")
    if not dry_run:
        for mpath, m in planned_writes:
            _validate_run_manifest_or_raise(m, expected_id=mpath.parent.name)
            _write_json_atomic(mpath, m)
    return stats
