"""rnd probe and rnd search --exact.

The probe's parsers run on responses recorded from the live APIs on 2026-10-13 (tests/fixtures/probe/, trimmed to
the fields read), so the tests see the platform's real shapes, not shapes the code assumes.
"""

import base64
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import catalog, probe, readouts, store

FIX = Path(__file__).resolve().parent / "fixtures" / "probe"


def fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class ParserTests(unittest.TestCase):
    def test_github_repo_release_and_telemetry_from_recorded_responses(self):
        out = probe.from_github(fixture("github-repo.json"), fixture("github-release.json"), fixture("github-code.json"))
        self.assertEqual(out["licence"], "Apache-2.0")
        self.assertEqual(out["latest"], "0.10.0")
        self.assertFalse(out["archived"])
        self.assertGreater(out["telemetry_hits"], 0)
        self.assertIn("crates/adaptive/src/acg/telemetry.rs", out["telemetry_paths"])

    def test_huggingface_other_licence_reads_the_card_name(self):
        out = probe.from_huggingface(fixture("hf-model.json"))
        self.assertEqual(out["licence"], "openmdw-1.1")
        self.assertEqual(out["licence_link"], "https://openmdw.ai/license/1-1/")
        self.assertFalse(out["gated"])

    def test_pypi_and_npm_from_recorded_responses(self):
        pypi = probe.from_pypi(fixture("pypi.json"))
        npm = probe.from_npm(fixture("npm.json"))
        self.assertEqual((pypi["licence"], pypi["latest"]), ("Apache-2.0", "0.10.0"))
        self.assertEqual((npm["licence"], npm["latest"]), ("Apache-2.0", "0.10.0"))
        self.assertTrue(pypi["released"].startswith("2026-10-08"))

    def test_noassertion_falls_back_to_the_licence_name_and_gated_strings_count(self):
        repo = {"license": {"spdx_id": "NOASSERTION", "name": "Other"}, "archived": True}
        self.assertEqual(probe.from_github(repo, None, None)["licence"], "Other")
        self.assertTrue(probe.from_huggingface({"gated": "manual", "tags": ["license:mit"]})["gated"])
        self.assertEqual(probe.from_npm({"license": {"type": "MIT"}})["licence"], "MIT")


class UrlTests(unittest.TestCase):
    def test_supported_urls(self):
        cases = {
            "https://github.com/NVIDIA/NeMo-Relay": ("github", "NVIDIA/NeMo-Relay"),
            "https://github.com/NVIDIA/NeMo-Relay.git": ("github", "NVIDIA/NeMo-Relay"),
            "https://huggingface.co/nvidia/Some-Model": ("huggingface", "nvidia/Some-Model"),
            "https://pypi.org/project/nemo-relay/": ("pypi", "nemo-relay"),
            "https://www.npmjs.com/package/@scope/pkg": ("npm", "@scope/pkg"),
        }
        for url, want in cases.items():
            self.assertEqual(probe.kind_of(url), want, url)

    def test_unsupported_url_is_refused(self):
        for url in (
            "https://example.com/x",
            "https://huggingface.co/datasets/a/b",
            "https://github.com/../users",
            "https://github.com/a/..",
            "https://github.com/a/..git",
            "https://huggingface.co/a/..",
            "https://pypi.org/project/..",
            "https://www.npmjs.com/package/..",
            "https://www.npmjs.com/package/@../pkg",
            "https://www.npmjs.com/package/@scope/..",
        ):
            with self.assertRaises(probe.ProbeError):
                probe.kind_of(url)
        self.assertEqual(probe.kind_of("https://github.com/org/.github"), ("github", "org/.github"))


class ProbeFlowTests(unittest.TestCase):
    def test_github_flow_with_recorded_responses_and_library_hits(self):
        answers = {"repos/NVIDIA/NeMo-Relay": fixture("github-repo.json"),
                   "repos/NVIDIA/NeMo-Relay/releases/latest": fixture("github-release.json"),
                   "search/code": fixture("github-code.json")}
        out = probe.probe("https://github.com/NVIDIA/NeMo-Relay", github=lambda path, *f: answers[path],
                          library=lambda name: ["nemo-relay"])
        self.assertEqual(out["licence"], "Apache-2.0")
        self.assertEqual(out["library_hits"], ["nemo-relay"])
        self.assertEqual(out["unknown"], {})

    def test_an_unreachable_source_is_unknown_never_guessed(self):
        def down(*_):
            raise probe.ProbeError("PROBE_GH_FAILED", "HTTP 404")
        out = probe.probe("https://github.com/x/y", github=down)
        self.assertNotIn("licence", out)
        self.assertIn("repository", out["unknown"])

        def no_release(path, *f):
            if path.endswith("releases/latest"):
                raise probe.ProbeError("PROBE_GH_FAILED", "Not Found")
            return fixture("github-repo.json") if path.startswith("repos/") else fixture("github-code.json")
        out = probe.probe("https://github.com/NVIDIA/NeMo-Relay", github=no_release)
        self.assertEqual(out["licence"], "Apache-2.0")
        self.assertIsNone(out["latest"])
        self.assertIn("release", out["unknown"])

    def test_http_flows(self):
        for url, name in (("https://huggingface.co/nvidia/m", "hf-model.json"), ("https://pypi.org/project/p", "pypi.json"),
                          ("https://www.npmjs.com/package/n", "npm.json")):
            out = probe.probe(url, fetch=lambda _u, n=name: fixture(n))
            self.assertIn("licence", out, url)

    def test_gh_reads_utf8_whatever_the_os_codepage(self):
        # Live 2026-10-13: without encoding="utf-8", Windows decoded gh's output as cp1252 and crashed.
        done = subprocess.CompletedProcess([], 0, stdout='{"name": "café"}', stderr="")
        with mock.patch.object(probe.subprocess, "run", return_value=done) as run:
            self.assertEqual(probe.gh_json("repos/a/b"), {"name": "café"})
        self.assertEqual(run.call_args.kwargs.get("encoding"), "utf-8")
        failed = subprocess.CompletedProcess([], 1, stdout="", stderr="gh: Not Found (HTTP 404)")
        with mock.patch.object(probe.subprocess, "run", return_value=failed):
            with self.assertRaises(probe.ProbeError):
                probe.gh_json("repos/a/b")

    def test_gh_flag_injection_and_http_guards(self):
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.gh_json("--hostname=evil.example")
        self.assertEqual(ctx.exception.code, "PROBE_INVALID_ARG")
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.gh_json("repos/a/b", "--raw-field=x")
        self.assertEqual(ctx.exception.code, "PROBE_INVALID_ARG")

        for bad_url in ("http://pypi.org/pypi/x/json", "file:///etc/passwd", "https://127.0.0.1/api"):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.http_json(bad_url)
            self.assertEqual(ctx.exception.code, "PROBE_UNSUPPORTED_URL")

        class FakeResp(io.BytesIO):
            def geturl(self):
                return "https://pypi.org/pypi/x/json"
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        class FakeOpener:
            def __init__(self, payload):
                self.payload = payload
            def open(self, req, timeout=None):
                return FakeResp(self.payload)

        with mock.patch.object(probe.socket, "getaddrinfo", return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=FakeOpener(b"\xff\xfe")):
                out = probe.probe("https://pypi.org/project/x")
                self.assertIn("UnicodeDecodeError", out["unknown"]["project"])
            with mock.patch.object(probe, "MAX_HTTP_BYTES", 8):
                with mock.patch.object(probe.urllib.request, "build_opener", return_value=FakeOpener(b'{"info": {}}')):
                    with self.assertRaises(probe.ProbeError):
                        probe.http_json("https://pypi.org/pypi/x/json")


class CliTests(unittest.TestCase):
    def test_probe_and_exact_search_from_the_cli(self):
        import contextlib
        import io

        from mcptoolshop_rnd import cli

        answers = {"repos/NVIDIA/NeMo-Relay": fixture("github-repo.json"),
                   "repos/NVIDIA/NeMo-Relay/releases/latest": fixture("github-release.json"),
                   "search/code": fixture("github-code.json")}
        out = io.StringIO()
        with mock.patch.object(probe, "gh_json", lambda path, *f: answers[path]), \
                mock.patch.object(probe, "http_json", lambda url: fixture("pypi.json")), \
                contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["probe", "https://github.com/NVIDIA/NeMo-Relay", "https://pypi.org/project/x"]), 0)
            self.assertEqual(cli.main(["probe", "--json", "https://pypi.org/project/x"]), 0)
            self.assertEqual(cli.main(["search", "--exact", "NeMo", "Relay"]), 0)
        text = out.getvalue()
        self.assertIn("Apache-2.0", text)
        self.assertIn("a lead to read, not proof", text)
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["probe", "https://example.com/nope"]), 2)
        self.assertIn("PROBE_UNSUPPORTED_URL", err.getvalue())


class ExactSearchTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(":memory:")
        self.addCleanup(self.con.close)
        self.con.row_factory = sqlite3.Row
        self.con.executescript(store.SCHEMA)
        rows = [("a", "NVIDIA PAIR routes LAN requests", "router", "PAIR is a router for a LAN."),
                ("b", "Paired triplets", "e4b", "Each pair of devices ran in pairs; the pair was paired.")]
        for id_, title, tags, body in rows:
            self.con.execute("INSERT INTO entries (id, title, kind, relevance, date, path) VALUES (?,?,?,?,?,?)",
                             (id_, title, "finding", "act", "2026-10-13", f"{id_}.md"))
            self.con.execute("INSERT INTO entries_fts (id, title, tags, body) VALUES (?,?,?,?)", (id_, title, tags, body))

    def ids(self, text, exact):
        ents, _ = store.search(self.con, text, exact=exact, catalogs=False)
        return sorted(r["id"] for r in ents)

    def test_stemmed_search_mixes_the_product_and_the_word(self):
        self.assertEqual(self.ids("PAIR", False), ["a", "b"])

    def test_exact_keeps_case_and_whole_words(self):
        self.assertEqual(self.ids("PAIR", True), ["a"])
        self.assertEqual(self.ids("pair", True), ["b"])
        self.assertEqual(self.ids("PAIR router", True), ["a"])
        self.assertEqual(self.ids("pairs", True), ["b"])
        self.assertEqual(self.ids("PAI", True), [])

    def test_exact_keeps_punctuated_terms_whole(self):
        # The watch scout searched "Run:ai" and got every entry holding "Run" and "ai" as separate words.
        self.con.execute("INSERT INTO entries (id, title, kind, relevance, date, path) VALUES (?,?,?,?,?,?)",
                         ("c", "NVIDIA Run:ai is open source", "finding", "act", "2026-10-13", "c.md"))
        self.con.execute("INSERT INTO entries_fts (id, title, tags, body) VALUES (?,?,?,?)",
                         ("c", "NVIDIA Run:ai is open source", "scheduler", "Run:ai schedules GPU work."))
        self.con.execute("INSERT INTO entries (id, title, kind, relevance, date, path) VALUES (?,?,?,?,?,?)",
                         ("d", "Run the ai tests", "finding", "act", "2026-10-13", "d.md"))
        self.con.execute("INSERT INTO entries_fts (id, title, tags, body) VALUES (?,?,?,?)",
                         ("d", "Run the ai tests", "ci", "Run them, then the ai suite."))
        self.assertEqual(self.ids("Run:ai", True), ["c"])
        self.assertEqual(self.ids('"Run:ai",', True), ["c"])
        self.assertEqual(store.exact_words("NeMo-Relay  Qwen-Image"), ["NeMo-Relay", "Qwen-Image"])

    def test_exact_snippet_brackets_the_hit_and_hides_full_text(self):
        ents, _ = store.search(self.con, "PAIR", exact=True, catalogs=False)
        self.assertIn("[PAIR]", ents[0]["snip"])
        self.assertNotIn("fb", ents[0])


class CatalogUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cat_dir = self.tmp / "catalogs" / "demo"
        self.cat_dir.mkdir(parents=True)

    def test_load_reports_corrupt_json_and_non_dict_entries(self):
        (self.cat_dir / "source.json").write_text('{"repo": "x/y"}', encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text("{broken", encoding="utf-8")
        meta, items, problems = catalog.load(self.cat_dir)
        self.assertIsNone(meta)
        self.assertEqual(items, [])
        self.assertTrue(any("catalog.json" in p for p in problems))

        (self.cat_dir / "catalog.json").write_text(json.dumps({"items": ["bad-item", {"name": "a", "family": "f"}]}),
                                                   encoding="utf-8")
        (self.cat_dir / "review.json").write_text("{bad", encoding="utf-8")
        meta, items, problems = catalog.load(self.cat_dir)
        self.assertEqual(len(items), 1)
        self.assertTrue(any("review.json" in p for p in problems))

        (self.cat_dir / "review.json").write_text(json.dumps({"families": {"f": "not-dict"}, "items": []}),
                                                   encoding="utf-8")
        _, _, problems = catalog.load(self.cat_dir)
        self.assertTrue(any("must be an object" in p for p in problems))

    def test_sync_rejects_bad_repo_and_groupings_file(self):
        for bad_source in (
            {"repo": "nope"},
            {"repo": "../evil"},
            {"repo": "x/y?bad=1"},
            {"repo": "x/y", "groupings_file": "../secret.json"},
            {"repo": "x/y", "groupings_file": "lanes.json?x=1"},
        ):
            (self.cat_dir / "source.json").write_text(json.dumps(bad_source), encoding="utf-8")
            with mock.patch.object(catalog, "_gh", return_value=json.dumps({"sha": "a" * 40, "tree": []})):
                with self.assertRaises(catalog.CatalogError):
                    catalog.sync(self.tmp, "demo")

    def test_gh_timeout_errors_replace_and_sync_api_guards(self):
        with mock.patch.object(catalog.subprocess, "run", side_effect=subprocess.TimeoutExpired(["gh"], 60)):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog._gh(["api", "repos/x/y"])
            self.assertEqual(ctx.exception.code, "GH_FAILED")

        done = subprocess.CompletedProcess([], 0, stdout="ok", stderr="")
        with mock.patch.object(catalog.subprocess, "run", return_value=done) as run:
            catalog._gh(["api", "repos/x/y"])
        self.assertEqual(run.call_args.kwargs.get("errors"), "replace")
        self.assertIsNotNone(run.call_args.kwargs.get("timeout"))

        (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y", "groupings_file": "lanes.json"}),
                                                  encoding="utf-8")

        def gh_null_repo(args):
            if args[:2] == ["api", "repos/x/y"]:
                return json.dumps({})
            if args[1].startswith("repos/x/y/git/trees"):
                return json.dumps({"sha": "a" * 40, "tree": [
                    {"path": "skills/dir/SKILL.md", "type": "tree"},
                    {"path": "skills/real/SKILL.md", "type": "blob"},
                ]})
            if args[1] == "graphql":
                return json.dumps({"data": {"repository": None}})
            raise AssertionError(args)

        with mock.patch.object(catalog, "_gh", side_effect=gh_null_repo):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertEqual(ctx.exception.code, "GH_FAILED")

        def gh_missing_content(args):
            if args[:2] == ["api", "repos/x/y"]:
                return json.dumps({"license": {"spdx_id": "MIT"}})
            if args[1].startswith("repos/x/y/git/trees"):
                return json.dumps({"sha": "a" * 40, "tree": [
                    {"path": "skills/dir/SKILL.md", "type": "tree"},
                    {"path": "skills/real/SKILL.md", "type": "blob"},
                ]})
            if args[1] == "graphql":
                return json.dumps({"data": {"repository": {"f0": {"text": "---\nname: real\n---\n", "byteSize": 20}}}})
            if "contents/lanes.json" in args[1]:
                return json.dumps({"size": 2_000_000})  # > 1 MB omits 'content'
            raise AssertionError(args)

        with mock.patch.object(catalog, "_gh", side_effect=gh_missing_content):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertEqual(ctx.exception.code, "GH_FAILED")


class ReadoutsUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _make_db(self, path: Path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(path)
        con.execute("CREATE VIRTUAL TABLE findings_fts USING fts5(slug, name, claim)")
        con.executemany("INSERT INTO findings_fts VALUES (?,?,?)", rows)
        con.commit()
        con.close()

    def test_uri_special_chars_and_connection_close_on_error(self):
        root = self.tmp / "ro#1%20dir"
        db_rel = "kb#a/find%20.db"
        self._make_db(root / db_rel, [("s1", "Alpha", "special chars work cleanly")])
        (root / "bad.db").write_text("", encoding="utf-8")
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "ok-kb", "db": db_rel, "fts": "findings_fts"},
            {"name": "broken-kb", "db": "bad.db", "fts": "missing_fts"},
        ]}), encoding="utf-8")
        rows, problems = readouts.search(root, "special")
        self.assertEqual([r["slug"] for r in rows], ["s1"])
        self.assertTrue(any("broken-kb" in p for p in problems))
        # Verify bad.db isn't left locked on Windows after sqlite3.Error
        (root / "bad.db").unlink()

    def test_path_traversal_and_index_validation(self):
        outside = self.tmp / "outside.db"
        self._make_db(outside, [("leak", "Leak", "should never be read")])
        root = self.tmp / "ro"
        root.mkdir()
        for bad_index in (
            [],
            {"knowledge_bases": "nope"},
            {"knowledge_bases": ["not-dict"]},
            {"knowledge_bases": [{"db": "a.db", "fts": "f"}]},
        ):
            (root / "index.json").write_text(json.dumps(bad_index), encoding="utf-8")
            with self.assertRaises(readouts.ReadoutsError) as ctx:
                readouts.knowledge_bases(root)
            self.assertEqual(ctx.exception.code, "READOUTS_INDEX_INVALID")

        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "trav", "db": "../outside.db", "fts": "findings_fts"},
            {"name": "drive", "db": "C:outside.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")
        rows, problems = readouts.search(root, "never")
        self.assertEqual(rows, [])
        self.assertEqual(len(problems), 2)
        self.assertTrue(all("escapes readouts root" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
