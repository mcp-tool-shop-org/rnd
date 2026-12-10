"""Offline tests for scripts/weekly_watch_scout.py and docs/watchlist.json validity."""
from __future__ import annotations

import datetime as dt
import json
import tempfile
import unittest
from pathlib import Path

from mcptoolshop_rnd import watch as rnd_watch
from scripts import weekly_watch_scout as scout

REPO_ROOT = Path(__file__).resolve().parent.parent


class WeeklyWatchScoutTests(unittest.TestCase):
    def test_live_watchlist_json_loads_cleanly_with_active_stack(self) -> None:
        sources = rnd_watch.load_watchlist(REPO_ROOT / "docs" / "watchlist.json")
        ids = {s["id"] for s in sources}
        for required in (
            "openssf-scorecard",
            "attest-build-provenance",
            "niantic-spz",
            "gsplat",
            "google-colab-cli",
            "fast-check",
            "vitest",
            "starlight",
            "world-models-hf",
        ):
            self.assertIn(required, ids)

    def test_offline_scout_collects_recent_entries_and_renders_skeleton(self) -> None:
        packet = scout.build_scout_packet(
            REPO_ROOT,
            days=14,
            today=dt.date(2026, 12, 10),
            offline=True,
        )
        self.assertEqual(packet["schema"], "rnd-weekly-watch-scout/v1")
        self.assertEqual(packet["generated_date"], "2026-12-10")
        self.assertTrue(packet["upstream"]["offline"])
        self.assertGreaterEqual(packet["upstream"]["source_count"], 25)
        entry_ids = {e["id"] for e in packet["local"]["entries"]}
        self.assertIn("2026-12-10-charter-worlds-local-5090-world-models-and-3dgs", entry_ids)
        self.assertNotIn("{{id}}", entry_ids)
        self.assertTrue(all(not e["path"].endswith("_template.md") for e in packet["local"]["entries"]))
        brief_slugs = {b["slug"] for b in packet["local"]["briefs"]}
        self.assertIn("openssf-and-runtime-sandbox-hardening", brief_slugs)

        md = scout.render_dossier_markdown(packet)
        self.assertIn("# Weekly Watch Scout Dossier — 2026-12-10", md)
        self.assertIn('title: "The watch: week of 10 December"', md)
        self.assertIn("order: -20261210", md)

    def test_cli_writes_json_and_markdown_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            json_out = Path(tmp) / "scout.json"
            md_out = Path(tmp) / "scout.md"
            rc = scout.main([
                "--library",
                str(REPO_ROOT),
                "--days",
                "7",
                "--offline",
                "--json-out",
                str(json_out),
                "--md-out",
                str(md_out),
            ])
            self.assertEqual(rc, 0)
            loaded = json.loads(json_out.read_text(encoding="utf-8"))
            self.assertEqual(loaded["schema"], "rnd-weekly-watch-scout/v1")
            self.assertIn("Weekly Watch Scout Dossier", md_out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
