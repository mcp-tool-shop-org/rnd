"""Tests for mcptoolshop_rnd.bench (`rnd bench export` and `rnd serve`)."""

import contextlib
import json
import threading
import urllib.error
import urllib.request
from unittest import mock

from mcptoolshop_rnd import bench

from .test_cli import CliBase
from .test_rnd import write


def _http_get(url: str) -> tuple[int, str, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.headers.get("Content-Type", ""), resp.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        exc.close()
        return exc.code, exc.headers.get("Content-Type", ""), body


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
