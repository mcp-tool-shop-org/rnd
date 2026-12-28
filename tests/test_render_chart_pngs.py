"""Unit tests for site/scripts/render_chart_pngs.py."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "site" / "scripts" / "render_chart_pngs.py"


def load_renderer():
    spec = importlib.util.spec_from_file_location("render_chart_pngs_under_test", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_png_bytes(width: int, height: int) -> bytes:
    # Minimal PNG signature + IHDR chunk header sufficient for png_size() validation.
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">II", width, height) + b"\x00" * 9


class RenderChartPngsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self.tmp.name)
        self.mod = load_renderer()
        self.mod.CHARTS = self.tmp_dir
        self.mod.MANIFEST = self.tmp_dir / "png-manifest.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_find_browser_respects_env_file_and_which_and_fallbacks(self):
        fake_browser = self.tmp_dir / "custom-browser"
        fake_browser.write_text("", encoding="utf-8")

        with mock.patch.dict(os.environ, {"CHART_BROWSER": str(fake_browser)}, clear=False):
            self.assertEqual(self.mod.find_browser(), str(fake_browser))

        with mock.patch.dict(os.environ, {"CHART_BROWSER": "my-chrome"}, clear=False):
            with mock.patch.object(self.mod.shutil, "which", side_effect=lambda cmd: "/usr/bin/my-chrome" if cmd == "my-chrome" else None):
                self.assertEqual(self.mod.find_browser(), "/usr/bin/my-chrome")

        fallback_browser = self.tmp_dir / "fallback-edge"
        fallback_browser.write_text("", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CHART_BROWSER": ""}, clear=False):
            with mock.patch.object(self.mod, "BROWSERS", [str(fallback_browser)]):
                self.assertEqual(self.mod.find_browser(), str(fallback_browser))

        with mock.patch.dict(os.environ, {"CHART_BROWSER": ""}, clear=False):
            with mock.patch.object(self.mod, "BROWSERS", [str(self.tmp_dir / "missing-browser")]):
                with mock.patch.object(self.mod.shutil, "which", side_effect=lambda cmd: "/usr/bin/chromium" if cmd == "chromium" else None):
                    self.assertEqual(self.mod.find_browser(), "/usr/bin/chromium")

        with mock.patch.dict(os.environ, {"CHART_BROWSER": ""}, clear=False):
            with mock.patch.object(self.mod, "BROWSERS", [str(self.tmp_dir / "missing-browser")]):
                with mock.patch.object(self.mod.shutil, "which", return_value=None):
                    self.assertIsNone(self.mod.find_browser())

    def test_svg_sha256_normalizes_crlf_to_lf(self):
        lf_svg = self.tmp_dir / "lf.svg"
        crlf_svg = self.tmp_dir / "crlf.svg"
        content = '<svg viewBox="0 0 800 400">\n<rect width="800" height="400"/>\n</svg>\n'
        lf_svg.write_bytes(content.encode("utf-8"))
        crlf_svg.write_bytes(content.replace("\n", "\r\n").encode("utf-8"))

        self.assertEqual(self.mod.svg_sha256(lf_svg), self.mod.svg_sha256(crlf_svg))
        self.assertEqual(self.mod.svg_sha256(crlf_svg), hashlib.sha256(content.encode("utf-8")).hexdigest())

    def test_svg_size_parses_valid_viewbox_and_rejects_invalid_ones(self):
        valid = self.tmp_dir / "valid.svg"
        valid.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0, 0, 1140.5, 420"></svg>', encoding="utf-8")
        self.assertEqual(self.mod.svg_size(valid), (1140.5, 420.0))

        no_box = self.tmp_dir / "no-box.svg"
        no_box.write_text("<svg></svg>", encoding="utf-8")
        with self.assertRaises(SystemExit) as ctx:
            self.mod.svg_size(no_box)
        self.assertIn("has no viewBox", str(ctx.exception))

        bad_float = self.tmp_dir / "bad-float.svg"
        bad_float.write_text('<svg viewBox="0 0 1..2 400"></svg>', encoding="utf-8")
        with self.assertRaises(SystemExit) as ctx:
            self.mod.svg_size(bad_float)
        self.assertIn("invalid viewBox dimensions", str(ctx.exception))

        non_positive = self.tmp_dir / "zero.svg"
        non_positive.write_text('<svg viewBox="0 0 0 400"></svg>', encoding="utf-8")
        with self.assertRaises(SystemExit) as ctx:
            self.mod.svg_size(non_positive)
        self.assertIn("non-positive viewBox size", str(ctx.exception))

    def test_png_size_reads_dimensions_and_rejects_non_png(self):
        good = self.tmp_dir / "good.png"
        good.write_bytes(make_png_bytes(1200, 640))
        self.assertEqual(self.mod.png_size(good), (1200, 640))

        bad = self.tmp_dir / "bad.png"
        bad.write_bytes(b"not a png file at all!")
        with self.assertRaises(SystemExit) as ctx:
            self.mod.png_size(bad)
        self.assertIn("is not a PNG", str(ctx.exception))

    def test_write_manifest_sorts_keys_with_lf_newline(self):
        self.mod.write_manifest({"z.svg": {"width": 1200}, "a.svg": {"width": 1200}})
        raw = self.mod.MANIFEST.read_bytes()
        self.assertNotIn(b"\r\n", raw)
        text = raw.decode("utf-8")
        self.assertTrue(text.endswith("\n"))
        self.assertEqual(list(json.loads(text).keys()), ["a.svg", "z.svg"])

    def test_render_succeeds_and_handles_browser_failures(self):
        svg = self.tmp_dir / "chart.svg"
        png = self.tmp_dir / "chart.png"
        svg.write_text('<svg viewBox="0 0 600 300"></svg>', encoding="utf-8")

        def fake_success(cmd, **_kwargs):
            shot_arg = next(arg for arg in cmd if arg.startswith("--screenshot="))
            Path(shot_arg.split("=", 1)[1]).write_bytes(make_png_bytes(1200, 600))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch.object(self.mod.subprocess, "run", side_effect=fake_success):
            self.assertEqual(self.mod.render("/usr/bin/chrome", svg, png), (1200, 600))
        self.assertTrue(png.is_file())
        self.assertFalse((self.tmp_dir / ".chart.tmp.png").exists())

        with mock.patch.object(
            self.mod.subprocess,
            "run",
            side_effect=subprocess.CalledProcessError(2, ["chrome"], stderr="gpu crash"),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.mod.render("/usr/bin/chrome", svg, png)
            self.assertIn("browser exited 2", str(ctx.exception))
            self.assertIn("gpu crash", str(ctx.exception))

        with mock.patch.object(
            self.mod.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["chrome"], 120, stderr=b"hung"),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.mod.render("/usr/bin/chrome", svg, png)
            self.assertIn("timed out after 120s", str(ctx.exception))
            self.assertIn("hung", str(ctx.exception))

        with mock.patch.object(self.mod.subprocess, "run", side_effect=OSError("permission denied")):
            with self.assertRaises(SystemExit) as ctx:
                self.mod.render("/usr/bin/chrome", svg, png)
            self.assertIn("failed to launch browser", str(ctx.exception))

        with mock.patch.object(
            self.mod.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(["chrome"], 0, stdout="", stderr="no image"),
        ):
            with self.assertRaises(SystemExit) as ctx:
                self.mod.render("/usr/bin/chrome", svg, png)
            self.assertIn("produced no output", str(ctx.exception))

        def fake_wrong_size(cmd, **_kwargs):
            shot_arg = next(arg for arg in cmd if arg.startswith("--screenshot="))
            Path(shot_arg.split("=", 1)[1]).write_bytes(make_png_bytes(800, 400))
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with mock.patch.object(self.mod.subprocess, "run", side_effect=fake_wrong_size):
            with self.assertRaises(SystemExit) as ctx:
                self.mod.render("/usr/bin/chrome", svg, png)
            self.assertIn("came out 800x400", str(ctx.exception))
        self.assertFalse((self.tmp_dir / ".chart.tmp.png").exists())

    def test_main_handles_missing_browser_and_invalid_manifest(self):
        with mock.patch.object(self.mod, "find_browser", return_value=None):
            with mock.patch.object(self.mod.sys, "argv", ["render_chart_pngs.py"]):
                with self.assertRaises(SystemExit) as ctx:
                    self.mod.main()
                self.assertIn("no Edge or Chrome found", str(ctx.exception))

        self.mod.MANIFEST.write_text("{not valid json", encoding="utf-8")
        with mock.patch.object(self.mod, "find_browser", return_value="/usr/bin/chrome"):
            with mock.patch.object(self.mod.sys, "argv", ["render_chart_pngs.py"]):
                with self.assertRaises(SystemExit) as ctx:
                    self.mod.main()
                self.assertIn("invalid manifest", str(ctx.exception))

        self.mod.MANIFEST.write_text("[]", encoding="utf-8")
        with mock.patch.object(self.mod, "find_browser", return_value="/usr/bin/chrome"):
            with mock.patch.object(self.mod.sys, "argv", ["render_chart_pngs.py"]):
                with self.assertRaises(SystemExit) as ctx:
                    self.mod.main()
                self.assertIn("expected JSON object", str(ctx.exception))

    def test_main_renders_incremental_all_and_prunes_orphans(self):
        keep_svg = self.tmp_dir / "keep.svg"
        keep_png = self.tmp_dir / "keep.png"
        stale_svg = self.tmp_dir / "stale.svg"
        keep_svg.write_text('<svg viewBox="0 0 600 300"></svg>\n', encoding="utf-8")
        keep_png.write_bytes(make_png_bytes(1200, 600))
        stale_svg.write_text('<svg viewBox="0 0 600 300"></svg>\n', encoding="utf-8")

        self.mod.write_manifest(
            {
                "keep.svg": {
                    "png": "keep.png",
                    "png_sha256": self.mod.sha256(keep_png),
                    "svg_sha256": self.mod.svg_sha256(keep_svg),
                    "width": 1200,
                    "height": 600,
                },
                "orphan.svg": {
                    "png": "orphan.png",
                    "png_sha256": "0" * 64,
                    "svg_sha256": "0" * 64,
                    "width": 1200,
                    "height": 600,
                },
            }
        )

        rendered_calls = []

        def fake_render(_browser, svg_path, png_path):
            rendered_calls.append(svg_path.name)
            png_path.write_bytes(make_png_bytes(1200, 500))
            return 1200, 500

        out = io.StringIO()
        with mock.patch.object(self.mod, "find_browser", return_value="/usr/bin/chrome"):
            with mock.patch.object(self.mod, "render", side_effect=fake_render):
                with mock.patch.object(self.mod.sys, "argv", ["render_chart_pngs.py"]):
                    with contextlib.redirect_stdout(out):
                        rc = self.mod.main()

        self.assertEqual(rc, 0)
        self.assertEqual(rendered_calls, ["stale.svg"])
        manifest = json.loads(self.mod.MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(sorted(manifest.keys()), ["keep.svg", "stale.svg"])
        self.assertNotIn("orphan.svg", manifest)
        self.assertIn("1 rendered, 2 charts", out.getvalue())

        # --all re-renders every chart even when current
        rendered_calls.clear()
        out_all = io.StringIO()
        with mock.patch.object(self.mod, "find_browser", return_value="/usr/bin/chrome"):
            with mock.patch.object(self.mod, "render", side_effect=fake_render):
                with mock.patch.object(self.mod.sys, "argv", ["render_chart_pngs.py", "--all"]):
                    with contextlib.redirect_stdout(out_all):
                        rc = self.mod.main()
        self.assertEqual(rc, 0)
        self.assertEqual(rendered_calls, ["keep.svg", "stale.svg"])
        self.assertIn("2 rendered, 2 charts", out_all.getvalue())


if __name__ == "__main__":
    unittest.main()
