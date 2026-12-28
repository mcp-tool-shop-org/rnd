"""Unit tests for all chart generators and manifest recording in experiments/charts/make_charts.py."""

import contextlib
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "experiments" / "charts"
SITE = ROOT / "site" / "public" / "charts"

IN_REPO_GENERATORS = (
    ("chart_calibration", ("calibration-grounded.svg", "calibration-reasoning.svg")),
    ("chart_reasoning_default", ("reasoning-default.svg",)),
    ("chart_error_lean", ("error-lean.svg",)),
    ("chart_ladder", ("math-ladder.svg",)),
    ("chart_loops", ("loop-repeats.svg",)),
    ("chart_npu", ("npu-vs-cpu.svg",)),
    ("chart_cuda", ("cuda-kev-band.svg", "cuda-graphs.svg", "cuda-probe.svg")),
    ("chart_thinking", ("thinking-off-vs-on.svg",)),
    ("chart_pilot_thinking", ("pilot-thinking-budget.svg",)),
    ("chart_critic_catch", ("critic-catch.svg",)),
    ("chart_critic_calls", ("critic-calls.svg",)),
    ("chart_confirmation_slots", ("critic-confirmation-slots.svg",)),
    ("chart_desk_vram", ("desk-vram.svg",)),
)


def load_charts():
    spec = importlib.util.spec_from_file_location("make_charts_all", CHARTS / "make_charts.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class InRepoChartGeneratorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        out = Path(cls.tmp.name)
        cls.mod = load_charts()
        cls.mod.HERE = out / "charts"
        cls.mod.SITE_CHARTS = out / "site"
        cls.mod.HERE.mkdir()
        for fn_name, _ in IN_REPO_GENERATORS:
            getattr(cls.mod, fn_name)()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_every_in_repo_generator_matches_committed_svgs_byte_for_byte(self):
        for fn_name, names in IN_REPO_GENERATORS:
            for name in names:
                with self.subTest(generator=fn_name, svg=name):
                    generated = (self.mod.HERE / name).read_bytes()
                    site_copy = (self.mod.SITE_CHARTS / name).read_bytes()
                    self.assertIn(b"<svg", generated)
                    self.assertNotIn(b"\r\n", generated, f"generated {name} has CRLF")
                    self.assertEqual(generated, site_copy, f"site copy drifted for {name}")

                    committed_charts = (CHARTS / name).read_bytes()
                    committed_site = (SITE / name).read_bytes()
                    self.assertNotIn(b"\r\n", committed_charts, f"experiments/charts/{name} has CRLF")
                    self.assertNotIn(b"\r\n", committed_site, f"site/public/charts/{name} has CRLF")
                    self.assertEqual(generated, committed_charts, f"experiments/charts/{name} drifted")
                    self.assertEqual(generated, committed_site, f"site/public/charts/{name} drifted")


class VocalChartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        out = Path(self.tmp.name)
        self.mod = load_charts()
        self.mod.HERE = out / "charts"
        self.mod.SITE_CHARTS = out / "site"
        self.mod.HERE.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_chart_vocal_skips_when_external_clone_is_missing(self):
        stdout = io.StringIO()
        with mock.patch.object(self.mod, "load_external", return_value=None) as mocked:
            with contextlib.redirect_stdout(stdout):
                self.mod.chart_vocal()
        self.assertGreaterEqual(mocked.call_count, 1)
        self.assertIn("skip vocal charts", stdout.getvalue())
        self.assertFalse((self.mod.HERE / "vocal-timing.svg").exists())
        self.assertFalse((self.mod.HERE / "vocal-pitch.svg").exists())

    def test_chart_vocal_renders_timing_and_pitch_svgs_from_external_receipts(self):
        def fake_load_external(_src, rel_path):
            if rel_path.endswith("receipt.json"):
                return {
                    "table": [
                        {"err_ms": 8.0, "pass": True, "reason": "ok"},
                        {"err_ms": -22.5, "pass": True, "reason": "ok"},
                        {"err_ms": 65.0, "pass": False, "reason": "late:drift"},
                        {"err_ms": 210.0, "pass": False, "reason": "late:drift"},
                        {"err_ms": None, "pass": False, "reason": "no-rise-in-window:short"},
                    ]
                }
            if rel_path.endswith("pitch.json"):
                return {
                    "global_offset_cents": -3.5,
                    "scatter_sd_cents": 14.2,
                    "rows": [
                        {"midi": 60, "cents_median": 5.0, "status": "PASS"},
                        {"midi": 62, "cents_median": -32.0, "status": "WARN"},
                        {"midi": 64, "cents_median": 75.0, "status": "FAIL"},
                        {"midi": 66, "cents_median": None, "status": "UNVOICED"},
                    ],
                }
            raise AssertionError(f"unexpected external path: {rel_path}")

        with mock.patch.object(self.mod, "load_external", side_effect=fake_load_external):
            self.mod.chart_vocal()

        for name in ("vocal-timing.svg", "vocal-pitch.svg"):
            raw = (self.mod.HERE / name).read_bytes()
            self.assertNotIn(b"\r\n", raw)
            self.assertEqual(raw, (self.mod.SITE_CHARTS / name).read_bytes())
            text = raw.decode("utf-8")
            self.assertIn("<svg", text)
            for _, song_name in self.mod.SONGS:
                self.assertIn(song_name, text)

        timing_text = (self.mod.HERE / "vocal-timing.svg").read_text(encoding="utf-8")
        self.assertIn("40 ms gate", timing_text)
        self.assertIn("2/5 syllables pass", timing_text)
        self.assertIn("late: 2", timing_text)
        self.assertIn("no-rise-in-window: 1", timing_text)

        pitch_text = (self.mod.HERE / "vocal-pitch.svg").read_text(encoding="utf-8")
        self.assertIn("2/4 notes pass or warn", pitch_text)
        self.assertIn("global offset -3.5 c", pitch_text)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        out = Path(self.tmp.name)
        self.mod = load_charts()
        self.mod.HERE = out / "charts"
        self.mod.SITE_CHARTS = out / "site"
        self.mod.HERE.mkdir()
        self.mod.INPUTS.clear()
        self.mod.EXTERNAL.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_records_sha256_and_external_entries_in_temp_dir(self):
        sample_path = ROOT / "experiments" / "e4b" / "results" / "pilot.json"
        rel = sample_path.relative_to(ROOT).as_posix()
        self.mod.load(sample_path)
        self.mod.EXTERNAL["mcp-tool-shop-org/ai-jam-sessions@5aa092c4fe:receipt.json"] = {
            "sha256": "0" * 64
        }

        committed_before = (CHARTS / "manifest.json").read_bytes()
        self.mod.manifest()

        manifest_path = self.mod.HERE / "manifest.json"
        self.assertTrue(manifest_path.is_file())
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(data["repo"], "mcp-tool-shop-org/rnd")
        self.assertIn(rel, data["inputs"])
        expected_sha = hashlib.sha256(sample_path.read_bytes()).hexdigest()
        self.assertEqual(data["inputs"][rel]["sha256"], expected_sha)
        self.assertTrue(data["inputs"][rel]["commit"])
        self.assertEqual(
            data["external"],
            {"mcp-tool-shop-org/ai-jam-sessions@5aa092c4fe:receipt.json": {"sha256": "0" * 64}},
        )
        self.assertEqual(committed_before, (CHARTS / "manifest.json").read_bytes())


if __name__ == "__main__":
    unittest.main()
