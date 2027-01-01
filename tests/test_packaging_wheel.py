"""Every package under the source tree ships in the wheel (rnd 1.1.12: localbuilders was left out of the explicit list)."""

import ast
import configparser
import email.parser
import fnmatch
import importlib.util
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 lacks stdlib tomllib
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_PATH = ROOT / "pyproject.toml"


def _strip_toml_comment(line: str) -> str:
    quote = None
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
        elif ch == "#" and quote is None:
            return line[:idx].strip()
    return line.strip()


def _split_top_level(text: str, sep: str = ",") -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    quote = None
    escaped = False
    depth = 0
    for ch in text:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
            buf.append(ch)
            continue
        if quote is None:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth -= 1
                if depth < 0:
                    raise ValueError(f"Unbalanced brackets in TOML value: {text!r}")
            elif ch == sep and depth == 0:
                part = "".join(buf).strip()
                if part:
                    items.append(part)
                buf = []
                continue
        buf.append(ch)
    if quote is not None or depth != 0:
        raise ValueError(f"Unclosed quote or bracket in TOML value: {text!r}")
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _parse_toml_value(val: str):
    val = val.strip()
    if val == "true":
        return True
    if val == "false":
        return False
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        return [_parse_toml_value(item) for item in _split_top_level(inner)] if inner else []
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        table = {}
        if inner:
            for pair in _split_top_level(inner):
                if "=" not in pair:
                    raise ValueError(f"Malformed inline table entry: {pair!r}")
                k, v = pair.split("=", 1)
                table[k.strip().strip('"').strip("'")] = _parse_toml_value(v)
        return table
    try:
        return ast.literal_eval(val)
    except (SyntaxError, ValueError) as exc:
        raise ValueError(f"Malformed TOML value: {val!r}") from exc


def _bracket_delta(text: str) -> int:
    quote = None
    escaped = False
    delta = 0
    for ch in text:
        if escaped:
            escaped = False
            continue
        if quote == '"' and ch == "\\":
            escaped = True
            continue
        if ch in ('"', "'"):
            if quote is None:
                quote = ch
            elif quote == ch:
                quote = None
        elif quote is None:
            if ch in "[{":
                delta += 1
            elif ch in "]}":
                delta -= 1
    return delta


def _parse_pyproject(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(raw)
    data: dict = {}
    current = data
    lines = iter(raw.splitlines())
    for line in lines:
        stripped = _strip_toml_comment(line)
        if not stripped:
            continue
        if stripped.startswith("["):
            if not stripped.endswith("]") or len(stripped) <= 2:
                raise ValueError(f"Malformed TOML section header: {stripped!r}")
            current = data
            for part in stripped[1:-1].split("."):
                key_part = part.strip().strip('"').strip("'")
                if not key_part:
                    raise ValueError(f"Empty TOML section key in: {stripped!r}")
                current = current.setdefault(key_part, {})
        elif "=" in stripped:
            key, val = stripped.split("=", 1)
            key = key.strip().strip('"').strip("'")
            val = val.strip()
            balance = _bracket_delta(val)
            if balance > 0:
                parts = [val]
                for cont in lines:
                    cont_s = _strip_toml_comment(cont)
                    if not cont_s:
                        continue
                    parts.append(cont_s)
                    balance += _bracket_delta(cont_s)
                    if balance <= 0:
                        break
                if balance != 0:
                    raise ValueError(f"Unclosed multiline TOML value for key {key!r}")
                val = " ".join(parts)
            current[key] = _parse_toml_value(val)
        else:
            raise ValueError(f"Malformed TOML line: {stripped!r}")
    return data


PYPROJECT_DATA = _parse_pyproject(PYPROJECT_PATH)


class Packaging(unittest.TestCase):
    def test_every_subpackage_is_included(self):
        find_cfg = PYPROJECT_DATA.get("tool", {}).get("setuptools", {}).get("packages", {}).get("find", {})
        patterns = find_cfg.get("include")
        self.assertIsInstance(patterns, list, "pyproject.toml must find packages by pattern")
        packages = sorted(".".join(p.parent.relative_to(ROOT).parts) for top in ("mcptoolshop_rnd", "rnd")
                          for p in (ROOT / top).rglob("__init__.py"))
        self.assertIn("mcptoolshop_rnd.localbuilders", packages)
        for pkg in packages:
            self.assertTrue(any(fnmatch.fnmatch(pkg, pat) for pat in patterns), f"{pkg} is not in the wheel")

    def test_the_vm_setup_script_ships(self):
        pkg_data = PYPROJECT_DATA.get("tool", {}).get("setuptools", {}).get("package-data", {})
        self.assertEqual(pkg_data.get("mcptoolshop_rnd.localbuilders"), ["*.sh"])
        self.assertTrue((ROOT / "mcptoolshop_rnd" / "localbuilders" / "setup_vm.sh").is_file())

    def test_the_run_vocabulary_ships(self):
        pkg_data = PYPROJECT_DATA.get("tool", {}).get("setuptools", {}).get("package-data", {})
        self.assertIn("run_vocabulary.json", pkg_data.get("mcptoolshop_rnd", []))
        self.assertTrue((ROOT / "mcptoolshop_rnd" / "run_vocabulary.json").is_file())

    def test_the_run_schema_ships(self):
        pkg_data = PYPROJECT_DATA.get("tool", {}).get("setuptools", {}).get("package-data", {})
        self.assertIn("schemas/run-v1.schema.json", pkg_data.get("mcptoolshop_rnd", []))
        self.assertTrue((ROOT / "mcptoolshop_rnd" / "schemas" / "run-v1.schema.json").is_file())

    def test_built_wheel_and_sdist_include_every_package_and_data_file(self):
        if importlib.util.find_spec("setuptools") is None:
            self.skipTest("setuptools not installed")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            src = tmp_path / "src"
            dist = tmp_path / "dist"
            src.mkdir()
            dist.mkdir()
            for name in ("pyproject.toml", "README.md", "LICENSE"):
                shutil.copy2(ROOT / name, src / name)
            for pkg in ("mcptoolshop_rnd", "rnd"):
                shutil.copytree(ROOT / pkg, src / pkg, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            script = (
                "import sys, setuptools.build_meta as m; "
                "out = sys.argv[1]; "
                "m.build_wheel(out); "
                "m.build_sdist(out)"
            )
            r = subprocess.run(
                [sys.executable, "-c", script, str(dist)],
                cwd=src,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(
                r.returncode,
                0,
                f"build_wheel/build_sdist failed (rc={r.returncode}):\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}",
            )
            wheels = list(dist.glob("*.whl"))
            sdists = list(dist.glob("*.tar.gz"))
            self.assertEqual(len(wheels), 1)
            self.assertEqual(len(sdists), 1)
            expected_pkg_files = {
                p.relative_to(ROOT).as_posix()
                for top in ("mcptoolshop_rnd", "rnd")
                for p in (ROOT / top).rglob("*")
                if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
            }
            self.assertIn("mcptoolshop_rnd/__init__.py", expected_pkg_files)
            self.assertIn("mcptoolshop_rnd/localbuilders/setup_vm.sh", expected_pkg_files)
            self.assertIn("mcptoolshop_rnd/run_vocabulary.json", expected_pkg_files)
            self.assertIn("rnd/__init__.py", expected_pkg_files)
            with zipfile.ZipFile(wheels[0]) as zf:
                whl_names = set(zf.namelist())
                meta_names = [n for n in whl_names if n.endswith(".dist-info/METADATA")]
                self.assertEqual(len(meta_names), 1, f"expected one METADATA in wheel, got {meta_names}")
                metadata = email.parser.Parser().parsestr(zf.read(meta_names[0]).decode("utf-8"))
                self.assertEqual(metadata.get_all("Requires-Dist", []), [])
                ep_names = [n for n in whl_names if n.endswith(".dist-info/entry_points.txt")]
                self.assertEqual(len(ep_names), 1, f"expected one entry_points.txt in wheel, got {ep_names}")
                entry_points = configparser.ConfigParser()
                entry_points.read_string(zf.read(ep_names[0]).decode("utf-8"))
                self.assertEqual(entry_points.get("console_scripts", "rnd"), "mcptoolshop_rnd.cli:main")
                lic_names = [n for n in whl_names if n.endswith(".dist-info/licenses/LICENSE")]
                self.assertEqual(len(lic_names), 1, f"expected one dist-info/licenses/LICENSE in wheel, got {lic_names}")
            missing_whl = sorted(expected_pkg_files - whl_names)
            self.assertEqual(missing_whl, [], f"wheel missing source/data files: {missing_whl}")
            with tarfile.open(sdists[0], "r:gz") as tf:
                sdist_names = {m.name.split("/", 1)[1] for m in tf.getmembers() if "/" in m.name}
            self.assertIn("pyproject.toml", sdist_names)
            self.assertIn("LICENSE", sdist_names)
            missing_sdist = sorted(expected_pkg_files - sdist_names)
            self.assertEqual(missing_sdist, [], f"sdist missing source/data files: {missing_sdist}")


class PackagingAndCiContracts(unittest.TestCase):
    def test_pyproject_metadata_is_complete_and_zero_dependency(self):
        project = PYPROJECT_DATA["project"]
        self.assertEqual(project["dependencies"], [])
        self.assertEqual(project["requires-python"], ">=3.10")
        self.assertNotIn("studio's", project["description"].lower())
        classifiers = set(project["classifiers"])
        for required in (
            "Programming Language :: Python :: 3 :: Only",
            "Programming Language :: Python :: 3.10",
            "Programming Language :: Python :: 3.11",
            "Programming Language :: Python :: 3.12",
            "Programming Language :: Python :: 3.13",
            "Programming Language :: Python :: 3.14",
            "Topic :: Database",
            "Topic :: Utilities",
        ):
            self.assertIn(required, classifiers)
        urls = project["urls"]
        self.assertEqual(urls["Documentation"], urls["Homepage"])

    def test_parse_pyproject_fails_loudly_on_malformed_toml(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.toml"
            bad.write_text("[project]\nname = [unclosed\n", encoding="utf-8")
            with self.assertRaises(Exception):
                _parse_pyproject(bad)

    def test_release_and_ci_workflows_have_actionable_diagnostics(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")

        self.assertIn("workflow_dispatch", release)
        self.assertIn("vMAJOR.MINOR.PATCH.MICRO.NANO", release)
        self.assertIn("steps.guard.outputs.ok == 'false'", release)
        self.assertIn("mcptoolshop_rnd/__init__.py", release)
        self.assertIn("refs/tags/", release)
        self.assertIn("::error::", release)
        self.assertIn("GitHub release for tag", release)
        self.assertIn('tag_out="$(gh api "repos/${GITHUB_REPOSITORY}/git/ref/tags/${TAG}" 2>&1)"', release)
        self.assertIn("grep -qiE '(HTTP 404|Not Found)'", release)
        self.assertIn("::error::Failed to query git tag '$TAG' in ${GITHUB_REPOSITORY}: ${tag_out}", release)
        remediation_lines = [line for line in ci.splitlines() if "For packaging/atlas failures," in line]
        self.assertEqual(len(remediation_lines), 1)
        for cmd in (
            "uv export --frozen --all-groups --no-emit-project --format requirements.txt -o /tmp/audit-reqs.txt && uv run --no-sync pip-audit --strict -s osv -r /tmp/audit-reqs.txt",
            "uv run --no-sync pip-audit --strict -s osv --disable-pip -r .github/requirements-py310.txt",
            "uv run --no-sync pip-audit --strict -s osv .",
        ):
            self.assertIn(cmd, remediation_lines[0])

        for wf_name, text in (("release.yml", release), ("ci.yml", ci)):
            for marker in (
                "== wheel install smoke",
                "== shadowed rnd shim smoke",
                "== sdist install smoke",
                "unexpectedly exited 0 outside a library checkout",
            ):
                self.assertIn(marker, text, f"{wf_name} missing {marker!r}")

    def test_shell_wrappers_keep_lf_and_preflight_diagnostics(self):
        rnd_sh_bytes = (ROOT / "rnd.sh").read_bytes()
        verify_sh_bytes = (ROOT / "verify.sh").read_bytes()
        self.assertNotIn(b"\r\n", rnd_sh_bytes, "rnd.sh must use LF")
        self.assertNotIn(b"\r\n", verify_sh_bytes, "verify.sh must use LF")

        rnd_sh = rnd_sh_bytes.decode("utf-8")
        self.assertIn("exit 127", rnd_sh)
        self.assertIn("Python >=3.10 not found", rnd_sh)
        self.assertIn("PYTHON=/path/to/python3", rnd_sh)
        for token in ("not found", "< 3.10", "probe failed"):
            self.assertIn(token, rnd_sh, f"rnd.sh missing diagnostic reason {token!r}")

        verify_sh = verify_sh_bytes.decode("utf-8")
        self.assertIn("exit 127", verify_sh)
        self.assertIn("Python >=3.10 not found", verify_sh)
        self.assertIn('pip install hypothesis "setuptools>=78.1.1"', verify_sh)
        for token in ("not found", "< 3.10", "probe failed"):
            self.assertIn(token, verify_sh, f"verify.sh missing diagnostic reason {token!r}")
        for label in (
            "-- smoke: mcptoolshop_rnd --version",
            "-- smoke: rnd --version",
            "-- smoke: search cuda --limit 1",
            "-- smoke: tools --json",
            "-- smoke: stats",
        ):
            self.assertIn(label, verify_sh)

        if os.name == "posix":
            r = subprocess.run(
                ["sh", str(ROOT / "rnd.sh"), "--version"],
                env={"PATH": os.environ.get("PATH", ""), "PYTHON": "/nonexistent/python-missing-xyz"},
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(r.returncode, 127)
            self.assertIn("Python >=3.10 not found", r.stderr)

    def test_rnd_cmd_handles_missing_python_and_runs_with_valid_python(self):
        rnd_cmd_bytes = (ROOT / "rnd.cmd").read_bytes()
        self.assertIn(b"\r\n", rnd_cmd_bytes, "rnd.cmd must keep CRLF")
        rnd_cmd = rnd_cmd_bytes.decode("utf-8")
        self.assertIn("py -3", rnd_cmd)
        self.assertIn(">&2 echo rnd.cmd: error:", rnd_cmd)

        if os.name == "nt":
            env_missing = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHON", "PYTHONPATH")}
            env_missing["PYTHON"] = r"C:\nonexistent\python-missing-xyz.exe"
            r_miss = subprocess.run(
                ["cmd", "/c", str(ROOT / "rnd.cmd"), "--version"],
                env=env_missing,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(r_miss.returncode, 0)
            self.assertIn("rnd.cmd: error:", r_miss.stderr)
            self.assertIn("not found", r_miss.stderr)

            env_ok = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHON", "PYTHONPATH")}
            env_ok["PYTHON"] = sys.executable
            r_ok = subprocess.run(
                ["cmd", "/c", str(ROOT / "rnd.cmd"), "--version"],
                env=env_ok,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

            env_quoted = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHON", "PYTHONPATH")}
            env_quoted["PYTHON"] = f'"{sys.executable}"'
            r_quoted = subprocess.run(
                ["cmd", "/c", str(ROOT / "rnd.cmd"), "--version"],
                env=env_quoted,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(r_quoted.returncode, 0, r_quoted.stderr)

            with tempfile.TemporaryDirectory() as tmp:
                old_stub = Path(tmp) / "fake old py.cmd"
                old_stub.write_text("@echo off\r\necho OLD:3.9.18\r\nexit /b 0\r\n", encoding="ascii")
                env_old = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHON", "PYTHONPATH")}
                env_old["PYTHON"] = f'"{old_stub}"'
                r_old = subprocess.run(
                    ["cmd", "/c", str(ROOT / "rnd.cmd"), "--version"],
                    env=env_old,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertNotEqual(r_old.returncode, 0)
                self.assertIn("Python >=3.10 not found", r_old.stderr)
                self.assertIn("version 3.9.18 < 3.10", r_old.stderr)

                fail_stub = Path(tmp) / "fail py.cmd"
                fail_stub.write_text("@echo off\r\nexit /b 1\r\n", encoding="ascii")
                env_fail = {k: v for k, v in os.environ.items() if k.upper() not in ("PYTHON", "PYTHONPATH")}
                env_fail["PYTHON"] = str(fail_stub)
                r_fail = subprocess.run(
                    ["cmd", "/c", str(ROOT / "rnd.cmd"), "--version"],
                    env=env_fail,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertNotEqual(r_fail.returncode, 0)
                self.assertIn("Python >=3.10 not found", r_fail.stderr)
                self.assertIn("probe failed", r_fail.stderr)

    def test_workflows_emit_structured_step_summaries_and_links(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        pages = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        scorecard = (ROOT / ".github" / "workflows" / "scorecard.yml").read_text(encoding="utf-8")
        scout = (ROOT / ".github" / "workflows" / "weekly-watch-scout.yml").read_text(encoding="utf-8")

        for wf_name, text in (
            ("ci.yml", ci),
            ("pages.yml", pages),
            ("release.yml", release),
            ("scorecard.yml", scorecard),
            ("weekly-watch-scout.yml", scout),
        ):
            self.assertIn("| Check | Status | Details |", text, f"{wf_name} missing summary table header")
            self.assertIn("$GITHUB_STEP_SUMMARY", text, f"{wf_name} missing step summary output")

        for step_id in ("hygiene", "pytest", "verify", "coverage", "package", "atlas", "unit", "wheel"):
            self.assertIn(f"id: {step_id}", ci)
            self.assertIn(f"steps.{step_id}.outcome", ci)
        ci_summary = ci.split("- name: Write CI summary", 1)[1].split("  codecov:", 1)[0]
        non312_table = ci_summary.split("            else\n", 1)[1].split("            fi\n", 1)[0]
        self.assertLess(
            non312_table.index(r"Pytest (\`-W error\`)"),
            non312_table.index(r"Verify (\`verify.sh\`)"),
        )
        self.assertIn(
            r"All Python ${{ matrix.python-version }} checks passed: Tracked-file hygiene, \`pytest -W error\`, and \`verify.sh\`.",
            ci,
        )
        self.assertNotIn("All Python 3.10 checks passed", ci)
        self.assertNotIn("packaging checks, and (on 3.12)", ci)

        for step_id in ("install", "audit", "check", "build", "test", "verify", "upload", "deployment"):
            self.assertIn(f"id: {step_id}", pages)
            self.assertIn(f"steps.{step_id}.outcome", pages)
        self.assertIn("[${PAGE_URL}](${PAGE_URL})", pages)
        self.assertNotIn("${PAGE_URL:-github-pages}", pages)
        pr_section = pages.split("  pull_request:\n", 1)[1].split("  workflow_dispatch:", 1)[0]
        self.assertIn("branches: [main]", pr_section)
        self.assertIn("'site/**'", pr_section)
        self.assertIn("'.github/workflows/pages.yml'", pr_section)
        build_job = pages.split("\n  build:\n", 1)[1].split("\n  deploy:\n", 1)[0]
        deploy_job = pages.split("\n  deploy:\n", 1)[1]
        self.assertIn("group: ${{ github.workflow }}-build-${{ github.head_ref || github.ref }}", build_job)
        self.assertIn("cancel-in-progress: true", build_job)
        self.assertIn("group: ${{ github.workflow }}-deploy-${{ github.ref }}", deploy_job)
        self.assertIn("cancel-in-progress: false", deploy_job)
        self.assertLess(build_job.index("npm run check"), build_job.index("npm run build"))
        self.assertIn("npm test", build_job)
        self.assertIn("npm --prefix site run verify", build_job)
        upload_block = build_job.split("- id: upload\n", 1)[1].split("- name: Write build summary", 1)[0]
        self.assertIn("if: github.event_name != 'pull_request'", upload_block)
        deploy_header = deploy_job.split("    steps:\n", 1)[0]
        self.assertIn("if: github.event_name != 'pull_request'", deploy_header)

        for step_id in ("guard", "released", "verify", "version", "build", "checksums", "publish", "seal"):
            self.assertIn(f"id: {step_id}", release)
            self.assertIn(f"steps.{step_id}.outcome", release)
        self.assertIn("steps.guard.outcome == 'failure'", release)
        self.assertIn("Summarize invalid release tag", release)
        self.assertIn("Summarize stage-draft result", release)
        self.assertIn("Summarize publish-release result", release)
        self.assertIn("Verify SHA-256 checksums", release)
        self.assertIn("dist/ entries do not match", release)
        self.assertIn('case "$IS_DRAFT" in', release)
        self.assertIn("Unexpected isDraft value", release)
        self.assertIn("https://pypi.org/project/mcptoolshop-rnd/", release)
        self.assertIn("releases/tag/${TAG}", release)

        for step_id in ("analysis", "artifact", "sarif"):
            self.assertIn(f"id: {step_id}", scorecard)
            self.assertIn(f"steps.{step_id}.outcome", scorecard)
        scorecard_analysis = scorecard.split("\n  analysis:\n", 1)[1].split("\n  summarize:\n", 1)[0]
        self.assertNotIn("\n        run:", scorecard_analysis)
        self.assertIn("Summarize scorecard result", scorecard)
        self.assertIn("### OpenSSF Scorecard (${{ job.status }})", scorecard)
        self.assertIn("results.sarif", scorecard)
        self.assertIn("security/code-scanning", scorecard)
        self.assertIn("actions/runs/", scorecard)

        for step_id in ("scout", "artifact", "issue"):
            self.assertIn(f"id: {step_id}", scout)
            self.assertIn(f"steps.{step_id}.outcome", scout)
        self.assertIn("action=${ISSUE_ACTION}", scout)
        self.assertIn("number=${ISSUE_NUMBER}", scout)
        self.assertIn("url=${ISSUE_URL}", scout)
        self.assertIn("Summarize weekly watch scout result", scout)

    def test_operator_docs_in_rnd_cmd_and_codecov_yml(self):
        rnd_cmd_lines = (ROOT / "rnd.cmd").read_text(encoding="utf-8").splitlines()
        self.assertGreaterEqual(len(rnd_cmd_lines), 2)
        self.assertEqual(rnd_cmd_lines[0].strip().lower(), "@echo off")
        self.assertTrue(rnd_cmd_lines[1].startswith("REM "), f"expected REM header on line 2, got {rnd_cmd_lines[1]!r}")
        self.assertIn("any directory", rnd_cmd_lines[1].lower())
        self.assertIn("PYTHON", rnd_cmd_lines[1])

        codecov_first = (ROOT / "codecov.yml").read_text(encoding="utf-8").splitlines()[0]
        self.assertIn("mcptoolshop_rnd/", codecov_first)
        self.assertIn("rnd/", codecov_first)

    def test_ci_matrix_windows_smoke_and_permissions(self):
        ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        matrix_lines = [line.strip() for line in ci.splitlines() if "python-version:" in line and "[" in line]
        self.assertEqual(len(matrix_lines), 1, f"expected one python-version matrix line, got {matrix_lines}")
        for py_ver in ('"3.10"', '"3.12"', '"3.13"', '"3.14"'):
            self.assertIn(py_ver, matrix_lines[0])

        self.assertIn("windows-smoke:", ci)
        self.assertIn("runs-on: windows-latest", ci)
        self.assertIn("cmd /c rnd.cmd --version", ci)
        self.assertIn("rnd.exe", ci)
        self.assertIn("mcptoolshop_rnd check", ci)

        ci_lines = ci.splitlines()
        checkout_indices = [i for i, line in enumerate(ci_lines) if "actions/checkout@" in line]
        self.assertEqual(len(checkout_indices), 3)
        for idx in checkout_indices:
            indent = len(ci_lines[idx]) - len(ci_lines[idx].lstrip())
            block = [ci_lines[idx]]
            for next_line in ci_lines[idx + 1 :]:
                stripped = next_line.strip()
                if stripped.startswith("- ") and (len(next_line) - len(next_line.lstrip())) <= indent:
                    break
                if stripped and (len(next_line) - len(next_line.lstrip())) < indent:
                    break
                block.append(next_line)
            self.assertIn(
                "persist-credentials: false",
                "\n".join(block),
                f"checkout step at line {idx + 1} missing persist-credentials: false",
            )

        self.assertEqual(ci.count("id-token: write"), 1)
        codecov_section = ci.split("\n  codecov:", 1)[1].split("\n  windows-smoke:", 1)[0]
        self.assertIn("id-token: write", codecov_section)


if __name__ == "__main__":
    unittest.main()
