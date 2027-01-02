"""Tests for mcptoolshop_rnd.bench (`rnd bench export` and `rnd serve`)."""

import contextlib
import json
import sqlite3
import threading
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import bench, store

from .test_cli import CliBase
from .test_rnd import write


def _http_get(url: str, headers: dict[str, str] | None = None) -> tuple[int, str, bytes]:
    code, resp_headers, body = _http_get_full(url, headers=headers)
    return code, resp_headers.get("Content-Type", ""), body


def _http_get_full(url: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers.items()), resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        resp_headers = dict(exc.headers.items())
        exc.close()
        return exc.code, resp_headers, body


class BenchTests(CliBase):
    def setUp(self):
        super().setUp()
        write(
            self.root,
            "experiments/cuda-probe/README.md",
            "# CUDA Probe Experiment\n\n## Summary\n\nMeasured RTX kernel launch overhead.\n\n"
            "Promoted: readouts-internal gpu-knowledge wave 4, 2026-10-12.\n",
        )
        write(
            self.root,
            "site/public/charts/cuda-probe.svg",
            '<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="400"></svg>\n',
        )
        write(
            self.root,
            "site/public/charts/png-manifest.json",
            json.dumps(
                {
                    "cuda-probe.svg": {
                        "png": "cuda-probe.png",
                        "svg_sha256": "a" * 64,
                        "png_sha256": "b" * 64,
                        "width": 1200,
                        "height": 400,
                    }
                }
            ),
        )
        write(
            self.root,
            "site/src/content/docs/briefs/cuda-probe-brief.md",
            "---\ntitle: CUDA Probe Brief\n---\n\n![chart](/rnd/charts/cuda-probe.svg)\n",
        )

    def test_bench_export_stdout_and_file(self):
        code, out, err = self.run_cli("bench", "export")
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["stats"]["entries_total"], 2)
        self.assertEqual(payload["stats"]["instruments_total"], 2)
        self.assertEqual(payload["stats"]["experiments_total"], 1)
        self.assertEqual(payload["stats"]["charts_total"], 1)
        self.assertEqual(payload["stats"]["catalog_total"], 2)
        self.assertEqual(payload["experiments"][0]["promoted"], "readouts-internal gpu-knowledge wave 4, 2026-10-12.")
        self.assertEqual(payload["charts"][0]["briefs"][0]["slug"], "cuda-probe-brief")

        out_path = self.root / "out" / "bench.json"
        code, out, err = self.run_cli("bench", "export", "--out", str(out_path))
        self.assertEqual(code, 0, err)
        self.assertIn("bench export:", out)
        self.assertTrue(out_path.is_file())
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["stats"]["entries_total"], 2)

        code, out, err = self.run_cli("bench", "export", "--out", str(out_path), "--json")
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        self.assertEqual(summary["stats"]["charts_total"], 1)

    def test_bench_refuses_non_loopback_host(self):
        code, _, err = self.run_cli("serve", "--host", "0.0.0.0", "--no-open")
        self.assertEqual(code, 2)
        self.assertIn("BENCH_HOST_REFUSED", err)

        code, _, err = self.run_cli("serve", "--port", "70000", "--no-open")
        self.assertEqual(code, 2)
        self.assertIn("BENCH_BAD_PORT", err)

        code, _, err = self.run_cli("bench", "export", "--out", str(self.root / "instruments" / "bad.json"))
        self.assertEqual(code, 2)
        self.assertIn("INSTRUMENTS_PROTECTED", err)

    def test_serve_bind_error_and_lifecycle(self):
        # OSError during server bind returns BENCH_BIND with exit code 3.
        with mock.patch.object(bench, "create_bench_server", side_effect=OSError("address already in use")):
            code, _, err = self.run_cli("serve", "--port", "8765", "--no-open")
        self.assertEqual(code, 3)
        self.assertIn("BENCH_BIND", err)
        self.assertIn("try another --port", err)

        class _FakeServer:
            def __init__(self):
                self.server_address = ("127.0.0.1", 8765)
                self.served = 0
                self.closed = 0

            def serve_forever(self):
                self.served += 1
                raise KeyboardInterrupt

            def server_close(self):
                self.closed += 1

        # Default serve prints banner, opens browser, handles KeyboardInterrupt, and closes server.
        fake = _FakeServer()
        with mock.patch.object(bench, "create_bench_server", return_value=fake), \
                mock.patch("webbrowser.open") as mock_open:
            code, out, err = self.run_cli("serve", "--port", "8765")
        self.assertEqual(code, 0, err)
        self.assertIn(f"rnd research bench serving {self.root} at http://127.0.0.1:8765/ (Ctrl+C to stop)", out)
        mock_open.assert_called_once_with("http://127.0.0.1:8765/")
        self.assertEqual((fake.served, fake.closed), (1, 1))

        # --no-open skips webbrowser.open while still serving and closing cleanly.
        fake_no_open = _FakeServer()
        with mock.patch.object(bench, "create_bench_server", return_value=fake_no_open), \
                mock.patch("webbrowser.open") as mock_open:
            code, out, err = self.run_cli("serve", "--port", "8765", "--no-open")
        self.assertEqual(code, 0, err)
        self.assertIn("http://127.0.0.1:8765/", out)
        mock_open.assert_not_called()
        self.assertEqual((fake_no_open.served, fake_no_open.closed), (1, 1))

        # webbrowser.open errors are suppressed without aborting serve.
        fake_err_open = _FakeServer()
        with mock.patch.object(bench, "create_bench_server", return_value=fake_err_open), \
                mock.patch("webbrowser.open", side_effect=RuntimeError("no browser")) as mock_open:
            code, _, err = self.run_cli("serve", "--port", "8765")
        self.assertEqual(code, 0, err)
        mock_open.assert_called_once_with("http://127.0.0.1:8765/")
        self.assertEqual((fake_err_open.served, fake_err_open.closed), (1, 1))

    def test_summary_and_missing_assets_fallbacks(self):
        md = "# Title\n\n```python\nx = 1\n```\n\nFirst **prose** `line` via [Spec](https://example.com) and [[2026-01-02-sample]].\n\n## Details\nLater.\n"
        self.assertEqual(
            bench._extract_summary(md),
            "First prose line via Spec and 2026-01-02-sample.",
        )
        self.assertEqual(bench._collect_charts(self.root / "missing-dir"), [])
        self.assertEqual(bench._scan_brief_chart_links(self.root / "missing-dir"), {})

    def test_sanitize_public_text(self):
        win_sample = "C:" + "\\Users" + "\\alice\\repo"
        nix_sample = "/home" + "/bob/notes"
        self.assertEqual(
            bench.sanitize_public_text(f"{win_sample} and {nix_sample}"),
            "<HOME>\\repo and <HOME>/notes",
        )
        self.assertEqual(bench.sanitize_public_text(""), "")

    def test_live_bench_server_routes_and_security(self):
        server = bench.create_bench_server(self.root, self.root / "rnd.db", host="127.0.0.1", port=0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{port}"
            code, ctype, body = _http_get(f"{base}/")
            self.assertEqual(code, 200)
            self.assertIn("text/html", ctype)
            self.assertIn(b"LOCAL RESEARCH BENCH", body)

            code, _, body = _http_get(f"{base}/health")
            self.assertEqual(code, 200)
            health = json.loads(body)
            self.assertTrue(health["ok"])
            self.assertEqual(health["entries"], 2)

            code, _, body = _http_get(f"{base}/api/bench.json")
            self.assertEqual(code, 200)
            data = json.loads(body)
            self.assertEqual(data["stats"]["charts_total"], 1)

            code, _, body = _http_get(f"{base}/api/search?q=Sample&limit=10")
            self.assertEqual(code, 200)
            res = json.loads(body)
            self.assertGreaterEqual(len(res["entries"]), 1)

            code, _, body = _http_get(f"{base}/api/search?q=&limit=bad")
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(body)["entries"], [])

            code, _, body = _http_get(f"{base}/api/entry/2026-01-02-sample")
            self.assertEqual(code, 200)
            detail = json.loads(body)
            self.assertEqual(detail["id"], "2026-01-02-sample")
            self.assertIn("2026-01-03-other", detail["backlinks"])

            code, _, _ = _http_get(f"{base}/api/entry/does-not-exist")
            self.assertEqual(code, 404)

            code, ctype, body = _http_get(f"{base}/charts/cuda-probe.svg")
            self.assertEqual(code, 200)
            self.assertIn("image/svg+xml", ctype)
            self.assertIn(b"<svg", body)

            # Path traversal and non-chart extensions must be rejected cleanly
            for bad_path in ("/charts/../rnd.db", "/charts/png-manifest.json", "/charts/missing.svg", "/nope"):
                code, _, _ = _http_get(f"{base}{bad_path}")
                self.assertEqual(code, 404, bad_path)
        finally:
            server.shutdown()
            with contextlib.suppress(OSError):
                server.server_close()
            thread.join(timeout=5)

    def test_sanitize_public_text_fast_path_and_paths(self):
        # Fast path: no '/' or '\'
        plain = "Plain benchmark note with 167 entries and 99.5% accuracy."
        self.assertEqual(bench.sanitize_public_text(plain), plain)
        self.assertEqual(bench.sanitize_public_text(None), "")
        # Benign slash without home path
        self.assertEqual(bench.sanitize_public_text("A/B test on RTX 5080"), "A/B test on RTX 5080")
        # macOS, Linux, and Windows home paths
        mac_sample = "/" + "Users" + "/alice/work/rnd"
        nix_sample = "/home" + "/bob/rnd"
        win_sample = "D:" + "\\Users" + "\\carol\\dev"
        self.assertEqual(bench.sanitize_public_text(mac_sample), "<HOME>/work/rnd")
        self.assertEqual(bench.sanitize_public_text(nix_sample), "<HOME>/rnd")
        self.assertEqual(bench.sanitize_public_text(win_sample), r"<HOME>\dev")

    def test_extract_summary_precompiled_patterns(self):
        md = (
            "# Ignored H1\n\n"
            "## Summary\n\n"
            "- First **bold** item with `code` and [Link](https://example.com/a).\n"
            "* Second item referencing [[2026-01-02-sample]]   with\textra   spaces.\n\n"
            "## Method\n\nShould not appear.\n"
        )
        self.assertEqual(
            bench._extract_summary(md),
            "First bold item with code and Link. Second item referencing 2026-01-02-sample with extra spaces.",
        )

    def test_etag_matches_variants(self):
        etag = '"abc123"'
        self.assertFalse(bench._etag_matches(None, etag))
        self.assertFalse(bench._etag_matches("", etag))
        self.assertTrue(bench._etag_matches('"abc123"', etag))
        self.assertTrue(bench._etag_matches('W/"abc123"', etag))
        self.assertTrue(bench._etag_matches('"other", "abc123"', etag))
        self.assertTrue(bench._etag_matches("*", etag))
        self.assertFalse(bench._etag_matches('"different"', etag))

    def test_local_bench_html_debounces_search_input(self):
        html_text = bench._render_local_bench_html("Bench").decode("utf-8")
        self.assertIn("setTimeout(()=>render(),150)", html_text)
        self.assertIn("clearTimeout(searchTimer)", html_text)
        self.assertIn("e.key==='Enter'", html_text)

    def test_bench_cache_reuse_and_etag_304(self):
        with unittest.mock.patch(
            "mcptoolshop_rnd.bench.export_bench_data", wraps=bench.export_bench_data
        ) as spy:
            server = bench.create_bench_server(self.root, self.root / "rnd.db", host="127.0.0.1", port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                # Startup seeded the cache once.
                self.assertEqual(spy.call_count, 1)

                code1, headers1, body1 = _http_get_full(f"{base}/api/bench.json")
                self.assertEqual(code1, 200)
                self.assertEqual(headers1.get("Cache-Control"), "no-cache")
                self.assertEqual(headers1.get("X-Content-Type-Options"), "nosniff")
                etag1 = headers1.get("ETag")
                self.assertTrue(etag1 and etag1.startswith('"') and etag1.endswith('"'))

                code2, headers2, body2 = _http_get_full(f"{base}/api/bench.json")
                self.assertEqual(code2, 200)
                self.assertEqual(headers2.get("ETag"), etag1)
                self.assertEqual(body1, body2)

                # Two consecutive GET /api/bench.json requests on unchanged library invoke export_bench_data only once.
                self.assertEqual(spy.call_count, 1)

                # Matching If-None-Match returns 304 Not Modified with empty body and required headers.
                code3, headers3, body3 = _http_get_full(
                    f"{base}/api/bench.json", headers={"If-None-Match": etag1}
                )
                self.assertEqual(code3, 304)
                self.assertEqual(body3, b"")
                self.assertEqual(headers3.get("ETag"), etag1)
                self.assertEqual(headers3.get("Cache-Control"), "no-cache")
                self.assertEqual(headers3.get("X-Content-Type-Options"), "nosniff")
                self.assertEqual(spy.call_count, 1)

                # Non-matching If-None-Match returns 200 with full body.
                code4, headers4, body4 = _http_get_full(
                    f"{base}/api/bench.json", headers={"If-None-Match": '"stale-etag"'}
                )
                self.assertEqual(code4, 200)
                self.assertEqual(headers4.get("ETag"), etag1)
                self.assertEqual(body4, body1)
                self.assertEqual(spy.call_count, 1)
            finally:
                server.shutdown()
                with contextlib.suppress(OSError):
                    server.server_close()
                thread.join(timeout=5)

    def test_bench_cache_invalidates_on_db_brief_readme_and_manifest_changes(self):
        db_path = self.root / "rnd.db"
        with unittest.mock.patch(
            "mcptoolshop_rnd.bench.export_bench_data", wraps=bench.export_bench_data
        ) as spy:
            server = bench.create_bench_server(self.root, db_path, host="127.0.0.1", port=0)
            port = server.server_address[1]
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{port}"
                code, h0, b0 = _http_get_full(f"{base}/api/bench.json")
                self.assertEqual(code, 200)
                etag0 = h0["ETag"]
                self.assertEqual(spy.call_count, 1)

                # 1. Modify experiment README.md -> cache refreshes once and ETag changes.
                write(
                    self.root,
                    "experiments/cuda-probe/README.md",
                    "# CUDA Probe Experiment v2\n\n## Summary\n\nUpdated RTX kernel launch overhead summary.\n",
                )
                code, h1, b1 = _http_get_full(f"{base}/api/bench.json", headers={"If-None-Match": etag0})
                self.assertEqual(code, 200)
                etag1 = h1["ETag"]
                self.assertNotEqual(etag1, etag0)
                self.assertEqual(json.loads(b1)["experiments"][0]["title"], "CUDA Probe Experiment v2")
                self.assertEqual(spy.call_count, 2)

                # 2. Modify brief markdown -> cache refreshes once and ETag changes.
                write(
                    self.root,
                    "site/src/content/docs/briefs/cuda-probe-brief.md",
                    "---\ntitle: CUDA Probe Brief Revised\n---\n\n![chart](/rnd/charts/cuda-probe.svg)\n",
                )
                code, h2, b2 = _http_get_full(f"{base}/api/bench.json", headers={"If-None-Match": etag1})
                self.assertEqual(code, 200)
                etag2 = h2["ETag"]
                self.assertNotEqual(etag2, etag1)
                self.assertEqual(
                    json.loads(b2)["charts"][0]["briefs"][0]["title"], "CUDA Probe Brief Revised"
                )
                self.assertEqual(spy.call_count, 3)

                # 3. Modify png-manifest.json -> cache refreshes once and ETag changes.
                write(
                    self.root,
                    "site/public/charts/png-manifest.json",
                    json.dumps(
                        {
                            "cuda-probe.svg": {
                                "png": "cuda-probe.png",
                                "svg_sha256": "c" * 64,
                                "png_sha256": "d" * 64,
                                "width": 1400,
                                "height": 500,
                            }
                        }
                    ),
                )
                code, h3, b3 = _http_get_full(f"{base}/api/bench.json", headers={"If-None-Match": etag2})
                self.assertEqual(code, 200)
                etag3 = h3["ETag"]
                self.assertNotEqual(etag3, etag2)
                self.assertEqual(json.loads(b3)["charts"][0]["width"], 1400)
                self.assertEqual(spy.call_count, 4)

                # 4. Rebuild rnd.db after adding a new entry -> cache refreshes once and /health reflects new count.
                write(
                    self.root,
                    "entries/2026-01-04-added.md",
                    "---\n"
                    "id: 2026-01-04-added\n"
                    "title: Added Entry\n"
                    "date: 2026-01-04\n"
                    "kind: finding\n"
                    "relevance: watch\n"
                    "status: active\n"
                    "fields: [systems]\n"
                    "tags: [cache]\n"
                    "---\n\n"
                    "## Summary\n\nAdded after server startup.\n\n"
                    "## Sources\n\n- [Local](https://example.com/added)\n",
                )
                counts, problems = store.build(self.root, db_path)
                self.assertIsNotNone(counts, problems)

                code, h4, b4 = _http_get_full(f"{base}/api/bench.json", headers={"If-None-Match": etag3})
                self.assertEqual(code, 200)
                etag4 = h4["ETag"]
                self.assertNotEqual(etag4, etag3)
                self.assertEqual(json.loads(b4)["stats"]["entries_total"], 3)
                self.assertEqual(spy.call_count, 5)

                hcode, _, hbody = _http_get_full(f"{base}/health")
                self.assertEqual(hcode, 200)
                self.assertEqual(json.loads(hbody)["entries"], 3)

                # Subsequent request with new ETag hits cache with 304 and zero extra exports.
                code5, _, body5 = _http_get_full(f"{base}/api/bench.json", headers={"If-None-Match": etag4})
                self.assertEqual(code5, 304)
                self.assertEqual(body5, b"")
                self.assertEqual(spy.call_count, 5)
            finally:
                server.shutdown()
                with contextlib.suppress(OSError):
                    server.server_close()
                thread.join(timeout=5)

    def test_sanitize_public_url_and_bench_url_sinks(self):
        self.assertEqual(bench.sanitize_public_url(None), "")
        self.assertEqual(bench.sanitize_public_url(""), "")
        self.assertEqual(bench.sanitize_public_url("   "), "")
        self.assertEqual(bench.sanitize_public_url("http://[::1"), "")
        for bad in (
            "javascript:alert(1)",
            "JAVASCRIPT:alert(1)",
            "data:text/html,<script>alert(1)</script>",
            "vbscript:msgbox(1)",
            "file:///etc/passwd",
            "/relative/path",
            "https://",
        ):
            self.assertEqual(bench.sanitize_public_url(bad), "", bad)
        self.assertEqual(bench.sanitize_public_url("http://example.org/spec"), "http://example.org/spec")
        self.assertEqual(
            bench.sanitize_public_url("  https://example.com/a?x=1#y  "),
            "https://example.com/a?x=1#y",
        )

        # Inject a javascript: URL directly into the SQLite index to verify every bench sink strips it.
        db_path = self.root / "rnd.db"
        counts, problems = store.build(self.root, db_path)
        self.assertIsNotNone(counts, problems)
        with contextlib.closing(sqlite3.connect(db_path)) as rw:
            rw.execute(
                "INSERT INTO sources (entry_id, ord, tier, url, label) VALUES (?, ?, ?, ?, ?)",
                ("2026-01-02-sample", 99, "primary", "javascript:alert(1)", "Bad JS Source"),
            )
            rw.execute(
                "UPDATE catalog_items SET url = ? WHERE rowid = (SELECT MIN(rowid) FROM catalog_items)",
                ("javascript:alert(2)",),
            )
            rw.commit()

        con, problems = store.connect(self.root, db_path, rebuild=False)
        self.assertIsNotNone(con, problems)
        with contextlib.closing(con):
            exported = bench.export_bench_data(self.root, con)
            sample_entry = next(e for e in exported["entries"] if e["id"] == "2026-01-02-sample")
            bad_src = next(s for s in sample_entry["sources"] if s["label"] == "Bad JS Source")
            self.assertEqual(bad_src["url"], "")
            self.assertTrue(any(s["url"].startswith("https://") for s in sample_entry["sources"]))
            self.assertTrue(all(not item["url"].lower().startswith("javascript:") for item in exported["catalog"]["items"]))

            detail = bench.get_entry_detail(con, "2026-01-02-sample")
            assert detail is not None
            bad_detail_src = next(s for s in detail["sources"] if s["label"] == "Bad JS Source")
            self.assertEqual(bad_detail_src["url"], "")

            first_cat_name = exported["catalog"]["items"][0]["name"]
            search_res = bench.search_bench(con, first_cat_name)
            self.assertTrue(all(not hit["url"].lower().startswith("javascript:") for hit in search_res["catalog"]))

    def test_site_and_ci_round2_hardening_contracts(self):
        repo_root = Path(__file__).resolve().parents[1]
        rb_text = (repo_root / "site" / "src" / "components" / "ResearchBench.astro").read_text(encoding="utf-8")
        self.assertIn("const safeHref =", rb_text)
        self.assertIn("safeHref(s.url)", rb_text)
        self.assertIn("safeHref(c.url)", rb_text)
        self.assertIn("searchEl?.focus()", rb_text)

        index_text = (repo_root / "site" / "src" / "pages" / "index.astro").read_text(encoding="utf-8")
        self.assertIn("querySelectorAll('.overflow-x-auto, pre')", index_text)
        self.assertIn("setAttribute('tabindex', '0')", index_text)

        css_text = (repo_root / "site" / "src" / "styles" / "global.css").read_text(encoding="utf-8")
        self.assertIn(".grid > .rounded-2xl { min-width: 0; }", css_text)

        ci_text = (repo_root / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
        for expected in (
            '"docs/**"',
            '"datapacks/**"',
            '"questions/**"',
            '"changes/**"',
            '"briefs/**"',
            '"site/src/**"',
            '"README.md"',
            "cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}",
        ):
            self.assertIn(expected, ci_text)
