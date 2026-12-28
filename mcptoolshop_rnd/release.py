"""Micro version bumps for a library that changes daily.

Versions have five segments, MAJOR.MINOR.PATCH.MICRO.NANO:
  - MAJOR / MINOR / PATCH: the rnd tool itself (semver meaning);
  - MICRO: a structural library change (a new experiment, catalogue or instrument family);
  - NANO: an ordinary library update (entries filed or revised, results added).
A bump raises one segment and resets the ones after it. `1.0.0` reads as `1.0.0.0.0`.
"""

import contextlib
import os
import re
import secrets
import subprocess
import tempfile
from datetime import date
from pathlib import Path

from . import frontmatter

LEVELS = ("major", "minor", "patch", "micro", "nano")
VERSION_RE = re.compile(r'^__version__ = "([^"]+)"', re.M)
CHANGELOG_HEADING_RE = re.compile(r"^## \[([^\]]+)\]", re.M)
LIBRARY_DIRS = ("entries", "instruments", "questions", "experiments", "catalogs")
CHANGES_DIR = "changes"
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SLUG_RE = re.compile(r"[^a-z0-9]+")
GIT_TIMEOUT_SECONDS = 60


class ReleaseError(Exception):
    def __init__(self, code, message, hint=""):
        super().__init__(message)
        self.code, self.hint = code, hint


def parse(version):
    parts = version.split(".")
    if not 1 <= len(parts) <= 5 or not all(p.isascii() and p.isdigit() for p in parts):
        raise ReleaseError(
            "BAD_VERSION",
            f"version {version!r} is not 1 to 5 dot-separated numbers",
            "set __version__ in mcptoolshop_rnd/__init__.py to e.g. '1.0.0'",
        )
    return [int(p) for p in parts] + [0] * (5 - len(parts))


def bump(version, level="nano"):
    if level not in LEVELS:
        raise ReleaseError(
            "BAD_LEVEL",
            f"level {level!r} is not one of {', '.join(LEVELS)}",
            f"pass one of: {', '.join(LEVELS)}",
        )
    v = parse(version)
    i = LEVELS.index(level)
    v[i] += 1
    v[i + 1:] = [0] * (4 - i)
    return ".".join(map(str, v))


def read_version(root):
    p = Path(root) / "mcptoolshop_rnd" / "__init__.py"
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(
            "BAD_VERSION",
            f"cannot read mcptoolshop_rnd/__init__.py: {exc}",
            "ensure mcptoolshop_rnd/__init__.py exists and is UTF-8 encoded",
        ) from exc
    m = VERSION_RE.search(text)
    if not m:
        raise ReleaseError(
            "BAD_VERSION",
            "mcptoolshop_rnd/__init__.py has no __version__ line",
            'add `__version__ = "1.0.0"` to mcptoolshop_rnd/__init__.py',
        )
    return m.group(1)


def _encode_matching_eol(path: Path, text: str) -> bytes:
    eol = "\r\n" if path.is_file() and b"\r\n" in path.read_bytes() else "\n"
    return text.replace("\r\n", "\n").replace("\n", eol).encode("utf-8")


def _stage_temp_bytes(path: Path, data: bytes) -> Path:
    fd, tmp_str = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_str)
    fh = os.fdopen(fd, "wb")
    try:
        try:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        finally:
            with contextlib.suppress(OSError):
                fh.close()
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise
    return tmp_path


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    tmp_path = _stage_temp_bytes(path, data)
    try:
        os.replace(tmp_path, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise


def _atomic_write_many(pairs: list[tuple[Path, bytes]]) -> None:
    """Stage all temp files with fsync first, then atomically replace each with rollback on failure."""
    if not pairs:
        return
    if len(pairs) == 1:
        _atomic_write_bytes(pairs[0][0], pairs[0][1])
        return
    staged: list[tuple[Path, Path, bytes | None]] = []
    try:
        for path, data in pairs:
            orig_bytes = path.read_bytes() if path.is_file() else None
            tmp_path = _stage_temp_bytes(path, data)
            staged.append((path, tmp_path, orig_bytes))
    except BaseException:
        for _, tmp_path, _ in staged:
            with contextlib.suppress(OSError):
                tmp_path.unlink()
        raise

    replaced: list[tuple[Path, bytes | None]] = []
    try:
        for path, tmp_path, orig_bytes in staged:
            os.replace(tmp_path, path)
            replaced.append((path, orig_bytes))
    except BaseException:
        replaced_paths = {p for p, _ in replaced}
        for path, tmp_path, _ in staged:
            if path not in replaced_paths:
                with contextlib.suppress(OSError):
                    tmp_path.unlink()
        for path, orig_bytes in reversed(replaced):
            with contextlib.suppress(OSError):
                if orig_bytes is None:
                    path.unlink()
                else:
                    _atomic_write_bytes(path, orig_bytes)
        raise


def _updated_version_text(root, new):
    p = Path(root) / "mcptoolshop_rnd" / "__init__.py"
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(
            "BAD_VERSION",
            f"cannot read mcptoolshop_rnd/__init__.py: {exc}",
            "ensure mcptoolshop_rnd/__init__.py exists and is UTF-8 encoded",
        ) from exc
    return VERSION_RE.sub(f'__version__ = "{new}"', text)


def write_version(root, new):
    p = Path(root) / "mcptoolshop_rnd" / "__init__.py"
    _atomic_write_bytes(p, _encode_matching_eol(p, _updated_version_text(root, new)))


def _git(root, *args, timeout=GIT_TIMEOUT_SECONDS):
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="surrogateescape",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise ReleaseError(
            "GIT_FAILED",
            f"git {' '.join(args[:2])} timed out after {timeout}s",
            "check git locks or stalled hooks, or bump by hand",
        ) from exc
    except OSError as exc:
        raise ReleaseError("GIT_FAILED", f"git could not run: {exc}", "install git, or bump by hand") from exc
    if out.returncode != 0:
        raise ReleaseError(
            "GIT_FAILED",
            out.stderr.strip() or f"git {' '.join(args)} failed",
            "check git status and repository tags, or bump by hand",
        )
    return out.stdout


def last_tag(root):
    try:
        return _git(root, "describe", "--tags", "--abbrev=0", "--match", "v*").strip()
    except ReleaseError:
        return None


def changes(root, since):
    """(status, path) for library files changed since a tag, including uncommitted and untracked ones."""
    found = {}
    if since:
        tokens = _git(
            root, "-c", "core.quotepath=false", "diff", "--name-status", "-z", since, "--", *LIBRARY_DIRS
        ).split("\0")
        i = 0
        while i < len(tokens):
            status = tokens[i]
            if not status:
                i += 1
                continue
            if status.startswith(("R", "C")):
                if i + 2 >= len(tokens):
                    break
                found[tokens[i + 2]] = "A"
                i += 3
            else:
                if i + 1 >= len(tokens):
                    break
                found[tokens[i + 1]] = "A" if status.startswith("A") else "D" if status == "D" else "M"
                i += 2
    for path in _git(
        root, "-c", "core.quotepath=false", "ls-files", "-z", "--others", "--exclude-standard", "--", *LIBRARY_DIRS
    ).split("\0"):
        if path:
            found[path] = "A"
    return [(status, path) for path, status in sorted(found.items())]


def _title(root, path):
    try:
        meta, _ = frontmatter.read((Path(root) / path).read_text(encoding="utf-8"))
        return str(meta.get("title") or "").strip()
    except (OSError, UnicodeDecodeError, frontmatter.FrontmatterError):
        return ""


def changelog_section(root, version, changed, notes=(), today=None):
    words = {"A": "Added", "M": "Updated", "D": "Removed"}
    lines = [f"## [{version}] - {today or date.today().isoformat()}", ""]
    lines += [f"- {n}" for n in notes]
    entries = [
        (s, p)
        for s, p in changed
        if p.startswith(("entries/", "instruments/", "questions/")) and p.endswith(".md")
    ]
    for s, p in entries:
        title = _title(root, p) if s != "D" else ""
        lines.append(f"- {words[s]} `{Path(p).stem}`" + (f": {title}" if title else ""))
    groups = {}
    for s, p in changed:
        parts = Path(p).parts
        if parts[0] in ("experiments", "catalogs") and len(parts) > 1:
            groups.setdefault(f"{parts[0][:-1]} `{parts[1]}`", set()).add(s)
    for name, kinds in sorted(groups.items()):
        lines.append(f"- {'Added' if kinds == {'A'} else 'Updated'} {name}")
    if len(lines) == 2:
        lines.append("- No library changes; version bump only.")
    return "\n".join(lines) + "\n"


def _updated_changelog_text(root, section):
    p = Path(root) / "CHANGELOG.md"
    if not p.is_file():
        raise ReleaseError(
            "BAD_CHANGELOG",
            "missing CHANGELOG.md",
            "create CHANGELOG.md with a '## [Unreleased]' heading",
        )
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(
            "BAD_CHANGELOG",
            f"cannot read CHANGELOG.md: {exc}",
            "ensure CHANGELOG.md is readable UTF-8 text with a '## [Unreleased]' heading",
        ) from exc
    marker = "## [Unreleased]"
    if marker not in text:
        raise ReleaseError(
            "BAD_CHANGELOG",
            "CHANGELOG.md has no '## [Unreleased]' heading",
            "add a '## [Unreleased]' heading to CHANGELOG.md",
        )
    head, tail = text.split(marker, 1)
    rest = tail.lstrip("\n")
    return head + marker + "\n\n" + section + ("\n" + rest if rest else "")


def insert_changelog(root, section):
    p = Path(root) / "CHANGELOG.md"
    _atomic_write_bytes(p, _encode_matching_eol(p, _updated_changelog_text(root, section)))


def _top_released_section(root):
    """Return (version, section_body) for the newest released CHANGELOG.md heading, or (None, None)."""
    cl_path = Path(root) / "CHANGELOG.md"
    if not cl_path.is_file():
        return None, None
    try:
        text = cl_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseError(
            "BAD_CHANGELOG",
            f"cannot read CHANGELOG.md: {exc}",
            "ensure CHANGELOG.md is readable UTF-8 text",
        ) from exc
    matches = [m for m in CHANGELOG_HEADING_RE.finditer(text) if m.group(1).strip().lower() != "unreleased"]
    if not matches:
        return None, None
    top = matches[0]
    end = matches[1].start() if len(matches) > 1 else len(text)
    return top.group(1).strip(), text[top.end():end]


def latest_changelog_version(root):
    """Return the newest released version heading from CHANGELOG.md, or None."""
    ver, _ = _top_released_section(root)
    return ver


def fragments_already_applied(root, fragments):
    """Return the version when __init__.py and CHANGELOG.md already hold every fragment (mid-unlink recovery)."""
    if not fragments:
        return None
    init_ver = read_version(root)
    cl_ver, body = _top_released_section(root)
    if cl_ver is None or cl_ver != init_ver or body is None:
        return None
    bullets = {line.strip() for line in body.splitlines() if line.strip()}
    if all(f"- {f['text']}" in bullets for f in fragments):
        return init_ver
    return None


def consume_fragments(root, fragments):
    """Unlink applied changelog fragments and remove changes/ if empty, raising ReleaseError on OSError."""
    root_path = Path(root)
    for f in fragments:
        p = root_path / f["path"]
        if p.exists() or p.is_symlink():
            try:
                p.unlink()
            except OSError as exc:
                raise ReleaseError(
                    "UNLINK_FAILED",
                    f"could not remove applied fragment {f['path']}: {exc}",
                    "close any program holding the file and re-run `rnd bump` (or delete the fragment manually); "
                    "mcptoolshop_rnd/__init__.py and CHANGELOG.md are already updated",
                ) from exc
    changes_dir = root_path / CHANGES_DIR
    if changes_dir.is_dir() and not any(changes_dir.iterdir()):
        with contextlib.suppress(OSError):
            changes_dir.rmdir()


def resolve_bump_versions(root, level):
    """Return (old, new) versions to bump, recovering or refusing clearly if __init__.py is ahead of CHANGELOG.md."""
    init_ver = read_version(root)
    cl_ver = latest_changelog_version(root)
    if cl_ver:
        try:
            init_parsed = parse(init_ver)
            cl_parsed = parse(cl_ver)
        except ReleaseError:
            return init_ver, bump(init_ver, level)
        if init_parsed > cl_parsed:
            expected_same = bump(cl_ver, level)
            if expected_same == init_ver:
                return cl_ver, init_ver
            raise ReleaseError(
                "BAD_CHANGELOG",
                f"mcptoolshop_rnd/__init__.py is at {init_ver} while CHANGELOG.md stops at {cl_ver} (interrupted bump)",
                f"re-run `rnd bump` at the level that produced {init_ver} to finish its CHANGELOG section, "
                f"or restore mcptoolshop_rnd/__init__.py to {cl_ver} first",
            )
    return init_ver, bump(init_ver, level)


def apply_bump(root, new, section):
    """Stage both __init__.py and CHANGELOG.md in sibling temp files, then atomically replace both with rollback."""
    init_path = Path(root) / "mcptoolshop_rnd" / "__init__.py"
    cl_path = Path(root) / "CHANGELOG.md"
    new_init_bytes = _encode_matching_eol(init_path, _updated_version_text(root, new))
    new_cl_bytes = _encode_matching_eol(cl_path, _updated_changelog_text(root, section))
    _atomic_write_many([(init_path, new_init_bytes), (cl_path, new_cl_bytes)])


def add_fragment(root, text, level="nano", today=None):
    """Write one changelog fragment under changes/ using a 32-bit random hex token to prevent branch collisions."""
    if level not in LEVELS:
        raise ReleaseError(
            "BAD_LEVEL",
            f"level {level!r} is not one of {', '.join(LEVELS)}",
            f"pass --level with one of: {', '.join(LEVELS)}",
        )
    body = " ".join((text or "").strip().splitlines()).strip()
    if not body:
        raise ReleaseError("BAD_CHANGE", "change text must not be empty", 'pass a short summary: rnd change "what changed"')
    day = today if today is not None else date.today().isoformat()
    if not DATE_RE.match(day):
        raise ReleaseError("BAD_DATE", f"date {day!r} must be YYYY-MM-DD", "pass a valid date like 2026-02-03")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise ReleaseError("BAD_DATE", f"date {day!r} is not a valid calendar date", "pass a valid YYYY-MM-DD calendar date") from None
    slug = re.sub(r"-+", "-", SLUG_RE.sub("-", body.lower())).strip("-")[:32] or "change"
    changes_dir = Path(root) / CHANGES_DIR
    changes_dir.mkdir(parents=True, exist_ok=True)
    while True:
        filename = f"{day}-{secrets.token_hex(4)}-{slug}.md"
        target = changes_dir / filename
        try:
            with open(target, "x", encoding="utf-8", newline="\n") as fh:
                fh.write(f"---\nlevel: {level}\ndate: {day}\n---\n\n{body}\n")
            return f"{CHANGES_DIR}/{filename}"
        except FileExistsError:  # pragma: no cover
            continue


def _parse_fragment(root, path):
    rel = path.relative_to(root).as_posix()
    base = Path(root) / CHANGES_DIR
    if path.parent != base or path.suffix != ".md":
        return None, (rel, "fragment must be a .md file directly under changes/")
    try:
        raw = path.read_text(encoding="utf-8")
        meta_text, body = frontmatter.split(raw)
        if meta_text is None:
            return None, (rel, "missing frontmatter (expected 'level: nano|micro|patch|minor|major')")
        meta = frontmatter.parse(meta_text)
    except (OSError, UnicodeDecodeError, frontmatter.FrontmatterError) as exc:
        return None, (rel, f"unreadable fragment: {exc}")
    unknown = sorted(set(meta) - {"level", "date"})
    if unknown:
        return None, (rel, f"unknown fragment keys: {', '.join(unknown)}")
    level = meta.get("level")
    if not isinstance(level, str) or level not in LEVELS:
        return None, (rel, f"fragment 'level' must be one of {', '.join(LEVELS)}; got {level!r}")
    frag_date = meta.get("date")
    if frag_date is not None:
        if not isinstance(frag_date, str) or not DATE_RE.match(frag_date):
            return None, (rel, f"fragment 'date' must be YYYY-MM-DD, got {frag_date!r}")
        try:
            date.fromisoformat(frag_date)
        except ValueError:
            return None, (rel, f"fragment 'date' must be a valid calendar date, got {frag_date!r}")
    frag_text = " ".join(body.strip().splitlines()).strip()
    if not frag_text:
        return None, (rel, "fragment body is empty")
    return {"path": rel, "level": level, "date": frag_date or "", "text": frag_text}, None


def load_fragments(root):
    """Return (valid_fragments, problems) for files under changes/."""
    base = Path(root) / CHANGES_DIR
    if not base.is_dir():
        return [], []
    valid, problems = [], []
    for path in sorted(p for p in base.rglob("*") if p.is_file() and not p.name.startswith(".")):
        frag, err = _parse_fragment(root, path)
        if err is not None:
            problems.append(err)
        else:
            valid.append(frag)
    valid.sort(key=lambda f: (f["date"], f["path"]))
    return valid, problems


def highest_level(levels):
    """Return the most significant bump level among an iterable of level names."""
    return min(levels, key=LEVELS.index)


def fragments_changelog_section(version, fragments, notes=(), today=None):
    """Format one CHANGELOG section listing every fragment's text."""
    lines = [f"## [{version}] - {today or date.today().isoformat()}", ""]
    lines += [f"- {n}" for n in notes]
    lines += [f"- {f['text']}" for f in fragments]
    return "\n".join(lines) + "\n"
