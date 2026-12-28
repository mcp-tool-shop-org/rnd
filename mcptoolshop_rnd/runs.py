"""Runs, budgets and where bytes live: the record side of the index.

- `from_outcome` maps a Publisher window record (outcome.json, in the shared vocabulary) onto a run.
- `record` writes that run into experiments/<name>/experiment.json, checked against the schema first.
- `index_rows` reads every experiment record, data-pack manifest and (when a checkout is present) rnd-data manifest
  into rows for rnd.db: experiments, runs, budgets, files, manifest_files and copies.

The text stays the source of truth: rnd.db is rebuilt from these files, never edited.
"""

import fnmatch
import hashlib
import json
import os
from pathlib import Path

from . import datapack, layout, release

# outcome.json field -> run field. Everything else in a run comes from the outcome's own fields of the same name,
# or from the recorder's options when the outcome doesn't carry it.
OUTCOME_MAP = {"window": "id", "card": "hardware", "spent": "cost", "basis": "cost_basis", "cap": "cap",
               "outcome": "outcome", "why": "why"}
SHARED = ("venue", "cost_unit", "date", "projected_cost", "raw_manifest_id")
RNDDATA_RUN_SCHEMA = "rnd-data-run/v1"
RNDDATA_PRIVATE_SCHEMA = "rnd-data-private/v1"


class RecordError(Exception):
    def __init__(self, code, message, hint="", exit_code=1):
        super().__init__(message)
        self.code, self.hint, self.exit_code = code, hint, exit_code


def _pins(value) -> dict:
    """An outcome's pins as a dict; None or a missing key is empty, and any other non-mapping is refused (never passed
    to dict(), which would raise TypeError)."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise RecordError(
            "OUTCOME_SHAPE",
            "outcome.json's pins must be an object",
            'set pins to a JSON object like {"seed": "0"} or omit it',
            exit_code=2,
        )
    return dict(value)


def from_outcome(outcome: dict, **given) -> dict:
    """A run from an outcome.json.

    - **A `run` object** (written by the Publisher's `publisher outcome write`, in exactly the run fields) is read as
      written, with no mapping.
    - **An older file without one** is mapped field by field (OUTCOME_MAP); its `commit` becomes a pin.

    `given` supplies what the outcome lacks (venue, cost_unit, date, id, projected_cost, raw_manifest_id, pins). A
    field present in both must agree: nothing is silently overridden."""
    if not isinstance(outcome, dict):
        raise RecordError(
            "OUTCOME_SHAPE",
            "outcome.json must be a JSON object",
            "point --from at a valid outcome.json JSON object",
            exit_code=2,
        )
    if "run" in outcome:
        if not isinstance(outcome["run"], dict):
            raise RecordError(
                "OUTCOME_SHAPE",
                "outcome.json's run must be an object",
                "fix the 'run' field in outcome.json to be a JSON object",
                exit_code=2,
            )
        run = {k: v for k, v in outcome["run"].items() if k != "pins"}
        pins = _pins(outcome["run"].get("pins"))
    else:
        run = {}
        for src, dst in OUTCOME_MAP.items():
            if src in outcome and outcome[src] is not None:
                run[dst] = outcome[src]
        for key in SHARED:
            if outcome.get(key) is not None:
                run[key] = outcome[key]
        pins = _pins(outcome.get("pins"))
        if outcome.get("commit"):
            pins.setdefault("commit", outcome["commit"])
    for key, value in given.items():
        if value is None:
            continue
        if key == "pins":
            for k, v in value.items():
                if k in pins and pins[k] != v:
                    raise RecordError(
                        "OUTCOME_CONFLICT",
                        f"pin {k!r} is {pins[k]!r} in outcome.json, {v!r} given",
                        "drop the --pin override, or fix outcome.json with its owner",
                        exit_code=2,
                    )
                pins[k] = v
            continue
        if run.get(key) is not None and run[key] != value:
            raise RecordError("OUTCOME_CONFLICT", f"{key} is {run[key]!r} in outcome.json but {value!r} was given",
                              "drop the option, or fix outcome.json with its owner", exit_code=2)
        run[key] = value
    if isinstance(run.get("outcome"), str) and run["outcome"] in layout.ALIASES:
        run["outcome"] = layout.ALIASES[run["outcome"]]
    run["pins"] = pins
    run.setdefault("projected_cost", None)
    run.setdefault("raw_manifest_id", None)
    missing = [k for k in ("id", "venue", "hardware", "date", "cost", "cost_unit", "cost_basis", "outcome")
               if run.get(k) is None]
    if missing:
        raise RecordError("OUTCOME_MISSING", f"the run lacks {', '.join(missing)}",
                          "pass it as an option (--venue, --cost-unit, --date, ...) or have outcome.json carry it",
                          exit_code=2)
    return run


def record(root: Path, experiment: str, run: dict, replace: bool = False) -> str:
    """Add the run to experiments/<experiment>/experiment.json, or replace a run with the same id when `replace`.
    The whole record is validated before anything is written. Returns 'added' or 'replaced'."""
    if not isinstance(experiment, str) or not layout.NAME_RE.match(experiment):
        raise RecordError(
            "NO_RECORD",
            f"experiment name {experiment!r} is not valid",
            "pass an experiment folder name under experiments/ (lower-case letters, digits, '.', '_' and '-')",
            exit_code=2,
        )
    exp_root = (Path(root) / "experiments").resolve()
    exp_dir = (exp_root / experiment).resolve()
    if exp_dir.parent != exp_root:
        raise RecordError(
            "NO_RECORD",
            f"experiment {experiment!r} escapes experiments/",
            "pass an experiment folder name under experiments/",
            exit_code=2,
        )
    path = exp_dir / "experiment.json"
    if not path.is_file():
        raise RecordError("NO_RECORD", f"experiments/{experiment}/experiment.json doesn't exist",
                          "`rnd new-experiment` makes one, or write the record for an older experiment first",
                          exit_code=2)
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RecordError(
            "RECORD_INVALID",
            f"{path.name} could not be read ({exc})",
            "check file permissions and UTF-8 encoding; nothing was written",
        ) from exc
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RecordError(
            "RECORD_INVALID",
            f"{path.name} is not valid JSON ({exc})",
            "fix the JSON syntax in experiment.json; nothing was written",
        ) from exc
    if not isinstance(data, dict):
        raise RecordError("RECORD_INVALID", f"{path.name} must be a JSON object", "nothing was written")
    if "runs" not in data:
        data["runs"] = []
    runs = data["runs"]
    if not isinstance(runs, list):
        raise RecordError("RECORD_INVALID", f"{path.name}: runs must be a list", "nothing was written")
    at = next((i for i, r in enumerate(runs) if isinstance(r, dict) and r.get("id") == run["id"]), None)
    if at is not None and not replace:
        raise RecordError("RUN_EXISTS", f"run {run['id']!r} is already recorded",
                          "pass --replace to overwrite it with this outcome")
    action = "replaced" if at is not None else "added"
    if at is None:
        runs.append(run)
    else:
        runs[at] = run
    problems = layout.validate_data(root, experiment, data, layout.registry_ids(root))
    if problems:
        raise RecordError("RECORD_INVALID", "; ".join(problems), "nothing was written")
    try:
        payload = json.dumps(data, indent=1, ensure_ascii=False, allow_nan=False) + "\n"
    except ValueError as exc:
        raise RecordError("RECORD_INVALID", f"record contains non-finite numbers ({exc})", "nothing was written") from None
    release._atomic_write_bytes(path, payload.encode("utf-8"))
    return action


# ------------------------------------------------------------------ index rows

def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def rnd_data_root(root: Path) -> Path:
    return Path(os.environ["RND_DATA"]) if os.environ.get("RND_DATA") else Path(root).resolve().parent / "rnd-data"


def source_paths(root: Path) -> list[Path]:
    """Every file the record tables are built from, for the index's change detector."""
    paths = []
    exp_dir = root / "experiments"
    if exp_dir.is_dir():
        for d, dirs, names in os.walk(exp_dir):
            dirs[:] = [x for x in dirs if x not in ("staging", "__pycache__", ".hypothesis")]
            paths += [Path(d) / n for n in names]
    manifests = datapack.manifests(root)
    paths += manifests
    paths += [m.parent / "hosted.json" for m in manifests if (m.parent / "hosted.json").exists()]
    data = rnd_data_root(root)
    if data.is_dir():
        paths += sorted(data.glob("runs/*/manifest.json"))
    if (layout.private_root(root) / "manifest.json").exists():
        paths.append(layout.private_root(root) / "manifest.json")
    registry = root / "licences" / "registry.json"
    if registry.exists():
        paths.append(registry)
    return paths


def _licence_for(path: str, licences: list) -> str | None:
    for lic in licences or []:
        if isinstance(lic, dict) and fnmatch.fnmatch(path, lic.get("applies_to", "")):
            return lic.get("licence")
    return None


def _validate_file_meta(size, tier, licence) -> None:
    if size is not None and (isinstance(size, bool) or not isinstance(size, int)):
        raise TypeError("manifest file bytes must be an integer or null")
    if tier is not None and not isinstance(tier, str):
        raise TypeError("manifest file tier must be a string or null")
    if licence is not None and not isinstance(licence, str):
        raise TypeError("manifest file licence must be a string or null")


def index_rows(root: Path) -> tuple[dict, list[tuple[str, str, str]]]:
    """Rows for the six record tables, and problems as (level, where, message). An invalid experiment record is an
    error (the build stops, as it does for a bad entry); an unreadable rnd-data manifest is a warning and skipped,
    since rnd-data is a separate, optional checkout."""
    rows = {k: [] for k in ("experiments", "runs", "budgets", "files", "manifest_files", "copies")}
    problems = []
    files = {}
    seen_manifest_files = set()

    def record_manifest_file(manifest_id, path, sha, where):
        key = (manifest_id, path)
        if key in seen_manifest_files:
            problems.append(("warning", where, f"duplicate manifest_files entry ({manifest_id}, {path!r}); keeping first"))
            return False
        seen_manifest_files.add(key)
        rows["manifest_files"].append((manifest_id, path, sha))
        return True

    def add_file(sha, size, tier, licence, manifest_id, path, store, location, where=None):
        if sha not in files:
            files[sha] = (sha, size, tier, licence)
        record_manifest_file(manifest_id, path, sha, where or path)
        rows["copies"].append((sha, store, location))

    try:
        lib_files = layout.library_files(root)
    except layout.LayoutError as exc:
        problems.append(("error", "git", str(exc)))
        return rows, problems
    ids = layout.registry_ids(root)
    for exp in sorted({layout.experiment_of(p) for p in lib_files if layout.experiment_of(p)}):
        rec = root / "experiments" / exp / "experiment.json"
        if not rec.is_file():
            continue
        bad = layout.validate_record(root, exp, ids)
        if bad:
            problems += [("error", f"experiments/{exp}/experiment.json", m) for m in bad]
            continue
        try:
            data = json.loads(rec.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems.append(("error", f"experiments/{exp}/experiment.json", f"could not read file ({exc})"))
            continue
        rows["experiments"].append((exp, data["status"], data.get("template"), data["design"]))
        for b in data.get("budgets", []):
            rows["budgets"].append((exp, b["cost_unit"], b["cap"], b["set_by"], json.dumps(b.get("excludes", [])),
                                    b.get("excludes_why"), json.dumps(b.get("reconciled", [])),
                                    json.dumps(b.get("phases", []))))
        for r in data.get("runs", []):
            rows["runs"].append((exp, r["id"], r["venue"], r["hardware"], r["date"], r["cost"], r["cost_unit"],
                                 r["cost_basis"], r.get("cap"), r.get("projected_cost"), r["outcome"], r.get("why"),
                                 r.get("raw_manifest_id"), json.dumps(r.get("pins", {}), sort_keys=True)))

    # Data packs: each file's hash from the manifest; the hosted copy when the pack is uploaded.
    for mpath in datapack.manifests(root):
        dp_where = f"datapacks/{mpath.parent.name}/{mpath.name}"
        try:
            m = datapack.load(mpath)
        except datapack.DatapackError:
            continue  # rnd check reports it
        hosted = {}
        if (mpath.parent / "hosted.json").exists():
            try:
                loaded_hosted = json.loads((mpath.parent / "hosted.json").read_text(encoding="utf-8"))
                if isinstance(loaded_hosted, dict):
                    hosted = loaded_hosted
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                hosted = {}
        staged_dp = []
        try:
            if not isinstance(m, dict):
                raise TypeError("datapack manifest must be a JSON object")
            raw_name = m.get("name") or mpath.parent.name
            if not isinstance(raw_name, str):
                raise TypeError("datapack name must be a string")
            m_files = m.get("files", [])
            if not isinstance(m_files, list):
                raise TypeError("datapack files must be a list")
            m_licences = m.get("licences")
            if m_licences is not None and not isinstance(m_licences, list):
                raise TypeError("datapack licences must be a list")
            for f in m_files:
                if not isinstance(f, dict):
                    raise TypeError("datapack file entry must be an object")
                fpath = f["path"]
                sha = f["sha256"]
                if not isinstance(fpath, str) or not isinstance(sha, str):
                    raise TypeError("datapack file path and sha256 must be strings")
                fbytes = f.get("bytes")
                flic = _licence_for(fpath, m_licences)
                _validate_file_meta(fbytes, "T3", flic)
                loc = f"{hosted['url']}@{hosted.get('revision', '')}/{fpath}" if hosted.get("url") else None
                staged_dp.append((
                    sha, fbytes, "T3", flic,
                    f"datapack:{raw_name}", fpath, "hf" if loc else "unhosted", loc or "",
                ))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            problems.append(("warning", dp_where, f"skipped: {type(exc).__name__}: {exc}"))
            continue
        for entry in staged_dp:
            add_file(*entry, where=dp_where)

    # rnd-data (public) and rnd-data-private, when their checkouts are present. Copies come only from each
    # manifest's own `copies`. A private file a public manifest lists has no hash there, so it's indexed from the
    # private manifest, which only a machine with that checkout can read.
    data_root, priv_root = rnd_data_root(root), layout.private_root(root)
    manifests = [(m, False) for m in sorted(data_root.glob("runs/*/manifest.json"))] if data_root.is_dir() else []
    if (priv_root / "manifest.json").exists():
        manifests.append((priv_root / "manifest.json", True))
    for mpath, private in manifests:
        where = ("rnd-data-private/manifest.json" if private
                 else f"rnd-data/{mpath.relative_to(data_root).as_posix()}")
        try:
            m = json.loads(mpath.read_text(encoding="utf-8"))
            if not isinstance(m, dict):
                raise ValueError("manifest must be a JSON object")
            if m.get("schema") != (RNDDATA_PRIVATE_SCHEMA if private else RNDDATA_RUN_SCHEMA):
                raise ValueError(f"schema must be {RNDDATA_PRIVATE_SCHEMA if private else RNDDATA_RUN_SCHEMA}")
            if private:
                mid = "rnd-data-private"
            else:
                raw_mid = m["id"]
                if not isinstance(raw_mid, str) or not raw_mid:
                    raise TypeError("manifest id must be a non-empty string")
                mid = f"rnd-data:{raw_mid}"
            m_files = m["files"]
            if not isinstance(m_files, list):
                raise TypeError("manifest files must be a list")
            staged_files = []
            staged_mfs = []
            for f in m_files:
                if not isinstance(f, dict):
                    raise TypeError("manifest file entry must be an object")
                sha = f.get("sha256")
                if not sha:
                    continue  # listed private, without its hash
                fpath = f["path"]
                if not isinstance(sha, str) or not isinstance(fpath, str):
                    raise TypeError("manifest file sha256 and path must be strings")
                fbytes = f.get("bytes")
                ftier = "T5" if private else f.get("tier", "T4")
                flic = f.get("licence")
                _validate_file_meta(fbytes, ftier, flic)
                staged_mfs.append((mid, fpath, sha))
                staged_files.append((sha, fbytes, ftier, flic))
            m_copies = m.get("copies", [])
            if not isinstance(m_copies, list):
                raise TypeError("manifest copies must be a list")
            staged_copies = []
            for c in m_copies:
                if not isinstance(c, dict):
                    raise TypeError("manifest copy entry must be an object")
                c_sha, c_store, c_loc = c["sha256"], c["store"], c["location"]
                if not isinstance(c_sha, str) or not isinstance(c_store, str) or not isinstance(c_loc, str):
                    raise TypeError("manifest copy fields must be strings")
                staged_copies.append((c_sha, c_store, c_loc))
        except (OSError, ValueError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
            problems.append(("warning", where, f"skipped: {type(exc).__name__}: {exc}"))
            continue
        for file_row in staged_files:
            if file_row[0] not in files:
                files[file_row[0]] = file_row
        for mid_val, fpath, sha in staged_mfs:
            record_manifest_file(mid_val, fpath, sha, where)
        rows["copies"].extend(staged_copies)
    # Every file under experiments/ that git would commit: one copy, in the repository. Indexed last, so a file a
    # manifest already names keeps that manifest's tier and licence.
    for p in lib_files:
        if layout.experiment_of(p) is None:
            continue
        full = root / p
        try:
            sha = _sha256(full)
            size = full.stat().st_size
        except OSError as exc:
            problems.append(("error", p, f"could not read file ({exc})"))
            continue
        add_file(sha, size, "git", None, "git", p, "git", p)
    rows["files"] = list(files.values())
    rows["copies"] = sorted(set(rows["copies"]))
    return rows, problems
