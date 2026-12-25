"""Offline tests for scripts/weekly_watch_scout.py and docs/watchlist.json validity."""
from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
        self.assertFalse(packet["degraded"])
        self.assertEqual(packet["warnings"], [])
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
        self.assertNotIn("Degraded collection notice", md)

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

    def test_parse_simple_frontmatter_handles_bom_and_nested_quotes(self) -> None:
        raw = (
            '\ufeff---\n'
            'title: "Alpha \'beta\' release"\n'
            "description: 'Single \"nested\" quotes'\n"
            "date: 2026-12-20\n"
            "tags:\n"
            "  - ignored\n"
            "---\n"
            "body\n"
        )
        meta = scout._parse_simple_frontmatter(raw)
        self.assertEqual(meta["title"], "Alpha 'beta' release")
        self.assertEqual(meta["description"], 'Single "nested" quotes')
        self.assertEqual(meta["date"], "2026-12-20")
        self.assertEqual(scout._parse_simple_frontmatter("no frontmatter here"), {})

    def test_online_collectors_and_state_persistence_mocked(self) -> None:
        def fake_gh(args, timeout=20, *, errors=None):
            endpoint = args[1]
            if endpoint.startswith("orgs/mcp-tool-shop-org/repos"):
                return [
                    {"full_name": "mcp-tool-shop-org/tool-a", "pushed_at": "2026-12-20T00:00:00Z"},
                    {"full_name": "mcp-tool-shop-org/old-repo", "pushed_at": "2026-01-01T00:00:00Z"},
                ]
            if endpoint.startswith("repos/mcp-tool-shop-org/tool-a/releases"):
                return [
                    {
                        "tag_name": "v1.2.0",
                        "name": "v1.2.0",
                        "draft": False,
                        "published_at": "2026-12-20T10:00:00Z",
                        "html_url": "https://github.com/mcp-tool-shop-org/tool-a/releases/tag/v1.2.0",
                    },
                    {
                        "tag_name": "v1.3.0-draft",
                        "draft": True,
                        "published_at": "2026-12-21T00:00:00Z",
                        "html_url": "https://example.invalid/draft",
                    },
                ]
            if endpoint.startswith("repos/mcp-tool-shop-org/rnd-data/commits"):
                return [
                    {
                        "sha": "abcdef1234567890",
                        "html_url": "https://github.com/mcp-tool-shop-org/rnd-data/commit/abcdef1",
                        "commit": {
                            "message": "runs: add new telemetry\n\ndetails",
                            "committer": {"date": "2026-12-19T05:00:00Z"},
                        },
                    }
                ]
            return []

        fake_report = {
            "checked": "2026-12-21T00:00:00+00:00",
            "new_total": 1,
            "unknown": ["unreachable-src"],
            "sources": [
                {
                    "id": "moved-src",
                    "kind": "github-release",
                    "url": "https://github.com/org/moved",
                    "why": "track runtime updates",
                    "new": [
                        {
                            "key": "v2.0.0",
                            "title": "v2.0.0 release",
                            "url": "https://github.com/org/moved/releases/v2.0.0",
                            "date": "2026-12-20",
                        }
                    ],
                    "latest": {"key": "v2.0.0", "title": "v2.0.0 release", "date": "2026-12-20"},
                },
                {
                    "id": "unreachable-src",
                    "kind": "rss",
                    "url": "https://example.invalid/feed",
                    "new": [],
                    "unknown": "HTTP 503",
                },
            ],
        }
        fake_new_state = {"moved-src": {"seen": ["v2.0.0"]}}

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "watch_state.json"
            with (
                mock.patch.object(scout, "_run_gh_json", side_effect=fake_gh),
                mock.patch.object(rnd_watch, "check", return_value=(dict(fake_report), fake_new_state)) as mock_check,
            ):
                packet = scout.build_scout_packet(
                    REPO_ROOT,
                    days=7,
                    today=dt.date(2026, 12, 21),
                    offline=False,
                    state_path=state_path,
                    save_state=True,
                    orgs=("mcp-tool-shop-org",),
                )
            mock_check.assert_called_once()
            self.assertTrue(state_path.is_file())
            self.assertEqual(json.loads(state_path.read_text(encoding="utf-8")), fake_new_state)
            self.assertFalse(packet["degraded"])
            self.assertEqual(len(packet["studio_releases"]), 1)
            self.assertEqual(packet["studio_releases"][0]["tag"], "v1.2.0")
            self.assertEqual(len(packet["rnd_data_commits"]), 1)
            self.assertEqual(packet["rnd_data_commits"][0]["sha"], "abcdef1")

            md = scout.render_dossier_markdown(packet)
            self.assertIn("### `moved-src` (github-release)", md)
            self.assertIn("[v2.0.0 release](https://github.com/org/moved/releases/v2.0.0)", md)
            self.assertIn("### Unreachable sources", md)
            self.assertIn("`unreachable-src`: HTTP 503", md)
            self.assertIn("### Public studio releases", md)
            self.assertIn("mcp-tool-shop-org/tool-a `v1.2.0`", md)
            self.assertIn("### New `rnd-data` raw telemetry commits", md)
            self.assertIn("`abcdef1`", md)

    def test_f6ef7de5a_gh_errors_recorded_and_rendered_as_degraded(self) -> None:
        errors: list[dict[str, str]] = []
        err_buf = io.StringIO()
        with contextlib.redirect_stderr(err_buf):
            with mock.patch.object(scout.subprocess, "run", side_effect=FileNotFoundError("no gh")):
                self.assertIsNone(scout._run_gh_json(["api", "orgs/x/repos"], errors=errors))
            with mock.patch.object(scout.subprocess, "run", side_effect=subprocess.TimeoutExpired(["gh"], 20)):
                self.assertIsNone(scout._run_gh_json(["api", "orgs/x/repos"], errors=errors))
            with mock.patch.object(
                scout.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["gh"], 1, "", "HTTP 403 rate limit exceeded"),
            ):
                self.assertIsNone(scout._run_gh_json(["api", "orgs/x/repos"], errors=errors))
            with mock.patch.object(
                scout.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["gh"], 0, "{not-json", ""),
            ):
                self.assertIsNone(scout._run_gh_json(["api", "orgs/x/repos"], errors=errors))

        self.assertEqual(len(errors), 4)
        stderr_out = err_buf.getvalue()
        self.assertIn("gh executable unavailable", stderr_out)
        self.assertIn("timed out", stderr_out)
        self.assertIn("HTTP 403 rate limit exceeded", stderr_out)
        self.assertIn("invalid JSON", stderr_out)

        with (
            mock.patch.object(
                scout.subprocess,
                "run",
                return_value=subprocess.CompletedProcess(["gh"], 1, "", "HTTP 401 Bad credentials"),
            ),
            mock.patch.object(
                rnd_watch,
                "check",
                return_value=({"checked": "2026-12-21T00:00:00Z", "new_total": 0, "unknown": [], "sources": []}, {}),
            ),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            packet = scout.build_scout_packet(
                REPO_ROOT,
                days=7,
                today=dt.date(2026, 12, 21),
                offline=False,
                orgs=("mcp-tool-shop-org",),
            )
        self.assertTrue(packet["degraded"])
        self.assertGreaterEqual(len(packet["warnings"]), 2)
        md = scout.render_dossier_markdown(packet)
        self.assertIn("Degraded collection notice", md)
        self.assertIn("HTTP 401 Bad credentials", md)

    def test_f0c1d6302_cli_stdout_utf8_under_cp1252(self) -> None:
        env = dict(os.environ)
        env["PYTHONIOENCODING"] = "cp1252"
        env["PYTHONPATH"] = str(REPO_ROOT)
        proc = subprocess.run(
            [
                sys.executable,
                str(REPO_ROOT / "scripts" / "weekly_watch_scout.py"),
                "--library",
                str(REPO_ROOT),
                "--offline",
                "--days",
                "7",
            ],
            env=env,
            capture_output=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", errors="replace"))
        decoded = proc.stdout.decode("utf-8")
        self.assertIn("Weekly Watch Scout Dossier", decoded)
        self.assertIn("→", decoded)

    def test_f0c1d6302_stdout_fallback_without_reconfigure(self) -> None:
        class NarrowBufferedStream:
            encoding = "cp1252"

            def __init__(self) -> None:
                self.buffer = io.BytesIO()

            def write(self, text: str) -> int:
                text.encode("cp1252")
                return len(text)

        class NarrowUnbufferedStream:
            encoding = "cp1252"

            def __init__(self) -> None:
                self.chunks: list[str] = []

            def write(self, text: str) -> int:
                encoded = text.encode("cp1252")
                self.chunks.append(encoded.decode("cp1252"))
                return len(text)

        buffered = NarrowBufferedStream()
        with mock.patch.object(sys, "stdout", buffered):
            scout._write_stdout_utf8("Window: a → b\n")
        self.assertEqual(buffered.buffer.getvalue().decode("utf-8"), "Window: a → b\n")

        unbuffered = NarrowUnbufferedStream()
        with mock.patch.object(sys, "stdout", unbuffered):
            scout._write_stdout_utf8("Window: a → b\n")
        self.assertEqual("".join(unbuffered.chunks), "Window: a ? b\n")

    def test_fe64e29f3_save_state_flag_validation(self) -> None:
        err_missing = io.StringIO()
        with contextlib.redirect_stderr(err_missing):
            with self.assertRaises(SystemExit) as cm_missing:
                scout.main(["--library", str(REPO_ROOT), "--offline", "--days", "7", "--save-state"])
        self.assertEqual(cm_missing.exception.code, 2)
        self.assertIn("--save-state requires --state <path>", err_missing.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "state.json"
            err_offline = io.StringIO()
            with contextlib.redirect_stderr(err_offline):
                with self.assertRaises(SystemExit) as cm_offline:
                    scout.main([
                        "--library",
                        str(REPO_ROOT),
                        "--offline",
                        "--days",
                        "7",
                        "--save-state",
                        "--state",
                        str(state_path),
                    ])
            self.assertEqual(cm_offline.exception.code, 2)
            self.assertIn("--save-state cannot be used with --offline", err_offline.getvalue())
            self.assertFalse(state_path.exists())

    def test_f_ada7e771_render_dossier_markdown_empty_fields_and_escaping(self) -> None:
        packet = {
            "schema": "rnd-weekly-watch-scout/v1",
            "generated_date": "2026-12-25",
            "since_date": "2026-12-18",
            "days": 7,
            "degraded": False,
            "warnings": [],
            "upstream": {
                "source_count": 1,
                "new_total": 1,
                "unknown": [],
                "sources": [
                    {
                        "id": "demo-src",
                        "kind": "rss",
                        "url": "https://example.invalid/feed",
                        "why": "line1\r\nline2",
                        "new": [
                            {
                                "key": "k1",
                                "title": "Fix [unclosed\r\nnewline] title",
                                "url": "https://example.invalid/a(b) c",
                                "date": "",
                            }
                        ],
                    }
                ],
            },
            "local": {
                "briefs": [
                    {"slug": "b1", "date": "2026-12-20", "title": "Brief [x]", "description": ""},
                ],
                "entries": [],
            },
            "studio_releases": [
                {"repo": "org/repo", "tag": "v1.0.0", "published_at": "", "url": ""},
            ],
            "rnd_data_commits": [
                {"sha": "1234567", "date": "", "message": "runs: add\nmore", "url": ""},
            ],
        }
        md = scout.render_dossier_markdown(packet)
        self.assertIn("- *Why we watch it:* line1 line2", md)
        self.assertIn(r"- [Fix \[unclosed newline\] title](https://example.invalid/a%28b%29%20c) `undated`", md)
        self.assertNotIn(" ``", md)
        self.assertIn(r"- **[Brief \[x\]](../../briefs/b1/)** (`2026-12-20`)", md)
        self.assertNotIn("(`2026-12-20`) — ", md)
        self.assertIn("- **org/repo `v1.0.0`**\n", md)
        self.assertNotIn("(``):", md)
        self.assertIn("- `1234567`: runs: add more\n", md)
        self.assertNotIn("()", md)

        empty_packet = {
            "schema": "rnd-weekly-watch-scout/v1",
            "generated_date": "2026-12-25",
            "since_date": "2026-12-18",
            "days": 7,
            "degraded": False,
            "warnings": [],
            "upstream": {"source_count": 0, "new_total": 0, "unknown": [], "sources": []},
            "local": {"briefs": [], "entries": []},
            "studio_releases": [],
            "rnd_data_commits": [],
        }
        empty_md = scout.render_dossier_markdown(empty_packet)
        self.assertIn("_No local `rnd` changes, public studio releases, or `rnd-data` commits in this window._", empty_md)


if __name__ == "__main__":
    unittest.main()
