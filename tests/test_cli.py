"""End-to-end tests of the rnd command line against a throwaway library."""

import base64
import contextlib
import io
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import catalog, cli, frontmatter, release

from .test_rnd import ENTRY, write

REPO = Path(__file__).resolve().parent.parent

OTHER = (ENTRY.replace("2026-01-02-sample", "2026-01-03-other").replace("Sample entry", "Other entry")
         .replace("relevance: watch", "relevance: act").replace("[[2026-01-03-other]]", "[[2026-01-02-sample]]"))

INSTRUMENT = """---
id: tool-x
title: Tool X
date: 2026-01-02
kind: instrument
relevance: reference
fields: [studio-tooling]
instrument_status: shipped
invoke: "python -m toolx"
when: "When x is needed."
---

## Summary

A tool.
"""


def make_library(root):
    write(root, "entries/2026/2026-01-02-sample.md", ENTRY)
    write(root, "entries/2026/2026-01-03-other.md", OTHER)
    write(root, "instruments/tool-x.md", INSTRUMENT)
    write(root, "instruments/tool-y.md", INSTRUMENT.replace("tool-x", "tool-y").replace("Tool X", "Tool Y")
          .replace("instrument_status: shipped", "instrument_status: planned").replace('when: "When x is needed."\n', ""))
    shutil.copy(REPO / "entries" / "_template.md", write(root, "entries/_template.md", ""))
    write(root, "catalogs/demo/source.json", json.dumps({"repo": "x/y", "families": ["nemo-rl"]}))
    write(root, "catalogs/demo/catalog.json", json.dumps({
        "upstream": "https://github.com/x/y", "ref": "abc123", "synced_at": "2026-01-02", "license": "MIT",
        "lanes": [{"title": "GPU Development", "description": "", "count": 1}],
        "items": [{"name": "tilegym-cutile-python", "family": "tilegym", "lanes": ["GPU Development"],
                   "description": "Write cuTile kernels", "license": "", "path": "p", "url": "u"},
                  {"name": "nemo-rl-docs", "family": "nemo-rl", "lanes": [],
                   "description": "NeMo RL docs", "license": "", "path": "p2", "url": "u2"}]}))
    write(root, "catalogs/demo/review.json", json.dumps({
        "families": {"tilegym": {"fit": "adjacent", "note": "kernel kit"}},
        "items": {"nemo-rl-docs": {"fit": "general", "note": "docs only"}}}))
    write(root, "mcptoolshop_rnd/__init__.py", '"""stub"""\n\n__version__ = "1.0.0"\n')
    write(root, "CHANGELOG.md", "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n")


def make_readouts(root):
    kb = root / "vocology-knowledge"
    kb.mkdir(parents=True)
    con = sqlite3.connect(kb / "findings.db")
    con.execute("CREATE VIRTUAL TABLE findings_fts USING fts5(slug, name, claim)")
    con.execute("INSERT INTO findings_fts VALUES ('mushra', 'MUSHRA', 'Post-screen listeners.')")
    con.commit()
    con.close()
    (root / "index.json").write_text(json.dumps({"knowledge_bases": [
        {"name": "vocology-knowledge", "noun": "findings", "entries": 1, "what": "singing",
         "db": "vocology-knowledge/findings.db", "fts": "findings_fts"},
        {"name": "broken-knowledge", "db": "x.db", "fts": "bad name"},
    ]}), encoding="utf-8")


class CliBase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)
        make_library(self.root)
        patcher = mock.patch.object(cli, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        env = mock.patch.dict("os.environ", {"RND_DB": str(self.root / "rnd.db")})
        env.start()
        self.addCleanup(env.stop)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()


class ReadCommandTests(CliBase):
    def test_build_check_and_stats(self):
        code, out, _ = self.run_cli("build")
        self.assertEqual(code, 0)
        self.assertIn("4 entries", out)  # 2 entries + 2 instruments
        code, out, _ = self.run_cli("check")
        self.assertEqual((code, "0 errors" in out), (0, True))
        code, out, _ = self.run_cli("stats")
        self.assertIn("by_kind:", out)
        self.assertIn("catalogue demo: 2 items @ abc123", out)
        code, out, _ = self.run_cli("stats", "--json")
        self.assertEqual(json.loads(out)["entries"], 4)

    def test_check_and_build_report_errors(self):
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("'date' must be", err)
        code, _, err = self.run_cli("build")
        self.assertEqual(code, 1)
        self.assertIn("INDEX_INVALID", err)

    def test_search_text_json_filters_and_raw_errors(self):
        code, out, _ = self.run_cli("search", "cuda", "graphs")
        self.assertEqual(code, 0)
        self.assertIn("2026-01-02-sample", out)
        code, out, _ = self.run_cli("search", "cuTile")
        self.assertIn("Catalogue items (1)", out)
        self.assertIn("fit:adjacent", out)
        code, out, _ = self.run_cli("search", "nothingmatchesthis")
        self.assertIn("no matches", out)
        code, out, _ = self.run_cli("search", "graphs", "--kind", "finding", "--field", "gpu-computing", "--json")
        self.assertEqual(len(json.loads(out)["entries"]), 2)
        code, out, _ = self.run_cli("search", "graphs", "--entries-only", "--limit", "1")
        self.assertNotIn("Catalogue", out)
        code, _, err = self.run_cli("search", "AND", "OR", "--raw")
        self.assertEqual(code, 2)
        self.assertIn("QUERY_INVALID", err)
        for bad_limit in ("0", "-1"):
            code, _, err = self.run_cli("search", "cuda", "--limit", bad_limit)
            self.assertEqual(code, 2)
            self.assertIn("USAGE", err)

    def test_show_entry_item_and_missing(self):
        code, out, _ = self.run_cli("show", "2026-01-02-sample")
        self.assertEqual(code, 0)
        self.assertIn("linked from: 2026-01-03-other", out)
        self.assertIn("CUDA graphs cut launch overhead", out)
        code, out, _ = self.run_cli("show", "2026-01-02-sample", "--json")
        data = json.loads(out)
        self.assertEqual(data["claims"][0]["confidence"], "verified")
        self.assertEqual(data["sources"][2]["tier"], "rig")
        code, out, _ = self.run_cli("show", "demo:nemo-rl-docs")
        self.assertIn("note: docs only", out)
        code, _, err = self.run_cli("show", "sample")
        self.assertEqual(code, 2)
        self.assertIn("did you mean: 2026-01-02-sample", err)
        code, _, err = self.run_cli("show", "zzz")
        self.assertIn("try `rnd search", err)

    def test_list_filters(self):
        code, out, _ = self.run_cli("list")
        self.assertIn("4 entries", out)
        code, out, _ = self.run_cli("list", "--relevance", "act", "--kind", "finding", "--status", "active")
        self.assertIn("2026-01-03-other", out)
        self.assertNotIn("2026-01-02-sample", out)
        code, out, _ = self.run_cli("list", "--field", "gpu-computing", "--tag", "cuda", "--json")
        self.assertEqual(sorted(r["id"] for r in json.loads(out)), ["2026-01-02-sample", "2026-01-03-other"])

    def test_tools(self):
        code, out, _ = self.run_cli("tools")
        self.assertIn("tool-x", out)
        self.assertIn("invoke: python -m toolx", out)
        self.assertIn("when:   When x is needed.", out)
        code, out, _ = self.run_cli("tools", "--status", "planned", "--json")
        self.assertEqual([r["id"] for r in json.loads(out)], ["tool-y"])

    def test_catalog_views(self):
        code, out, _ = self.run_cli("catalog", "lanes", "demo")
        self.assertIn("GPU Development", out)
        code, out, _ = self.run_cli("catalog", "families", "demo")
        self.assertIn("tilegym", out)
        code, out, _ = self.run_cli("catalog", "list", "demo")
        self.assertIn("2 items", out)
        code, out, _ = self.run_cli("catalog", "list", "demo", "--fit", "adjacent", "--family", "tilegym",
                                    "--lane", "GPU Development", "--json")
        self.assertEqual([r["name"] for r in json.loads(out)], ["tilegym-cutile-python"])

    def test_sql(self):
        code, out, _ = self.run_cli("sql", "SELECT count(*) AS n FROM entries")
        self.assertEqual(out.strip(), "4")
        code, out, _ = self.run_cli("sql", "SELECT 1 AS one", "--json")
        self.assertEqual(json.loads(out), [{"one": 1}])
        code, _, err = self.run_cli("sql", "DELETE FROM entries")
        self.assertEqual(code, 2)
        self.assertIn("SQL_ERROR", err)
        # ATTACH DATABASE (plain path and URI) and PRAGMA/DETACH must be rejected and create no files.
        pwn_path = self.root / "pwned.db"
        pwn_uri = f"{pwn_path.resolve().as_uri()}?mode=rwc"
        for stmt in (
            f"ATTACH DATABASE '{pwn_path}' AS pwn",
            f"ATTACH DATABASE '{pwn_uri}' AS pwn",
            "DETACH DATABASE main",
            "PRAGMA query_only = OFF",
            "PRAGMA table_info(entries)",
            "PRAGMA main.data_version",
        ):
            code, _, err = self.run_cli("sql", stmt)
            self.assertEqual(code, 2, stmt)
            self.assertIn("SQL_ERROR", err, stmt)
        self.assertFalse(pwn_path.exists())
        # FTS5 MATCH and recursive CTE queries continue to work under the strict authorizer.
        code, out, err = self.run_cli(
            "sql", "SELECT id FROM entries_fts WHERE entries_fts MATCH 'sample'", "--json"
        )
        self.assertEqual(code, 0, err)
        self.assertIn("2026-01-02-sample", [r["id"] for r in json.loads(out)])
        code, out, err = self.run_cli(
            "sql",
            "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x + 1 FROM cnt WHERE x < 3) SELECT x FROM cnt",
            "--json",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), [{"x": 1}, {"x": 2}, {"x": 3}])
        # store.connect itself enforces PRAGMA query_only = ON.
        con, _ = cli.store.connect(self.root, rebuild=False)
        with contextlib.closing(con):
            self.assertEqual(con.execute("PRAGMA query_only").fetchone()[0], 1)
        code, out, err = self.run_cli(
            "sql", "SELECT id FROM entries ORDER BY id", "--limit", "2", "--json"
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 2)
        self.assertIn("truncated at 2 row(s)", err)
        for bad_lim in ("0", "-5", str(cli.SQL_MAX_LIMIT + 1)):
            code, _, err = self.run_cli("sql", "SELECT 1", "--limit", bad_lim)
            self.assertEqual(code, 2)
            self.assertIn("USAGE", err)

    def test_sql_headers_empty_notice_search_flags_catalog_missing_and_db_dir(self):
        code, out, err = self.run_cli("sql", "SELECT id, kind FROM entries ORDER BY id LIMIT 1", "--header")
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        self.assertEqual(lines[0], "id | kind")
        self.assertTrue(lines[1].startswith("2026-01-02-sample | finding"))

        code, out, err = self.run_cli("sql", "SELECT id FROM entries WHERE 1=0")
        self.assertEqual(code, 0)
        self.assertEqual(out, "")
        self.assertIn("0 rows", err)

        code, out, err = self.run_cli("sql", "SELECT id FROM entries WHERE 1=0", "--header")
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "id")
        self.assertIn("0 rows", err)

        code, out, err = self.run_cli("sql", "SELECT id FROM entries WHERE 1=0", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), [])
        self.assertEqual(err, "")

        # Incompatible search flags fail cleanly without recording a false miss.
        miss_file = self.root / "rnd.misses.jsonl"
        code, _, err = self.run_cli("search", "cuda", "--entries-only", "--catalog-only")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)
        for flag_args in (("--kind", "finding"), ("--field", "gpu-computing")):
            code, _, err = self.run_cli("search", "cuda", "--catalog-only", *flag_args)
            self.assertEqual(code, 2)
            self.assertIn("USAGE", err)
        self.assertFalse(miss_file.exists())

        # Missing catalogue in lanes/families/list fails with NO_CATALOG and lists available ones.
        for action in ("lanes", "families", "list"):
            code, _, err = self.run_cli("catalog", action, "unknown-cat")
            self.assertEqual(code, 2, action)
            self.assertIn("NO_CATALOG", err, action)
            self.assertIn("available catalogues: demo", err, action)

        # --db pointing to an existing directory returns DB_ERROR (exit 2), not INTERNAL.
        db_dir = self.root / "db_as_dir"
        db_dir.mkdir()
        for cmd_args in (("--db", str(db_dir), "build"), ("--db", str(db_dir), "list")):
            code, _, err = self.run_cli(*cmd_args)
            self.assertEqual(code, 2, cmd_args)
            self.assertIn("DB_ERROR", err, cmd_args)
            self.assertIn("hint:", err, cmd_args)

        # datapack build --json emits structured JSON.
        write(self.root, "experiments/demo/data/a.txt", "hello")
        write(self.root, "datapacks/demo/spec.json", json.dumps({
            "title": "Demo pack",
            "description": "Demo",
            "include": ["data/*.txt"],
            "exclude": [],
            "licences": [{"applies_to": "data/*.txt", "licence": "MIT"}],
            "host": {"kind": "none"},
            "version": "1",
        }))
        code, out, err = self.run_cli("datapack", "build", "demo", "--source", "experiments/demo", "--json")
        self.assertEqual(code, 0, err)
        dp_payload = json.loads(out)
        self.assertEqual(dp_payload["name"], "demo")
        self.assertEqual(dp_payload["files"], 1)
        self.assertEqual(dp_payload["path"], "datapacks/demo/datapack.json")

    def test_show_handles_dashes_in_title_and_missing_or_unreadable_files_on_fallback_index(self):
        write(
            self.root,
            "entries/2026/2026-01-10-dashes.md",
            "---\n"
            "id: 2026-01-10-dashes\n"
            'title: "Alpha --- Beta"\n'
            "date: 2026-01-10\n"
            "kind: finding\n"
            "relevance: watch\n"
            "fields: [gpu-computing]\n"
            "---\n\n"
            "## Summary\n\nDash body content.\n\n"
            "## Sources\n\n- [rig] bench\n",
        )
        write(
            self.root,
            "questions/2026-01-10-q-dash.md",
            "---\n"
            "id: 2026-01-10-q-dash\n"
            'title: "Q --- dash"\n'
            "date: 2026-01-10\n"
            "status: open\n"
            "fields: [gpu-computing]\n"
            "---\n\n"
            "Question body.\n",
        )
        self.assertEqual(self.run_cli("build")[0], 0)
        code, out, err = self.run_cli("show", "2026-01-10-dashes")
        self.assertEqual(code, 0, err)
        self.assertIn("Dash body content.", out)
        self.assertNotIn("fields: [gpu-computing]", out)
        code, out, err = self.run_cli("show", "2026-01-10-q-dash")
        self.assertEqual(code, 0, err)
        self.assertIn("Question body.", out)

        # Fallback index when disk files vanish or become unreadable.
        (self.root / "entries/2026/2026-01-10-dashes.md").unlink()
        (self.root / "questions/2026-01-10-q-dash.md").write_bytes(b"\xff\xfe")
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        code, out, err = self.run_cli("show", "2026-01-10-dashes")
        self.assertEqual(code, 0, err)
        self.assertIn("showing the last good index", err)
        self.assertIn("Dash body content.", out)
        code, out, err = self.run_cli("show", "2026-01-10-q-dash")
        self.assertEqual(code, 0, err)
        self.assertIn("Question body.", out)

    def test_search_database_error_and_stats_missing_meta_degrade_cleanly(self):
        self.assertEqual(self.run_cli("build")[0], 0)
        with mock.patch("mcptoolshop_rnd.store.search", side_effect=sqlite3.DatabaseError("malformed")):
            code, _, err = self.run_cli("search", "cuda")
        self.assertEqual(code, 1)
        self.assertIn("INDEX_INVALID", err)

        con = sqlite3.connect(self.root / "rnd.db")
        con.execute("DELETE FROM meta WHERE key='built_at'")
        con.commit()
        con.close()
        code, out, err = self.run_cli("stats", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["built_at"], "unknown")

        # Corrupt DB + invalid entry halts with INDEX_INVALID instead of falling back to corrupt DB.
        (self.root / "rnd.db").write_bytes(b"corrupt")
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        code, _, err = self.run_cli("list")
        self.assertEqual(code, 1)
        self.assertIn("INDEX_INVALID", err)
        self.assertNotIn("showing the last good index", err)

    def test_invalid_index_without_previous_build(self):
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        code, _, err = self.run_cli("list")
        self.assertEqual(code, 1)
        self.assertIn("INDEX_INVALID", err)

    def test_stale_index_warning_keeps_last_good(self):
        self.run_cli("build")
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        code, out, err = self.run_cli("list")
        self.assertEqual(code, 0)
        self.assertIn("showing the last good index", err)

    def test_readouts(self):
        ro = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ro, True)
        make_readouts(ro)
        code, out, _ = self.run_cli("readouts", "--root", str(ro))
        self.assertIn("2 knowledge bases", out)
        code, out, err = self.run_cli("readouts", "listener", "--root", str(ro))
        self.assertIn("vocology-knowledge (findings)", out)
        self.assertIn("mushra", out)
        self.assertIn("broken-knowledge", err)
        code, out, _ = self.run_cli("readouts", "zzz", "--root", str(ro), "--json")
        self.assertEqual(json.loads(out), [])
        code, out, _ = self.run_cli("readouts", "zzz", "--root", str(ro))
        self.assertIn("no matches", out)
        code, _, err = self.run_cli("readouts", "x", "--root", str(ro / "nowhere"))
        self.assertEqual(code, 2)
        self.assertIn("READOUTS_MISSING", err)
        (ro / "index.json").write_text("{}", encoding="utf-8")
        code, _, err = self.run_cli("readouts", "--list", "--root", str(ro))
        self.assertIn("READOUTS_INDEX_INVALID", err)


class NewCommandTests(CliBase):
    def test_new_entry_instrument_and_errors(self):
        code, out, _ = self.run_cli("new", "A Test: Title!", "--date", "2026-02-03", "--field", "audio", "--tag", "x")
        self.assertEqual(out.strip(), "entries/2026/2026-02-03-a-test-title.md")
        text = (self.root / out.strip()).read_text(encoding="utf-8")
        self.assertIn('title: "A Test: Title!"', text)
        self.assertEqual(frontmatter.read(text)[0]["title"], "A Test: Title!")
        self.assertIn("fields: [audio]", text)
        code, out, _ = self.run_cli("new", "Kit", "--kind", "instrument", "--id", "kit")
        self.assertEqual(out.strip(), "instruments/kit.md")
        code, _, err = self.run_cli("new", "Kit", "--kind", "instrument", "--id", "kit")
        self.assertEqual(code, 2)
        self.assertIn("EXISTS", err)
        code, _, err = self.run_cli("new", "x", "--id", "Bad ID")
        self.assertIn("BAD_ID", err)

        # Missing or unreadable entries/_template.md returns TEMPLATE_MISSING cleanly.
        tpl = self.root / "entries" / "_template.md"
        tpl.write_bytes(b"\xff\xfe")
        code, _, err = self.run_cli("new", "Bad Template Bytes")
        self.assertEqual(code, 1)
        self.assertIn("TEMPLATE_MISSING", err)
        tpl.unlink()
        code, _, err = self.run_cli("new", "Missing Template")
        self.assertEqual(code, 1)
        self.assertIn("TEMPLATE_MISSING", err)
        self.assertIn("hint:", err)

    def test_new_validates_date_and_escapes_yaml_title(self):
        for bad_date in ("../..", "2026-1-2", "2026-02-30", ""):
            code, _, err = self.run_cli("new", "Safe title", "--date", bad_date, "--id", "safe-id")
            self.assertEqual(code, 2, bad_date)
            self.assertIn("BAD_DATE", err, bad_date)
        code, _, err = self.run_cli("new", "   ", "--id", "empty-title")
        self.assertEqual(code, 2)
        self.assertIn("BAD_TITLE", err)

        awkward = [
            ("e-awk-1", "Summary #1 note"),
            ("e-awk-2", "- leading dash: item"),
            ("e-awk-3", 'Mix "double" and \'single\' # hash'),
        ]
        for eid, title in awkward:
            code, out, err = self.run_cli("new", title, "--date", "2026-02-04", "--id", eid, "--field", "audio")
            self.assertEqual(code, 0, err)
            meta, _ = frontmatter.read((self.root / out.strip()).read_text(encoding="utf-8"))
            self.assertEqual(meta["title"], title)

        # Single-pass replacement keeps {{date}} / {{fields}} literal in title,
        # non-ASCII title falls back to 'entry', and --field/--tag quote safely.
        code, out, err = self.run_cli(
            "new", "Keep {{date}} & {{fields}}", "--date", "2026-02-05", "--id", "e-tpl",
            "--field", "a, b", "--tag", "x]y", "--tag", 'mix "q" and \'s\'', "--tag", "tag #1",
        )
        self.assertEqual(code, 0, err)
        meta, _ = frontmatter.read((self.root / out.strip()).read_text(encoding="utf-8"))
        self.assertEqual(meta["title"], "Keep {{date}} & {{fields}}")
        self.assertEqual(meta["fields"], ["a, b"])
        self.assertEqual(meta["tags"], ["x]y", 'mix "q" and \'s\'', "tag #1"])

        code, out, err = self.run_cli("new", "???", "--date", "2026-02-05")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "entries/2026/2026-02-05-entry.md")

        code, out, err = self.run_cli("check")
        self.assertEqual(code, 0, err or out)


class CatalogSyncTests(CliBase):
    def fake_gh(self, args):
        if args[:2] == ["api", "repos/x/y"]:
            return json.dumps({"license": {"spdx_id": "Apache-2.0"}})
        if args[1].startswith("repos/x/y/git/trees"):
            return json.dumps({"sha": "f" * 40, "tree": [
                {"path": "skills/nemo-rl-docs/SKILL.md"}, {"path": "skills/tilegym-cutile-python/SKILL.md"},
                {"path": "alt/tilegym-cutile-python/SKILL.md"}, {"path": "skills/broken/SKILL.md"},
                {"path": "README.md"}]})
        if args[1] == "graphql":
            texts = {
                "skills/nemo-rl-docs/SKILL.md": "---\nname: nemo-rl-docs\ndescription: NeMo RL\n  docs\nlicense: MIT\n---\n",
                "skills/tilegym-cutile-python/SKILL.md": "---\nname: tilegym-cutile-python\ndescription: cuTile\n---\n",
                "alt/tilegym-cutile-python/SKILL.md": "---\nname: tilegym-cutile-python\ndescription: alt copy\n---\n",
                "skills/broken/SKILL.md": "---\nname: broken\n",
            }
            query = args[3]
            data = {}
            for n, (path, text) in enumerate(t for t in texts.items() if f':{t[0]}"' in query):
                data[f"f{n}"] = {"text": text, "byteSize": len(text)}
            return json.dumps({"data": {"repository": data}})
        if "contents/lanes.json" in args[1]:
            groupings = {"groupings": [{"title": "Docs", "skills": ["nemo-rl-docs"]}]}
            return json.dumps({"content": base64.b64encode(json.dumps(groupings).encode()).decode()})
        raise AssertionError(args)

    def test_sync_writes_snapshot_and_rebuilds(self):
        write(self.root, "catalogs/demo/source.json", json.dumps({
            "repo": "x/y", "families": ["nemo-rl"], "groupings_file": "lanes.json", "prefer_prefix": "skills/"}))
        with mock.patch.object(catalog, "_gh", side_effect=self.fake_gh):
            code, out, _ = self.run_cli("catalog", "sync", "demo")
        self.assertEqual(code, 0)
        snap = json.loads((self.root / "catalogs/demo/catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(snap["license"], "Apache-2.0")
        self.assertEqual(snap["ref"], "f" * 40)
        by_name = {it["name"]: it for it in snap["items"]}
        self.assertEqual(by_name["nemo-rl-docs"]["description"], "NeMo RL docs")
        self.assertEqual(by_name["nemo-rl-docs"]["lanes"], ["Docs"])
        self.assertEqual(by_name["tilegym-cutile-python"]["path"], "skills/tilegym-cutile-python/SKILL.md")
        self.assertEqual(len(snap["unparsed"]), 1)
        self.assertIn("built rnd.db", out)

    def test_sync_json_emits_valid_json_and_routes_logs_to_stderr(self):
        write(self.root, "catalogs/demo/source.json", json.dumps({
            "repo": "x/y", "families": ["nemo-rl"], "groupings_file": "lanes.json", "prefer_prefix": "skills/"}))
        with mock.patch.object(catalog, "_gh", side_effect=self.fake_gh):
            code, out, err = self.run_cli("catalog", "sync", "demo", "--json")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["catalog"], "demo")
        self.assertEqual(payload["items"], 3)
        self.assertEqual(payload["unparsed"], 1)
        self.assertEqual(payload["counts"]["entries"], 4)
        self.assertIn("wrote catalogs/demo/catalog.json", err)

    def test_sync_errors(self):
        code, _, err = self.run_cli("catalog", "sync", "nope")
        self.assertEqual(code, 3)
        self.assertIn("CATALOG_UNKNOWN", err)
        with mock.patch.object(catalog.subprocess, "run", side_effect=FileNotFoundError):
            code, _, err = self.run_cli("catalog", "sync", "demo")
        self.assertIn("GH_MISSING", err)
        failed = subprocess.CompletedProcess([], 1, "", "boom")
        with mock.patch.object(catalog.subprocess, "run", return_value=failed):
            code, _, err = self.run_cli("catalog", "sync", "demo")
        self.assertIn("GH_FAILED", err)

    def test_missing_snapshot_is_a_warning(self):
        (self.root / "catalogs/demo/catalog.json").unlink()
        code, out, err = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("no catalog.json yet", err)


class BumpCommandTests(CliBase):
    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=self.root, check=True, capture_output=True)

    def test_bump_in_a_git_repo(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("tag", "-a", "v1.0.0", "-m", "v1.0.0")
        write(self.root, "entries/2026/2026-01-09-new.md", OTHER.replace("2026-01-03-other", "2026-01-09-new"))
        (self.root / "entries/2026/2026-01-02-sample.md").write_text(ENTRY + "\nmore\n", encoding="utf-8")
        write(self.root, "experiments/demo/README.md", "# demo\n")
        code, out, _ = self.run_cli("bump", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("would bump 1.0.0 -> 1.0.0.0.1 (changes since v1.0.0)", out)
        self.assertIn("1.0.0", (self.root / "mcptoolshop_rnd/__init__.py").read_text(encoding="utf-8"))
        code, out, _ = self.run_cli("bump", "micro", "--note", "a note")
        self.assertIn("bumped 1.0.0 -> 1.0.0.1.0", out)
        self.assertIn("- Added `2026-01-09-new`: Other entry", out)
        self.assertIn("- Updated `2026-01-02-sample`: Sample entry", out)
        self.assertIn("- Added experiment `demo`", out)
        self.assertIn("next: git add", out)
        self.assertIn('__version__ = "1.0.0.1.0"', (self.root / "mcptoolshop_rnd/__init__.py").read_text(encoding="utf-8"))
        self.assertIn("## [1.0.0.1.0]", (self.root / "CHANGELOG.md").read_text(encoding="utf-8"))

    def test_bump_without_git_history(self):
        with mock.patch.object(release, "_git", side_effect=release.ReleaseError("GIT_FAILED", "no git")):
            code, _, err = self.run_cli("bump")
        self.assertEqual(code, 3)
        self.assertIn("GIT_FAILED", err)

    def test_bump_bad_version_and_changelog(self):
        write(self.root, "mcptoolshop_rnd/__init__.py", "nothing here\n")
        code, _, err = self.run_cli("bump", "--dry-run")
        self.assertEqual(code, 2)
        self.assertIn("BAD_VERSION", err)
        write(self.root, "mcptoolshop_rnd/__init__.py", '__version__ = "1.0.0"\n')
        write(self.root, "CHANGELOG.md", "# Changelog\n")
        with mock.patch.object(release, "last_tag", return_value=None), \
                mock.patch.object(release, "changes", return_value=[]):
            code, _, err = self.run_cli("bump")
        self.assertIn("BAD_CHANGELOG", err)

    def test_bump_handles_non_ascii_paths_without_quotepath_escaping(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "init")
        self.git("tag", "-a", "v1.0.0", "-m", "v1.0.0")
        tracked_rel = "entries/2026/2026-01-08-naïve.md"
        write(self.root, tracked_rel,
              ENTRY.replace("2026-01-02-sample", "2026-01-08-naïve").replace("Sample entry", "Naïve note"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "add naive")
        renamed_rel = "entries/2026/2026-01-08-résumé.md"
        (self.root / tracked_rel).rename(self.root / renamed_rel)
        self.git("add", "-A")
        untracked_rel = "entries/2026/2026-01-10-café.md"
        write(self.root, untracked_rel,
              ENTRY.replace("2026-01-02-sample", "2026-01-10-café").replace("Sample entry", "Café note"))
        self.assertEqual(
            release.changes(self.root, "v1.0.0"),
            [("A", renamed_rel), ("A", untracked_rel)],
        )
        code, out, err = self.run_cli("bump", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("- Added `2026-01-08-résumé`: Naïve note", out)
        self.assertIn("- Added `2026-01-10-café`: Café note", out)


class RawStandaloneTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_raw_ingest_and_private_work_when_root_is_none(self):
        base = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, base, True)
        public, private, blobs = base / "pub", base / "priv", base / "blobs"
        write(public, "store.json", json.dumps({"schema": "rnd-data-store/v1"}))
        write(private, "README.md", "# private\n")
        blobs.mkdir()
        src = base / "src"
        write(src, "run1/log.txt", "clean output\n")
        priv_src = base / "priv-src"
        write(priv_src, "secret.txt", "top secret\n")

        rules_file = write(base, "rules.json", json.dumps({
            "schema": "rnd-data-rules/v1",
            "default": "unapproved",
            "public": [{"name": "*"}],
            "licences": [{"name": "*", "licence": "CC-BY-4.0"}],
        }))

        with mock.patch.object(cli, "ROOT", None), \
                mock.patch.dict("os.environ", {"RND_DATA_STORE_D": str(blobs)}):
            self.assertIsNone(cli._git_head())
            self.assertEqual(cli._pinned_text(), "")
            code, out, err = self.run_cli(
                "raw", "ingest", str(src), "--prefix", "standalone",
                "--rules", str(rules_file), "--commit", "abcdef1234567890",
                "--public", str(public), "--private", str(private),
            )
            self.assertEqual(code, 0, err)
            self.assertIn("ingested:", out)
            code, out, err = self.run_cli(
                "raw", "private", str(priv_src), "--as", "standalone-priv",
                "--public", str(public), "--private", str(private),
            )
            self.assertEqual(code, 0, err)
            self.assertIn("ingested:", out)

            # Action-specific hints and non-UTF-8 --reasons/--rules handling.
            code, _, err = self.run_cli("raw", "private", "--public", str(public), "--private", str(private))
            self.assertEqual(code, 2)
            self.assertIn("rnd raw private <folder> --as <name>", err)

            code, _, err = self.run_cli("raw", "ingest", str(src), "--public", str(public), "--private", str(private))
            self.assertEqual(code, 2)
            self.assertIn("hint:", err)

            code, _, err = self.run_cli("raw", "private", str(priv_src), "--public", str(public), "--private", str(private))
            self.assertEqual(code, 2)
            self.assertIn("rnd raw private <folder> --as <name>", err)

            bad_bytes = base / "bad.json"
            bad_bytes.write_bytes(b"\xff\xfe")
            for extra_flag, expected_code in (("--reasons", "RAW_IO"), ("--rules", "RULES_UNREADABLE")):
                code, _, err = self.run_cli(
                    "raw", "ingest", str(src), "--prefix", "standalone",
                    extra_flag, str(bad_bytes),
                    "--public", str(public), "--private", str(private),
                )
                self.assertEqual(code, 1, extra_flag)
                self.assertIn(expected_code, err, extra_flag)
                self.assertNotIn("INTERNAL", err, extra_flag)


class LibraryDiscoveryTests(CliBase):
    def test_find_root_order(self):
        nested = self.root / "entries" / "2026"
        with mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("RND_ROOT", None)
            self.assertEqual(cli.find_root(cwd=nested), self.root.resolve())
            self.assertEqual(cli.find_root(override=str(self.root)), self.root.resolve())
            os.environ["RND_ROOT"] = str(nested)
            self.assertEqual(cli.find_root(cwd=self.root), nested.resolve())
        elsewhere = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, elsewhere, True)
        with mock.patch.dict("os.environ", {}, clear=False), mock.patch.object(cli, "SOURCE_ROOT", elsewhere):
            os.environ.pop("RND_ROOT", None)
            self.assertIsNone(cli.find_root(cwd=elsewhere))
            with mock.patch.object(cli, "SOURCE_ROOT", self.root):
                self.assertEqual(cli.find_root(cwd=elsewhere), self.root)

    def test_library_flag_and_no_library(self):
        code, out, _ = self.run_cli("--library", str(self.root), "list", "--json")
        self.assertEqual(code, 0)
        self.assertIn("2026-01-02-sample", out)
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, True)
        code, _, err = self.run_cli("--library", str(empty), "list")
        self.assertEqual(code, 2)
        self.assertIn("NO_LIBRARY", err)
        self.assertIn(str(empty.resolve()), err)
        self.assertIn("--library", err)
        with mock.patch.object(cli, "ROOT", empty.resolve()), \
                mock.patch.dict("os.environ", {"RND_ROOT": str(empty)}, clear=False):
            code, _, err = self.run_cli("stats")
        self.assertEqual(code, 2)
        self.assertIn("NO_LIBRARY", err)
        self.assertIn(str(empty.resolve()), err)
        self.assertIn("$RND_ROOT", err)
        with mock.patch.object(cli, "ROOT", None), mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("RND_ROOT", None)
            code, _, err = self.run_cli("stats")
        self.assertIn("NO_LIBRARY", err)

    def test_parser_help_epilog_and_argument_descriptions(self):
        import argparse
        parser = cli.build_parser()
        top_help = parser.format_help()
        for needle in ("exit codes:", "environment variables:", "RND_ROOT", "RND_DB", "RND_NO_USAGE",
                       "RND_DATA", "RND_DATA_PRIVATE", "RND_READOUTS", "RND_WATCH_STATE"):
            self.assertIn(needle, top_help)
        sub_action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
        for name, sp in sub_action.choices.items():
            for action in sp._actions:
                if action.dest == "help":
                    continue
                self.assertTrue(bool(action.help), f"{name} arg {action.dest!r} missing help")
        self.assertNotIn("older", sub_action.choices["reconcile"].format_help().lower())
        self.assertNotIn("E:/AI/readouts", sub_action.choices["readouts"].format_help())


class StageDPolishTests(CliBase):
    def test_help_uses_commands_heading_and_metavar_without_choice_dump(self):
        top_help = cli.build_parser().format_help()
        self.assertIn("COMMAND ...", top_help)
        self.assertIn("commands:", top_help)
        self.assertIn("command groups:", top_help)
        self.assertNotIn("positional arguments:", top_help)
        self.assertNotIn("{build,", top_help)

    def test_catalog_lanes_and_list_format_fits_align_columns_and_truncate_cleanly(self):
        long_name = "ambient-healthcare-agent-with-nemotron-voice-agent"
        long_desc = (
            "Build conversational healthcare agent pipelines with streaming speech, "
            "retrieval, multi-turn joins, evaluation."
        )
        write(self.root, "catalogs/demo/catalog.json", json.dumps({
            "upstream": "https://github.com/x/y",
            "ref": "abc123",
            "synced_at": "2026-01-02",
            "license": "MIT",
            "lanes": [
                {"title": "GPU Development", "description": "", "count": 1},
                {"title": "Simulation and Modeling", "description": "", "count": 4},
            ],
            "items": [
                {"name": "tilegym-cutile-python", "family": "tilegym", "lanes": ["GPU Development"],
                 "description": "Write cuTile kernels", "license": "", "path": "p", "url": "u", "bytes": 0},
                {"name": long_name, "family": "ambient", "lanes": ["Simulation and Modeling"],
                 "description": long_desc, "license": "", "path": "p2", "url": "u2", "bytes": 14089},
                {"name": "sim-adjacent", "family": "tilegym", "lanes": ["Simulation and Modeling"],
                 "description": "Sim adjacent item", "license": "", "path": "p3", "url": "u3", "bytes": 512},
                {"name": "sim-general", "family": "nemo-rl", "lanes": ["Simulation and Modeling"],
                 "description": "Sim general item", "license": "", "path": "p4", "url": "u4", "bytes": 256},
                {"name": "sim-unreviewed", "family": "other", "lanes": ["Simulation and Modeling"],
                 "description": "Sim unreviewed item", "license": "", "path": "p5", "url": "u5", "bytes": 128},
            ],
        }))
        write(self.root, "catalogs/demo/review.json", json.dumps({
            "families": {"tilegym": {"fit": "adjacent", "note": "kernel kit"}},
            "items": {
                long_name: {"fit": "direct", "note": ""},
                "sim-general": {"fit": "general", "note": ""},
            },
        }))

        code, lanes_out, err = self.run_cli("catalog", "lanes", "demo")
        self.assertEqual(code, 0, err)
        self.assertNotIn("{", lanes_out)
        self.assertNotIn("'", lanes_out)
        lane_lines = lanes_out.splitlines()
        sim_line = next(ln for ln in lane_lines if "Simulation and Modeling" in ln)
        gpu_line = next(ln for ln in lane_lines if "GPU Development" in ln)
        self.assertIn("direct 1, adjacent 1, general 1, unreviewed 1", sim_line)
        self.assertEqual(gpu_line.index("adjacent "), sim_line.index("direct "))

        code, lanes_json, err = self.run_cli("catalog", "lanes", "demo", "--json")
        self.assertEqual(code, 0, err)
        self.assertIn("Simulation and Modeling", lanes_json)

        code, list_out, err = self.run_cli("catalog", "list", "demo")
        self.assertEqual(code, 0, err)
        self.assertIn("5 items", list_out)
        item_lines = [ln for ln in list_out.splitlines() if ln and not ln.endswith(" items")]
        long_line = next(ln for ln in item_lines if long_name in ln)
        short_line = next(ln for ln in item_lines if "sim-general" in ln)
        self.assertEqual(long_line.index(" direct "), short_line.index(" general "))
        self.assertIn("joins…", long_line)
        self.assertNotIn(", …", long_line)
        desc_tail = long_line.split("direct", 1)[1].strip()
        self.assertLessEqual(len(desc_tail), 110)

        # `show <catalog>:<item>` preserves bytes=0, formats bytes with commas, and aligns colons.
        code, show_zero, err = self.run_cli("show", "demo:tilegym-cutile-python")
        self.assertEqual(code, 0, err)
        self.assertIn("bytes: 0", show_zero)
        code, show_big, err = self.run_cli("show", f"demo:{long_name}")
        self.assertEqual(code, 0, err)
        self.assertIn("bytes: 14,089", show_big)
        colon_cols = {ln.index(":") for ln in show_big.splitlines() if ":" in ln}
        self.assertEqual(len(colon_cols), 1)

    def test_list_and_questions_align_long_ids_and_show_omits_empty_tags(self):
        long_entry_id = "2026-01-15-" + ("long-slug-" * 6)
        write(self.root, f"entries/2026/{long_entry_id}.md",
              "---\n"
              f"id: {long_entry_id}\n"
              "title: Long ID entry\n"
              "date: 2026-01-15\n"
              "kind: finding\n"
              "relevance: act\n"
              "fields: [gpu-computing]\n"
              "tags: []\n"
              "---\n\n## Summary\n\nBody.\n")
        long_q_id = "2026-01-16-" + ("question-" * 6) + "end"
        write(self.root, "questions/q-short.md",
              "---\nid: q-short\ntitle: Short Q?\ndate: 2026-01-15\nstatus: open\nfields: [gpu-computing]\ntags: []\n---\n\nQ\n")
        write(self.root, f"questions/{long_q_id}.md",
              f"---\nid: {long_q_id}\ntitle: Long Q?\ndate: 2026-01-16\nstatus: open\nfields: [gpu-computing]\ntags: [cuda]\n---\n\nQ\n")

        code, out, err = self.run_cli("list")
        self.assertEqual(code, 0, err)
        e_long = next(ln for ln in out.splitlines() if long_entry_id in ln)
        e_short = next(ln for ln in out.splitlines() if "2026-01-02-sample" in ln)
        self.assertEqual(e_long.index("[finding/"), e_short.index("[finding/"))

        code, out, err = self.run_cli("questions")
        self.assertEqual(code, 0, err)
        q_long = next(ln for ln in out.splitlines() if long_q_id in ln)
        q_short = next(ln for ln in out.splitlines() if "q-short" in ln)
        self.assertEqual(q_long.index("[open]"), q_short.index("[open]"))

        # Empty tags omit the `tags:` label instead of printing trailing whitespace; non-empty tags keep it.
        for target in (long_entry_id, "q-short"):
            code, show_out, err = self.run_cli("show", target)
            self.assertEqual(code, 0, err)
            field_line = next(ln for ln in show_out.splitlines() if ln.startswith("fields:"))
            self.assertNotIn("tags:", field_line)
            self.assertEqual(field_line, field_line.rstrip())
        code, show_q_tagged, err = self.run_cli("show", long_q_id)
        self.assertEqual(code, 0, err)
        self.assertIn("fields: gpu-computing   tags: cuda", show_q_tagged)

    def test_stats_wraps_long_breakdowns_and_search_readouts_abmine_polish(self):
        # 1. `stats` wraps long `by_field:` lines at item boundaries without mid-token splits.
        fields = [f"research-field-{i:02d}" for i in range(18)]
        write(self.root, "entries/2026/2026-01-20-many-fields.md",
              "---\nid: 2026-01-20-many-fields\ntitle: Many fields\ndate: 2026-01-20\n"
              f"kind: finding\nrelevance: reference\nfields: [{', '.join(fields)}]\n---\n\n## Summary\n\nx\n")
        code, stats_out, err = self.run_cli("stats")
        self.assertEqual(code, 0, err)
        by_field_lines = []
        capture = False
        for ln in stats_out.splitlines():
            if ln.startswith("by_field:"):
                capture = True
                by_field_lines.append(ln)
            elif capture and ln.startswith("  "):
                by_field_lines.append(ln)
            elif capture:
                break
        self.assertGreater(len(by_field_lines), 1)
        for ln in by_field_lines:
            self.assertLessEqual(len(ln), 80)
            self.assertFalse(ln.endswith("-"))

        # 2. `search` flagged claims truncate at word boundary with `…` only when >90 chars.
        long_claim = ("Superlongword prefix " + "measured token latency across batch sizes and warm caches " * 2).strip()
        write(self.root, "entries/2026/2026-01-21-sup.md",
              "---\nid: 2026-01-21-sup\ntitle: Superseded claim entry\ndate: 2026-01-21\n"
              "kind: finding\nrelevance: watch\nfields: [gpu-computing]\n---\n\n## Summary\n\nSearchable xylophone.\n\n"
              f"## Claims\n\n- [superseded] [c-sup9090] {long_claim}\n")
        code, search_out, err = self.run_cli("search", "xylophone")
        self.assertEqual(code, 0, err)
        flag_line = next(ln for ln in search_out.splitlines() if "! [superseded] c-sup9090:" in ln)
        self.assertIn("…", flag_line)
        preview = flag_line.split("c-sup9090: ", 1)[1].split(" — replaced by", 1)[0]
        self.assertLessEqual(len(preview), 90)
        self.assertFalse(preview.endswith("c…"))  # did not slice mid-word

        # 3. `readouts` truncates long `what` descriptions with `…` only when >80 chars.
        ro = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ro, True)
        make_readouts(ro)
        long_what = "Comprehensive empirical benchmark collection covering latency, throughput, and memory behavior."
        (ro / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "vocology-knowledge", "noun": "findings", "entries": 1, "what": long_what,
             "db": "vocology-knowledge/findings.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")
        code, ro_out, err = self.run_cli("readouts", "--root", str(ro))
        self.assertEqual(code, 0, err)
        ro_line = next(ln for ln in ro_out.splitlines() if "vocology-knowledge" in ln)
        self.assertIn("…", ro_line)
        self.assertNotIn("behav…", ro_line)

        # 4. `abmine` hint uses a platform-neutral relative path (no E:/...).
        rec_p = write(self.root, "ab.jsonl", json.dumps({
            "kind": "result", "arm": "a", "prompt": 0, "tokens": ["x"], "top": [[["x", -0.1]]],
        }) + "\n")
        code, _, ab_err = self.run_cli("abmine", "analyze", str(rec_p), "--log", "missing_eq")
        self.assertEqual(code, 2)
        self.assertIn("ABMINE_LOG", ab_err)
        self.assertIn("runs/sandbox-11500.log", ab_err)
        self.assertNotIn("E:/", ab_err)


class ReleaseUnitTests(unittest.TestCase):
    def test_git_errors_are_structured(self):
        with mock.patch.object(release.subprocess, "run", side_effect=OSError("no git")):
            with self.assertRaises(release.ReleaseError) as ctx:
                release._git(".", "status")
        self.assertEqual(ctx.exception.code, "GIT_FAILED")
        with mock.patch.object(
            release.subprocess, "run", side_effect=subprocess.TimeoutExpired(["git", "status"], 60)
        ):
            with self.assertRaises(release.ReleaseError) as ctx:
                release._git(".", "status")
        self.assertEqual(ctx.exception.code, "GIT_FAILED")
        self.assertIn("timed out", str(ctx.exception))
        with mock.patch.object(release.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
            with self.assertRaises(release.ReleaseError):
                release._git(".", "status")
            self.assertIsNone(release.last_tag("."))

    def test_section_without_changes_and_with_removals(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        self.assertIn("version bump only", release.changelog_section(root, "1.0.0.0.1", [], today="2026-01-01"))
        section = release.changelog_section(root, "1.0.0.0.2", [("D", "entries/2026/gone.md")], today="2026-01-01")
        self.assertIn("- Removed `gone`", section)
        write(root, "entries/bad.md", "---\nno close\n")
        self.assertEqual(release._title(root, "entries/bad.md"), "")


class CheckAndQueryFilterTests(CliBase):
    def test_check_json_and_errors_only(self):
        # Clean library -> ok: True, zero errors & warnings, silent stderr on --json
        code, out, err = self.run_cli("check", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(err, "")
        payload = json.loads(out)
        self.assertEqual(payload["ok"], True)
        self.assertEqual(payload["entries"], 4)
        self.assertEqual(payload["datapacks"], 0)
        self.assertEqual(payload["errors"], 0)
        self.assertEqual(payload["warnings"], 0)
        self.assertEqual(payload["problems"], [])

        # Warnings only -> ok: True, --errors-only suppresses warnings in problems and stderr while keeping counts
        (self.root / "catalogs/demo/catalog.json").unlink()
        code, out, err = self.run_cli("check", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        warn_payload = json.loads(out)
        self.assertTrue(warn_payload["ok"])
        self.assertEqual(warn_payload["errors"], 0)
        self.assertEqual(warn_payload["warnings"], 1)
        self.assertEqual(len(warn_payload["problems"]), 1)
        self.assertEqual(warn_payload["problems"][0]["level"], "warning")

        code, out, err = self.run_cli("check", "--json", "--errors-only")
        self.assertEqual(code, 0)
        self.assertEqual(err, "")
        eo_warn = json.loads(out)
        self.assertTrue(eo_warn["ok"])
        self.assertEqual(eo_warn["errors"], 0)
        self.assertEqual(eo_warn["warnings"], 1)
        self.assertEqual(eo_warn["problems"], [])

        # Both errors and warnings -> exit 1, --errors-only drops warnings but preserves counts
        write(self.root, "entries/2026/broken.md", "---\ntitle: missing date\n---\n\n## Sources\n\n- [rig] bench\n")
        code, out, err = self.run_cli("check", "--json")
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        mixed = json.loads(out)
        self.assertFalse(mixed["ok"])
        self.assertGreaterEqual(mixed["errors"], 1)
        self.assertEqual(mixed["warnings"], 1)
        levels = {p["level"] for p in mixed["problems"]}
        self.assertEqual(levels, {"error", "warning"})

        code, out, err = self.run_cli("check", "--json", "--errors-only")
        self.assertEqual(code, 1)
        self.assertEqual(err, "")
        mixed_eo = json.loads(out)
        self.assertFalse(mixed_eo["ok"])
        self.assertEqual(mixed_eo["errors"], mixed["errors"])
        self.assertEqual(mixed_eo["warnings"], 1)
        self.assertTrue(all(p["level"] == "error" for p in mixed_eo["problems"]))
        self.assertEqual(len(mixed_eo["problems"]), mixed["errors"])

        # Text mode with --errors-only suppresses warnings on stderr while keeping summary counts
        code, out, err = self.run_cli("check", "--errors-only")
        self.assertEqual(code, 1)
        self.assertIn("error:", err)
        self.assertNotIn("warning:", err)
        self.assertIn("1 warnings", out)

    def test_check_require_private_and_corrupt_private_manifest(self):
        missing = self.root / "missing-private"
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(missing)}):
            # Default public CI behavior: absent private manifest still exits 0
            code, out, err = self.run_cli("check", "--json")
            self.assertEqual(code, 0, err)
            self.assertTrue(json.loads(out)["ok"])

            # --require-private fails closed when manifest.json is absent
            code, out, err = self.run_cli("check", "--require-private", "--json")
            self.assertEqual(code, 1)
            payload = json.loads(out)
            self.assertFalse(payload["ok"])
            self.assertGreaterEqual(payload["errors"], 1)
            self.assertTrue(any(p["level"] == "error" and "missing" in p["message"] for p in payload["problems"]))

        # Corrupt private manifest exits 1 even without --require-private
        companion = self.root / "rnd-data-private"
        write(companion, "manifest.json", "{not-valid-json")
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}):
            code, out, err = self.run_cli("check")
            self.assertEqual(code, 1)
            self.assertIn("unreadable", err)

            # Valid private manifest passes both default and --require-private
            write(companion, "manifest.json", json.dumps({"files": []}))
            code, out, err = self.run_cli("check", "--require-private")
            self.assertEqual(code, 0, err)

    def test_list_questions_and_claims_filters_and_validation(self):
        # Seed additional entries across dates, fields, and kinds
        write(
            self.root,
            "entries/2026/2026-01-10-mid.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-10-mid")
            .replace("date: 2026-01-02", "date: 2026-01-10")
            .replace("fields: [gpu-computing, systems-performance]", "fields: [audio]")
            .replace("- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                     "- [verified] [c-mid00001] Audio throughput scales linearly. (via: bench, 2026-01-10)")
            .replace("- [unverified] It helps decode more than diffusion.",
                     "- [unverified] [c-mid00002] Streaming buffer needs 4ms."),
        )
        write(
            self.root,
            "entries/2026/2026-01-20-late.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-20-late")
            .replace("date: 2026-01-02", "date: 2026-01-20")
            .replace("fields: [gpu-computing, systems-performance]", "fields: [audio]")
            .replace("- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                     "- [verified] [c-late0001] Updated streaming claim. (via: bench, 2026-01-20) (supersedes: c-mid00001)")
            .replace("- [unverified] It helps decode more than diffusion.\n", ""),
        )
        self.assertEqual(self.run_cli("reconcile", "2026-01-20-late")[0], 0)

        # list --since / --until / --limit
        code, out, err = self.run_cli("list", "--since", "2026-01-03", "--until", "2026-01-15", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["2026-01-10-mid"])

        code, out, err = self.run_cli("list", "--since", "2026-01-02", "--until", "2026-01-15", "--json")
        self.assertEqual(code, 0, err)
        ids_to_15 = {r["id"] for r in json.loads(out)}
        self.assertIn("2026-01-10-mid", ids_to_15)
        self.assertIn("2026-01-03-other", ids_to_15)
        self.assertNotIn("2026-01-20-late", ids_to_15)

        code, out, err = self.run_cli("list", "--limit", "2", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 2)

        # Seed 4 questions where newest two lack tag 'cuda' and older two have tag 'cuda'
        for qid, qdate, tags in (
            ("q-new-other", "2026-01-25", ["kv-cache"]),
            ("q-mid-other", "2026-01-20", ["audio"]),
            ("q-old-cuda-1", "2026-01-15", ["cuda", "latency"]),
            ("q-old-cuda-2", "2026-01-05", ["cuda"]),
        ):
            self.assertEqual(
                self.run_cli(
                    "new-question", f"Question {qid}?", "--id", qid, "--date", qdate,
                    "--field", "gpu-computing", *(arg for t in tags for arg in ("--tag", t)),
                )[0],
                0,
            )

        # --tag filters before --limit (so newest 2 non-matching questions do not starve limit=2)
        code, out, err = self.run_cli("questions", "--tag", "cuda", "--limit", "2", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["q-old-cuda-1", "q-old-cuda-2"])

        code, out, err = self.run_cli("questions", "--since", "2026-01-15", "--until", "2026-01-22", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["q-mid-other", "q-old-cuda-1"])

        # claims --entry, --field, --since, --until, --limit, and --unlinked (including unreconciled target)
        code, out, err = self.run_cli("claims", "--entry", "2026-01-10-mid", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["c-mid00001", "c-mid00002"])

        code, out, err = self.run_cli("claims", "--field", "audio", "--since", "2026-01-10", "--until", "2026-01-20", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["c-late0001", "c-mid00001", "c-mid00002"])

        # After reconcile: c-late0001 and c-mid00001 are linked, so ONLY c-mid00002 is unlinked in audio!
        code, out, err = self.run_cli("claims", "--field", "audio", "--unlinked", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["c-mid00002"])

        code, out, err = self.run_cli("claims", "--unlinked", "--limit", "2", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 2)

        # Validation errors: BAD_DATE and BAD_LIMIT across list, questions, claims
        for cmd in ("list", "questions", "claims"):
            for bad_args in (
                ("--since", "bad-date"),
                ("--since", ""),
                ("--until", "2026-02-30"),
                ("--since", "2026-02-10", "--until", "2026-02-01"),
            ):
                code, _, err = self.run_cli(cmd, *bad_args)
                self.assertEqual(code, 2, (cmd, bad_args))
                self.assertIn("BAD_DATE", err, (cmd, bad_args))
                self.assertIn("hint:", err, (cmd, bad_args))
            for bad_lim in ("0", "-3"):
                code, _, err = self.run_cli(cmd, "--limit", bad_lim)
                self.assertEqual(code, 2, (cmd, bad_lim))
                self.assertIn("BAD_LIMIT", err, (cmd, bad_lim))
                self.assertIn("hint:", err, (cmd, bad_lim))

    def test_wave2_cli_regressions(self):
        # F-107fe0fd: catalog lanes and list --lane escape SQL LIKE wildcards (%, _, \).
        write(self.root, "catalogs/demo/catalog.json", json.dumps({
            "upstream": "https://github.com/x/y",
            "ref": "abc123",
            "synced_at": "2026-01-02",
            "license": "MIT",
            "lanes": [
                {"title": "100% GPU_Ops", "description": "", "count": 1},
                {"title": "1000 GPUXOps", "description": "", "count": 1},
            ],
            "items": [
                {"name": "item-pct", "family": "tilegym", "lanes": ["100% GPU_Ops"],
                 "description": "Pct lane item", "license": "", "path": "p1", "url": "u1"},
                {"name": "item-other", "family": "nemo-rl", "lanes": ["1000 GPUXOps"],
                 "description": "Other lane item", "license": "", "path": "p2", "url": "u2"},
            ],
        }))
        write(self.root, "catalogs/demo/review.json", json.dumps({
            "families": {"tilegym": {"fit": "adjacent", "note": "k"}},
            "items": {"item-other": {"fit": "general", "note": "g"}},
        }))
        code, out, err = self.run_cli("catalog", "list", "demo", "--lane", "%", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), [])
        code, out, err = self.run_cli("catalog", "list", "demo", "--lane", "100% GPU_Ops", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["name"] for r in json.loads(out)], ["item-pct"])
        code, out, err = self.run_cli("catalog", "lanes", "demo", "--json")
        self.assertEqual(code, 0, err)
        lanes_by_title = {r["title"]: r["fits"] for r in json.loads(out)}
        self.assertEqual(lanes_by_title["100% GPU_Ops"], {"adjacent": 1})
        self.assertEqual(lanes_by_title["1000 GPUXOps"], {"general": 1})

        # F-27cf4f4f: cmd_sql preserves duplicate column names in text (--header/plain) and --json.
        code, out, err = self.run_cli(
            "sql",
            "SELECT 'a' AS id, 'b' AS id, 'c' AS id_2",
            "--header",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(out.splitlines(), ["id | id | id_2", "a | b | c"])
        code, out, err = self.run_cli(
            "sql",
            "SELECT 'a' AS id, 'b' AS id, 'c' AS id_2",
            "--json",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), [{"id": "a", "id_3": "b", "id_2": "c"}])
        code, out, err = self.run_cli("sql", "SELECT 'x' AS id, 'y' AS id", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), [{"id": "x", "id_2": "y"}])

        # F-2e3e277c: cmd_datapack rejects traversal and absolute target names before reading JSON.
        outside_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, outside_dir, True)
        (outside_dir / "spec.json").write_text('{"title": "leaked"}', encoding="utf-8")
        (outside_dir / "datapack.json").write_text('{"name": "leaked", "files": []}', encoding="utf-8")
        for bad_target in ("../outside", "..", str(outside_dir), "a/b"):
            code, _, err = self.run_cli("datapack", "build", bad_target, "--source", "entries")
            self.assertEqual(code, 2, (bad_target, err))
            self.assertIn("BAD_NAME", err)
            code, _, err = self.run_cli("datapack", "verify", bad_target, "--copy", str(outside_dir))
            self.assertEqual(code, 2, (bad_target, err))
            self.assertIn("BAD_NAME", err)

        # F-d0227167: rnd new round-trips titles with trailing and doubled backslashes.
        for idx, title in enumerate((
            "Path: ends with \\",
            "Win: C:\\\\dir\\\\file",
            "Mix: 'single' and \"double\" \\",
        )):
            eid = f"2026-02-06-bs-{idx}"
            code, out, err = self.run_cli("new", title, "--date", "2026-02-06", "--id", eid, "--field", "gpu-computing")
            self.assertEqual(code, 0, (title, err))
            meta, _ = frontmatter.read((self.root / out.strip()).read_text(encoding="utf-8"))
            self.assertEqual(meta["title"], title)

        # F-d87630a2: zero-hit search in read-only env (OSError on miss log) still prints 'no matches' and exits 0.
        self.assertEqual(self.run_cli("build")[0], 0)
        with mock.patch("builtins.open", side_effect=PermissionError(13, "read-only")):
            code, out, err = self.run_cli("search", "nonexistenttermxyz")
        self.assertEqual(code, 0, err)
        self.assertIn("no matches", out)
        self.assertNotIn("INTERNAL", err)

    def test_wave7_search_raw_db_errors_and_lookup_hints(self):
        self.assertEqual(self.run_cli("build")[0], 0)

        # F-59281a15: FTS5 `no such column` under --raw is QUERY_INVALID (exit 2), not INDEX_INVALID.
        for bad_raw in ("cuda-graphs", "foo:bar"):
            code, _, err = self.run_cli("search", "--raw", bad_raw)
            self.assertEqual(code, 2, (bad_raw, err))
            self.assertIn("QUERY_INVALID", err, (bad_raw, err))
            self.assertNotIn("INDEX_INVALID", err, (bad_raw, err))
            self.assertIn("quote", err.lower())
            self.assertIn("--raw", err)

        for corrupt_msg in ("no such table: entries_fts", "no such module: fts5"):
            with mock.patch("mcptoolshop_rnd.store.search", side_effect=sqlite3.OperationalError(corrupt_msg)):
                code, _, err = self.run_cli("search", "--raw", "cuda")
            self.assertEqual(code, 1, (corrupt_msg, err))
            self.assertIn("INDEX_INVALID", err)

        # F-c92222e8: lock/busy, mid-query corruption, and I/O errors give actionable hints (never INTERNAL).
        with mock.patch("mcptoolshop_rnd.store.connect", side_effect=sqlite3.OperationalError("database is locked")):
            code, _, err = self.run_cli("list")
        self.assertEqual(code, 3)
        self.assertIn("DB_LOCKED", err)
        self.assertIn("--db", err)
        self.assertNotIn("INTERNAL", err)

        class FailingCon:
            def __init__(self, exc):
                self._exc = exc
                self.closed = False

            def execute(self, *args, **kwargs):
                raise self._exc

            def close(self):
                self.closed = True

        for exc, expected_code, expected_tag, hint_needle in (
            (sqlite3.OperationalError("database is busy"), 3, "DB_LOCKED", "--db"),
            (sqlite3.DatabaseError("database disk image is malformed"), 1, "INDEX_INVALID", "rnd build"),
            (sqlite3.OperationalError("disk I/O error"), 2, "DB_ERROR", "rnd build"),
        ):
            fake = FailingCon(exc)
            with mock.patch("mcptoolshop_rnd.store.connect", return_value=(fake, [])):
                code, _, err = self.run_cli("list")
            self.assertTrue(fake.closed)
            self.assertEqual(code, expected_code, (exc, err))
            self.assertIn(expected_tag, err)
            self.assertIn(hint_needle, err)
            self.assertNotIn("INTERNAL", err)

        # Lock error inside search and sql escalates cleanly to DB_LOCKED (not QUERY_INVALID / SQL_ERROR).
        for cmd in (("search", "--raw", "cuda"), ("sql", "SELECT 1")):
            fake = FailingCon(sqlite3.OperationalError("database is locked"))
            with mock.patch("mcptoolshop_rnd.store.connect", return_value=(fake, [])):
                code, _, err = self.run_cli(*cmd)
            self.assertTrue(fake.closed)
            self.assertEqual(code, 3, (cmd, err))
            self.assertIn("DB_LOCKED", err)

        # F-f72352b6: cmd_show suggests catalog items and fuzzy close matches; cmd_ledger suggests new-experiment when empty.
        code, _, err = self.run_cli("show", "demo:tilegym-cutile-pythn")
        self.assertEqual(code, 2)
        self.assertIn("no catalogue item", err)
        self.assertIn("did you mean: demo:tilegym-cutile-python", err)

        code, _, err = self.run_cli("show", "demo:cutile")
        self.assertEqual(code, 2)
        self.assertIn("no catalogue item", err)
        self.assertIn("did you mean: demo:tilegym-cutile-python", err)

        code, _, err = self.run_cli("show", "demo:zzzzzz")
        self.assertEqual(code, 2)
        self.assertIn("no catalogue item", err)
        self.assertIn("rnd catalog list demo", err)

        code, _, err = self.run_cli("show", "2026-01-02-samplx")
        self.assertEqual(code, 2)
        self.assertIn("did you mean: 2026-01-02-sample", err)

        code, _, err = self.run_cli("show", "tilegym")
        self.assertEqual(code, 2)
        self.assertIn("did you mean: demo:tilegym-cutile-python", err)

        code, _, err = self.run_cli("ledger", "missing-exp")
        self.assertEqual(code, 2)
        self.assertIn("NO_EXPERIMENT", err)
        self.assertIn("rnd new-experiment", err)
        self.assertNotIn("SELECT name FROM experiments", err)

    def test_wave10_search_raw_exact_and_claims_assign_list_flags(self):
        # F-31037ac7: reject --raw and --exact together with USAGE error (exit 2) and document in --help.
        code, _, err = self.run_cli("search", "--raw", "--exact", "cuda")
        self.assertEqual(code, 2, err)
        self.assertIn("USAGE", err)
        self.assertIn("--exact and --raw cannot be used together", err)
        self.assertIn("drop --raw", err)
        self.assertIn("drop --exact", err)
        _, help_out, _ = self.run_cli("search", "--help")
        self.assertIn("incompatible with --raw", " ".join(help_out.split()))

        # F-8b8f1a61: reject list-only filter flags on `rnd claims assign` without modifying the entry.
        entry_path = self.root / "entries/2026/2026-01-02-sample.md"
        before = entry_path.read_text(encoding="utf-8")
        for flag_args, flag_name in (
            (("--state", "unverified"), "--state"),
            (("--field", "gpu-computing"), "--field"),
            (("--unlinked",), "--unlinked"),
            (("--since", "2026-01-01"), "--since"),
            (("--until", "2026-12-31"), "--until"),
            (("--limit", "0"), "--limit"),
        ):
            code, _, err = self.run_cli("claims", "assign", "2026-01-02-sample", *flag_args)
            self.assertEqual(code, 2, (flag_args, err))
            self.assertIn("USAGE", err)
            self.assertIn(flag_name, err)
            self.assertIn("rnd claims list", err)
            self.assertIn("all unassigned claims", err)
            self.assertEqual(entry_path.read_text(encoding="utf-8"), before)

        code, _, err = self.run_cli("claims", "assign", "--state", "unverified", "--unlinked")
        self.assertEqual(code, 2, err)
        self.assertIn("USAGE", err)
        self.assertIn("--state, --unlinked", err)
        self.assertIn("only apply to `rnd claims list`", err)

    def test_wave13_list_questions_and_claims_column_alignment(self):
        # F-ebe423ff: IDs longer than 72 chars stay aligned and untruncated in `list` and `questions`.
        over72_entry_id = "2026-12-18-wave21-motif-scale-lock-pat024-hold-restraint-and-mix-forensics-ext"
        self.assertGreater(len(over72_entry_id), 72)
        write(self.root, f"entries/2026/{over72_entry_id}.md",
              "---\n"
              f"id: {over72_entry_id}\n"
              "title: Over 72 entry\n"
              "date: 2026-12-18\n"
              "kind: finding\n"
              "relevance: act\n"
              "fields: [gpu-computing]\n"
              "---\n\n## Summary\n\nBody.\n\n"
              "## Claims\n\n"
              "- [wrong] [c-wrg00001] Short state claim. (via: bench, 2026-12-18)\n"
              "- [verified] [c-ver00001] Mid state claim. (via: bench, 2026-12-18)\n"
              "- [unverified] [c-unv00001] Long state claim.\n")
        over72_q_id = "2026-12-18-" + ("question-slug-" * 5) + "tail"
        self.assertGreater(len(over72_q_id), 72)
        write(self.root, "questions/q-short.md",
              "---\nid: q-short\ntitle: Short Q?\ndate: 2026-12-17\nstatus: open\nfields: [gpu-computing]\n---\n\nQ\n")
        write(self.root, f"questions/{over72_q_id}.md",
              f"---\nid: {over72_q_id}\ntitle: Over 72 Q?\ndate: 2026-12-18\nstatus: open\nfields: [gpu-computing]\n---\n\nQ\n")

        code, list_out, err = self.run_cli("list")
        self.assertEqual(code, 0, err)
        e_long = next(ln for ln in list_out.splitlines() if over72_entry_id in ln)
        e_short = next(ln for ln in list_out.splitlines() if "2026-01-02-sample" in ln)
        self.assertEqual(e_long.index("[finding/"), e_short.index("[finding/"))

        code, q_out, err = self.run_cli("questions")
        self.assertEqual(code, 0, err)
        q_long = next(ln for ln in q_out.splitlines() if over72_q_id in ln)
        q_short = next(ln for ln in q_out.splitlines() if "q-short" in ln)
        self.assertEqual(q_long.index("[open]"), q_short.index("[open]"))

        # F-c02e47df: `claims` pads `[state]` so `entry_id` aligns vertically across mixed states; `--json` unchanged.
        code, claims_out, err = self.run_cli("claims", "--entry", over72_entry_id)
        self.assertEqual(code, 0, err)
        row_lines = [ln for ln in claims_out.splitlines() if over72_entry_id in ln]
        self.assertEqual(len(row_lines), 3)
        entry_cols = {ln.index(over72_entry_id) for ln in row_lines}
        self.assertEqual(len(entry_cols), 1, row_lines)
        self.assertIn("[wrong]      " + over72_entry_id, row_lines[0])
        self.assertIn("[verified]   " + over72_entry_id, row_lines[1])
        self.assertIn("[unverified] " + over72_entry_id, row_lines[2])

        code, claims_json, err = self.run_cli("claims", "--entry", over72_entry_id, "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["state"] for r in json.loads(claims_json)], ["wrong", "verified", "unverified"])


class Wave16SelfCheckSearchAndHooksTests(CliBase):
    def test_self_check_text_json_states_and_zero_write(self):
        from mcptoolshop_rnd import store

        db_file = self.root / "rnd.db"
        self.assertFalse(db_file.exists())

        # 1. Missing DB: ok=True, exit 0, zero writes.
        code, out, err = self.run_cli("--self-check")
        self.assertEqual(code, 0, err)
        self.assertIn("self-check: OK", out)
        self.assertIn("missing (not built yet)", out)
        self.assertFalse(db_file.exists(), "--self-check must never create rnd.db")

        code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out_j)
        for key in ("tool", "version", "python_version", "sqlite_version", "fts5_available",
                    "git_available", "git_version", "library", "index", "siblings", "env", "ok"):
            self.assertIn(key, rep)
        self.assertEqual(rep["tool"], "rnd")
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["fts5_available"])
        self.assertTrue(rep["library"]["valid"])
        self.assertFalse(rep["index"]["exists"])
        self.assertFalse(rep["index"]["valid"])
        self.assertFalse(rep["index"]["locked"])
        self.assertFalse(db_file.exists())

        # 2. Fresh DB: valid=True, fresh=True, ok=True, exit 0, bytes untouched.
        self.assertEqual(self.run_cli("build")[0], 0)
        db_bytes = db_file.read_bytes()
        code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out_j)
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["index"]["exists"])
        self.assertTrue(rep["index"]["valid"])
        self.assertTrue(rep["index"]["fresh"])
        self.assertFalse(rep["index"]["locked"])
        self.assertEqual(db_file.read_bytes(), db_bytes)

        # 3. Stale DB: valid=True, fresh=False, ok=True, exit 0, no auto-rebuild.
        sample_p = self.root / "entries/2026/2026-01-02-sample.md"
        sample_p.write_text(sample_p.read_text(encoding="utf-8") + "\nExtra note.\n", encoding="utf-8")
        code, out, err = self.run_cli("--self-check")
        self.assertEqual(code, 0, err)
        self.assertIn("valid, stale", out)
        code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out_j)
        self.assertTrue(rep["ok"])
        self.assertTrue(rep["index"]["valid"])
        self.assertFalse(rep["index"]["fresh"])
        self.assertEqual(db_file.read_bytes(), db_bytes)

        # 4. Corrupt DB: exists=True, valid=False, ok=False, exit 1, bytes untouched.
        db_file.write_bytes(b"corrupt-bytes")
        corrupt_bytes = db_file.read_bytes()
        code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 1, err)
        rep = json.loads(out_j)
        self.assertFalse(rep["ok"])
        self.assertTrue(rep["index"]["exists"])
        self.assertFalse(rep["index"]["valid"])
        self.assertFalse(rep["index"]["locked"])
        self.assertEqual(db_file.read_bytes(), corrupt_bytes)

        # 5. Locked DB: locked=True, ok=False, exit 1.
        with mock.patch.object(store, "_probe_db", side_effect=sqlite3.OperationalError("database is locked")):
            code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 1, err)
        rep = json.loads(out_j)
        self.assertFalse(rep["ok"])
        self.assertTrue(rep["index"]["locked"])

        # 6. Missing FTS5: ok=False, exit 1.
        db_file.unlink()
        with mock.patch.object(store, "probe_fts5", return_value=False):
            code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 1, err)
        rep = json.loads(out_j)
        self.assertFalse(rep["ok"])
        self.assertFalse(rep["fts5_available"])

        # 7. Outside library (no --library, no RND_ROOT, ROOT=None): ok=True, exit 0.
        with mock.patch.object(cli, "ROOT", None), mock.patch.dict("os.environ", {}, clear=False):
            os.environ.pop("RND_ROOT", None)
            os.environ.pop("RND_DB", None)
            code, out_j, err = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out_j)
        self.assertTrue(rep["ok"])
        self.assertIsNone(rep["library"]["path"])
        self.assertFalse(rep["library"]["valid"])

        # 8. Invalid explicit --library or $RND_ROOT: ok=False, exit 1.
        empty = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty, True)
        code, out_j, _ = self.run_cli("--library", str(empty), "--self-check", "--json")
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out_j)["ok"])
        with mock.patch.dict("os.environ", {"RND_ROOT": str(empty)}, clear=False):
            code, out_j, _ = self.run_cli("--self-check", "--json")
        self.assertEqual(code, 1)
        self.assertFalse(json.loads(out_j)["ok"])

        # 9. --self-check combined with a subcommand fails with USAGE exit 2.
        code, _, err = self.run_cli("--self-check", "list")
        self.assertEqual(code, 2)
        self.assertIn("USAGE", err)

    def test_search_filter_parity_and_questions_tag_sql(self):
        write(
            self.root,
            "questions/2026-01-02-q-early.md",
            "---\nid: 2026-01-02-q-early\ntitle: Early CUDA graphs question?\ndate: 2026-01-02\n"
            "status: open\nfields: [gpu-computing]\ntags: [cuda, early-tag]\n---\n\n"
            "Does CUDA graphs cut launch overhead early?\n",
        )
        write(
            self.root,
            "questions/2026-01-05-q-late.md",
            "---\nid: 2026-01-05-q-late\ntitle: Late CUDA graphs question?\ndate: 2026-01-05\n"
            "status: open\nfields: [gpu-computing]\ntags: [cuda, late-tag]\n---\n\n"
            "Does CUDA graphs cut launch overhead late?\n",
        )
        write(
            self.root,
            "entries/2026/2026-01-04-extra.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-04-extra")
            .replace("date: 2026-01-02", "date: 2026-01-04")
            .replace("relevance: watch", "relevance: reference")
            .replace("  - graphs", "  - special-tag"),
        )

        # --since / --until filter entries and questions, and skip catalogues.
        code, out, err = self.run_cli("search", "cuda", "--since", "2026-01-03", "--until", "2026-01-04", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual([r["id"] for r in data["entries"]], ["2026-01-04-extra"])
        self.assertEqual(data["questions"], [])
        self.assertEqual(data["catalog_items"], [])

        code, out, err = self.run_cli("search", "cuda", "--since", "2026-01-04", "--until", "2026-01-05", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual([r["id"] for r in data["entries"]], ["2026-01-04-extra"])
        self.assertEqual([q["id"] for q in data["questions"]], ["2026-01-05-q-late"])
        self.assertEqual(data["catalog_items"], [])

        # --tag filters entries and questions via entry_tags / question_tags.
        code, out, err = self.run_cli("search", "cuda", "--tag", "early-tag", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["entries"], [])
        self.assertEqual([q["id"] for q in data["questions"]], ["2026-01-02-q-early"])
        self.assertEqual(data["catalog_items"], [])

        code, out, err = self.run_cli("search", "cuda", "--tag", "special-tag", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual([r["id"] for r in data["entries"]], ["2026-01-04-extra"])
        self.assertEqual(data["questions"], [])

        # --relevance filters entries and skips questions and catalogues.
        code, out, err = self.run_cli("search", "cuda", "--relevance", "act", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual([r["id"] for r in data["entries"]], ["2026-01-03-other"])
        self.assertEqual(data["questions"], [])
        self.assertEqual(data["catalog_items"], [])

        # Incompatible --catalog-only combinations return USAGE exit 2 without logging a miss.
        miss_file = self.root / "rnd.misses.jsonl"
        for flag_args in (
            ("--since", "2026-01-01"),
            ("--until", "2026-01-10"),
            ("--tag", "cuda"),
            ("--relevance", "act"),
        ):
            code, _, err = self.run_cli("search", "cuda", "--catalog-only", *flag_args)
            self.assertEqual(code, 2, (flag_args, err))
            self.assertIn("USAGE", err)
        self.assertFalse(miss_file.exists())

        # Invalid dates rejected with BAD_DATE exit 2.
        for bad_args in (
            ("--since", "2026-02-30"),
            ("--until", "not-a-date"),
            ("--since", "2026-01-10", "--until", "2026-01-01"),
        ):
            code, _, err = self.run_cli("search", "cuda", *bad_args)
            self.assertEqual(code, 2, (bad_args, err))
            self.assertIn("BAD_DATE", err)

        # `rnd questions --tag` queries question_tags and respects --limit.
        code, out, err = self.run_cli("questions", "--tag", "late-tag", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([q["id"] for q in json.loads(out)], ["2026-01-05-q-late"])
        code, out, err = self.run_cli("questions", "--tag", "cuda", "--limit", "1", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([q["id"] for q in json.loads(out)], ["2026-01-05-q-late"])

    def test_sibling_cli_hooks_watch_readouts_and_catalog(self):
        from mcptoolshop_rnd import readouts, watch

        # 1. `watch --since` forwards `since=` when watch.check accepts it, and handles WatchError cleanly.
        wl = write(self.root, "docs/watchlist.json", json.dumps({
            "sources": [{"id": "s1", "kind": "page", "url": "https://example.com", "pattern": "v([0-9]+)"}],
        }))
        seen_kwargs = {}

        def fake_check_with_since(sources, state, only=(), since=None):
            seen_kwargs["since"] = since
            return {"sources": [], "new_total": 0, "unknown": []}, state

        with mock.patch.object(watch, "check", side_effect=fake_check_with_since):
            # Preserve signature on mock so inspect.signature sees `since`.
            watch.check.__signature__ = __import__("inspect").signature(fake_check_with_since)
            code, out, err = self.run_cli("watch", "--list", str(wl), "--no-save", "--since", "2026-01-01", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(seen_kwargs.get("since"), "2026-01-01")

        # 2. `readouts --show KB:SLUG` validates format and delegates to readouts.show when present.
        ro = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ro, True)
        make_readouts(ro)

        for bad_show in ("noslash", ":slug", "kb:"):
            code, _, err = self.run_cli("readouts", "--root", str(ro), "--show", bad_show)
            self.assertEqual(code, 2, (bad_show, err))
            self.assertIn("USAGE", err)
        code, _, err = self.run_cli("readouts", "--root", str(ro), "--show", "vocology-knowledge:mushra", "--list")
        self.assertEqual(code, 2)
        self.assertIn("USAGE", err)

        fake_item = {
            "kb": "vocology-knowledge",
            "noun": "findings",
            "db": "vocology-knowledge/findings.db",
            "slug": "mushra",
            "name": "MUSHRA",
            "fields": {"slug": "mushra", "name": "MUSHRA", "claim": "Post-screen listeners."},
        }
        with mock.patch.object(readouts, "show", return_value=fake_item, create=True) as mock_show:
            code, out, err = self.run_cli("readouts", "--root", str(ro), "--show", "vocology-knowledge:mushra")
            self.assertEqual(code, 0, err)
            self.assertIn("MUSHRA", out)
            self.assertIn("vocology-knowledge:mushra (findings)", out)
            self.assertIn("Post-screen listeners.", out)
            mock_show.assert_called_once_with(ro, "vocology-knowledge", "mushra")

            code_j, out_j, err_j = self.run_cli(
                "readouts", "--root", str(ro), "--show", "vocology-knowledge:mushra", "--json"
            )
            self.assertEqual(code_j, 0, err_j)
            self.assertEqual(json.loads(out_j)["slug"], "mushra")

        # 3. `catalog sync --force` forwards `force=True` when supported and surfaces diff summary.
        sync_seen = {}

        def fake_sync_with_force(root, name, log=print, *, force=False):
            sync_seen["force"] = force
            return {
                "ref": "1234567890abcdef",
                "items": [],
                "unparsed": [],
                "diff": {
                    "old_ref": "abc123",
                    "new_ref": "1234567890abcdef",
                    "unchanged": False,
                    "added": ["new-item"],
                    "removed": [],
                    "changed": ["tilegym-cutile-python"],
                    "stale_reviews": ["old-reviewed"],
                },
            }

        with mock.patch.object(catalog, "sync", side_effect=fake_sync_with_force):
            catalog.sync.__signature__ = __import__("inspect").signature(fake_sync_with_force)
            code, out, err = self.run_cli("catalog", "sync", "demo", "--force")
            self.assertEqual(code, 0, err)
            self.assertTrue(sync_seen.get("force"))
            self.assertIn("+1 / -0 / ~1", out)
            self.assertIn("stale reviews: old-reviewed", out)

            code_j, out_j, err_j = self.run_cli("catalog", "sync", "demo", "--force", "--json")
            self.assertEqual(code_j, 0, err_j)
            payload = json.loads(out_j)
            self.assertEqual(payload["diff"]["added"], ["new-item"])

    def test_wave18_top_level_json_and_outdated_schema_self_check(self):
        from mcptoolshop_rnd import store

        # F-43ad4834: top-level `rnd --json catalog sync` routes logs to stderr and emits pure JSON.
        write(self.root, "catalogs/demo/source.json", json.dumps({
            "repo": "x/y", "families": ["nemo-rl"], "groupings_file": "lanes.json", "prefer_prefix": "skills/"}))

        def fake_sync_logs(root, name, log=print):
            log(f"wrote catalogs/{name}/catalog.json (up to date)")
            return {"ref": "abcdef123456", "items": [{"name": "a"}], "unparsed": []}

        with mock.patch.object(catalog, "sync", side_effect=fake_sync_logs):
            code, out, err = self.run_cli("--json", "catalog", "sync", "demo")
        self.assertEqual(code, 0, err)
        sync_payload = json.loads(out)
        self.assertEqual(sync_payload["catalog"], "demo")
        self.assertEqual(sync_payload["items"], 1)
        self.assertIn("wrote catalogs/demo/catalog.json", err)

        # F-43ad4834: top-level `rnd --json raw verify` emits JSON instead of plain text.
        pub = self.root / "rnd-data-pub"
        write(pub, "store.json", json.dumps({"schema": "rnd-data-store/v1"}))
        code, out, err = self.run_cli("--json", "raw", "verify", "--public", str(pub), "--public-only")
        self.assertEqual(code, 0, err)
        raw_payload = json.loads(out)
        self.assertIn("problems", raw_payload)
        self.assertEqual(raw_payload["problems"], [])

        # F-a4701b19: healthy pre-upgrade DB (missing `question_tags`) is stale/outdated, NOT corrupt
        # across both legacy v1.4 3-segment (<schema>:<count>:<mtime_ns>) and v1.5 2-segment fingerprints.
        db_file = self.root / "rnd.db"
        self.assertEqual(self.run_cli("build")[0], 0)
        for old_fp in ("ad69365c4e21:13494:1798081539406677900", "000000000000:" + ("a" * 24)):
            self.assertNotEqual(old_fp.partition(":")[0], store.SCHEMA_ID)
            con = sqlite3.connect(db_file)
            con.execute("DROP TABLE IF EXISTS question_tags")
            con.execute("UPDATE meta SET value=? WHERE key='fingerprint'", (old_fp,))
            con.commit()
            con.close()
            old_bytes = db_file.read_bytes()

            code, out, err = self.run_cli("--self-check")
            self.assertEqual(code, 0, (old_fp, err))
            self.assertIn("self-check: OK", out)
            self.assertIn("stale (schema outdated; run `rnd build`)", out)
            self.assertNotIn("CORRUPT", out)
            self.assertEqual(db_file.read_bytes(), old_bytes)

            code, out_j, err = self.run_cli("--self-check", "--json")
            self.assertEqual(code, 0, (old_fp, err))
            rep = json.loads(out_j)
            self.assertTrue(rep["ok"])
            self.assertTrue(rep["index"]["valid"])
            self.assertFalse(rep["index"]["fresh"])
            self.assertTrue(rep["index"]["schema_outdated"])
            self.assertEqual(rep["issues"], [])
            self.assertEqual(db_file.read_bytes(), old_bytes)

        # Strictness preserved for connect(): _probe_db rejects outdated schema so connect() auto-rebuilds.
        self.assertEqual(store._probe_db(db_file), (False, None))
        con_rebuilt, _ = store.connect(self.root, db_file)
        self.assertIsNotNone(con_rebuilt)
        con_rebuilt.close()
        self.assertTrue(store.inspect_db(self.root, db_file)["fresh"])
        self.assertFalse(store.inspect_db(self.root, db_file)["schema_outdated"])

        # Genuinely non-rnd SQLite file (even with meta table) and missing-table current-schema DB stay CORRUPT.
        other_db = self.root / "other.db"
        con = sqlite3.connect(other_db)
        con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        con.execute("INSERT INTO meta VALUES ('fingerprint', 'not-a-rnd-fp')")
        con.commit()
        con.close()
        code, out_j, _ = self.run_cli("--db", str(other_db), "--self-check", "--json")
        self.assertEqual(code, 1)
        rep_other = json.loads(out_j)
        self.assertFalse(rep_other["ok"])
        self.assertFalse(rep_other["index"]["valid"])
        self.assertFalse(rep_other["index"]["schema_outdated"])

        cur_missing = self.root / "cur_missing.db"
        self.assertEqual(self.run_cli("--db", str(cur_missing), "build")[0], 0)
        con = sqlite3.connect(cur_missing)
        con.execute("DROP TABLE question_tags")
        con.commit()
        con.close()
        code, out_j, _ = self.run_cli("--db", str(cur_missing), "--self-check", "--json")
        self.assertEqual(code, 1)
        rep_cur = json.loads(out_j)
        self.assertFalse(rep_cur["ok"])
        self.assertFalse(rep_cur["index"]["valid"])


if __name__ == "__main__":
    unittest.main()
