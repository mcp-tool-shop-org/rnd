"""Every package under the source tree ships in the wheel (rnd 1.1.12: localbuilders was left out of the explicit list)."""

import ast
import configparser
import email.parser
import fnmatch
import importlib.util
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


def _parse_pyproject(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    if tomllib is not None:
        return tomllib.loads(raw)
    data: dict = {}
    current = data
    lines = iter(raw.splitlines())
    for line in lines:
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        if stripped.startswith("[") and stripped.endswith("]"):
            current = data
            for part in stripped[1:-1].split("."):
                current = current.setdefault(part.strip().strip('"'), {})
        elif "=" in stripped:
            key, val = stripped.split("=", 1)
            key = key.strip().strip('"')
            val = val.strip()
            if val.startswith("[") and not val.endswith("]"):
                parts = [val]
                for cont in lines:
                    cont_s = cont.split("#", 1)[0].strip()
                    parts.append(cont_s)
                    if cont_s.endswith("]"):
                        break
                val = " ".join(parts)
            try:
                current[key] = ast.literal_eval(val)
            except (SyntaxError, ValueError):
                pass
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
        self.assertEqual(pkg_data.get("mcptoolshop_rnd"), ["run_vocabulary.json"])
        self.assertTrue((ROOT / "mcptoolshop_rnd" / "run_vocabulary.json").is_file())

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
            self.assertEqual(r.returncode, 0, r.stderr)
            wheels = list(dist.glob("*.whl"))
            sdists = list(dist.glob("*.tar.gz"))
            self.assertEqual(len(wheels), 1)
            self.assertEqual(len(sdists), 1)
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
            for expected in (
                "mcptoolshop_rnd/__init__.py",
                "mcptoolshop_rnd/localbuilders/__init__.py",
                "mcptoolshop_rnd/localbuilders/setup_vm.sh",
                "mcptoolshop_rnd/run_vocabulary.json",
                "rnd/__init__.py",
            ):
                self.assertIn(expected, whl_names)
            with tarfile.open(sdists[0], "r:gz") as tf:
                sdist_names = {m.name.split("/", 1)[1] for m in tf.getmembers() if "/" in m.name}
            for expected in (
                "pyproject.toml",
                "LICENSE",
                "mcptoolshop_rnd/__init__.py",
                "mcptoolshop_rnd/localbuilders/__init__.py",
                "mcptoolshop_rnd/localbuilders/setup_vm.sh",
                "mcptoolshop_rnd/run_vocabulary.json",
                "rnd/__init__.py",
            ):
                self.assertIn(expected, sdist_names)


if __name__ == "__main__":
    unittest.main()
