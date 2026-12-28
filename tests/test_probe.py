"""rnd probe and rnd search --exact.

The probe's parsers run on responses recorded from the live APIs on 2026-10-13 (tests/fixtures/probe/, trimmed to
the fields read), so the tests see the platform's real shapes, not shapes the code assumes.
"""

import base64
import http.client
import io
import json
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
import urllib.parse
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

    def test_pypi_collapses_multiline_and_long_licence_text(self):
        # F-b9093a0d: collapse whitespace in info.license and cap overly long blobs
        out = probe.from_pypi({"info": {"version": "1.0", "license": "BSD\n  3-Clause\tLicense"}})
        self.assertEqual(out["licence"], "BSD 3-Clause License")
        ws_only = probe.from_pypi({"info": {"version": "1.0", "license": " \n\t ", "classifiers": ["License :: MIT"]}})
        self.assertEqual(ws_only["licence"], "MIT")
        long_text = ("Apache License " * 30).strip()
        capped = probe.from_pypi({"info": {"version": "1.0", "license": long_text}})
        self.assertLessEqual(len(capped["licence"]), 200)
        self.assertTrue(capped["licence"].endswith("..."))
        self.assertNotIn("\n", capped["licence"])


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
        self.assertEqual(run.call_args.kwargs.get("stdin"), subprocess.DEVNULL)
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
            def __init__(self, payload: bytes, peer=("93.184.216.34", 443)):
                super().__init__(payload)
                sock = mock.Mock()
                sock.getpeername.return_value = peer
                self._sock = sock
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
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=FakeOpener(b"[]")):
                with self.assertRaises(probe.ProbeError) as ctx:
                    probe.http_json("https://pypi.org/pypi/x/json")
                self.assertEqual(ctx.exception.code, "PROBE_BAD_PAYLOAD")

    def test_ssrf_url_validation_streaming_content_length_peer_ip_and_gh_edges(self):
        # Empty/control/userinfo/no-host/IPv4-mapped IPv6/integer IP/CGNAT SSRF validation
        for bad in (
            "",
            "   ",
            None,
            "https://example.com/\n",
            "https://user:pass@example.com/",
            "https:///path",
            "https://localhost.localdomain/x",
            "https://svc.internal/x",
            "https://[::ffff:127.0.0.1]/x",
            "https://[::ffff:10.0.0.1]/x",
            f"https://{probe.ipaddress.ip_network('100.64.0.0/10')[1]}/x",
            "https://2130706433/x",
        ):
            with self.assertRaises(ValueError, msg=repr(bad)):
                probe.validate_url(bad)

        with mock.patch.object(probe.socket, "getaddrinfo", return_value=[]):
            with self.assertRaises(OSError):
                probe.validate_url("https://empty-dns.example/", resolve_dns=True)

        with mock.patch.object(probe.socket, "getaddrinfo",
                               return_value=[(None, None, None, None, ("::ffff:127.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                probe.validate_url("https://mapped-dns.example/", resolve_dns=True)

        # Valid redirect forwarding
        with mock.patch.object(probe.socket, "getaddrinfo",
                               return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            handler = probe._SafeRedirectHandler(max_redirects=2)
            req = probe.urllib.request.Request("https://example.com/a")
            nxt = handler.redirect_request(req, None, 302, "Found", {}, "/b")
            self.assertEqual(nxt.full_url, "https://example.com/b")

        # Content-Length early rejection before body read, chunked streaming, and peer socket IP check
        class HeaderResp:
            def __init__(self, body: bytes, headers=None, peer=("93.184.216.34", 443)):
                self._buf = io.BytesIO(body)
                self.headers = headers
                self.read_calls = 0
                if peer is not None:
                    sock = mock.Mock()
                    sock.getpeername.return_value = peer
                    raw = mock.Mock()
                    raw._sock = sock
                    fp = mock.Mock()
                    fp.raw = raw
                    self.fp = fp

            def geturl(self):
                return "https://example.com/api"

            def read(self, n=-1):
                self.read_calls += 1
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class OpenerOf:
            def __init__(self, resp):
                self.resp = resp

            def open(self, req, timeout=None):
                return self.resp

        with mock.patch.object(probe.socket, "getaddrinfo",
                               return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            # Oversized Content-Length stops before reading socket (including HTTPMessage.get_all)
            import http.client
            msg = http.client.HTTPMessage()
            msg["Content-Length"] = "999999999"
            big_hdr_resp = HeaderResp(b"{}", headers=msg)
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(big_hdr_resp)):
                with self.assertRaises(ValueError):
                    probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=1024)
            self.assertEqual(big_hdr_resp.read_calls, 0)

            # Invalid Content-Length rejected and negative max_bytes rejected
            with self.assertRaises(ValueError):
                probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=-1)
            for bad_cl in ("abc", "-5"):
                bad_hdr_resp = HeaderResp(b"{}", headers={"Content-Length": bad_cl})
                with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(bad_hdr_resp)):
                    with self.assertRaises(ValueError):
                        probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=1024)

            # Non-global connected peer socket IP rejected (DNS rebinding guard)
            rebound_resp = HeaderResp(b"{}", peer=("::ffff:127.0.0.1", 443))
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(rebound_resp)):
                with self.assertRaises(ValueError):
                    probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=1024)
            self.assertEqual(rebound_resp.read_calls, 0)

            # Chunked multi-read streaming works for payloads spanning multiple 64 KiB chunks
            payload = b"x" * (probe.HTTP_CHUNK_BYTES * 2 + 17)
            chunked_resp = HeaderResp(payload, headers={"Content-Length": str(len(payload))})
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(chunked_resp)):
                got = probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=len(payload))
            self.assertEqual(got, payload)
            self.assertGreaterEqual(chunked_resp.read_calls, 3)

            # F-d08eccf8: _check_peer_ip fails closed when peer socket is absent or getpeername() raises OSError
            no_sock_resp = HeaderResp(b"{}", peer=None)
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(no_sock_resp)):
                with self.assertRaises(ValueError):
                    probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=1024)
            bad_peer_resp = HeaderResp(b"{}")
            bad_peer_resp.fp.raw._sock.getpeername.side_effect = OSError("not connected")
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(bad_peer_resp)):
                with self.assertRaises(ValueError):
                    probe.fetch_safe_bytes("https://example.com/api", headers={}, max_bytes=1024)

        # F-d08eccf8: DNS-pinning resolves once, connects directly to pinned IP, preserves TLS SNI, and blocks rebinding
        dns_calls = []

        def rebinding_dns(host, port, *args, **kwargs):
            dns_calls.append((host, port))
            if len(dns_calls) == 1:
                return [(probe.socket.AF_INET, probe.socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
            # Second resolution would rebind to loopback if TOCTOU existed
            return [(probe.socket.AF_INET, probe.socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

        connected_addrs = []
        sni_hosts = []

        class FakeSocket:
            def __init__(self, af, socktype, proto):
                self.closed = False
                self._peer = None
            def settimeout(self, t):
                pass
            def connect(self, sockaddr):
                connected_addrs.append(sockaddr)
                self._peer = sockaddr
            def getpeername(self):
                return self._peer
            def makefile(self, mode="r", *args, **kwargs):
                buf = io.BytesIO(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
                buf._sock = self
                return buf
            def sendall(self, data):
                pass
            def close(self):
                self.closed = True

        def fake_wrap(self_ctx, raw_sock, server_hostname=None, **kw):
            sni_hosts.append(server_hostname)
            return raw_sock

        with mock.patch.object(probe.socket, "getaddrinfo", side_effect=rebinding_dns), \
                mock.patch.object(probe.socket, "socket", side_effect=FakeSocket), \
                mock.patch("ssl.SSLContext.wrap_socket", autospec=True, side_effect=fake_wrap):
            got = probe.fetch_safe_bytes("https://pinned.example/data", headers={"User-Agent": probe.UA})
        self.assertEqual(got, b"{}")
        self.assertEqual(len(dns_calls), 1, "DNS must be resolved once per hop (no TOCTOU re-resolution)")
        self.assertEqual(connected_addrs, [("93.184.216.34", 443)])
        self.assertEqual(sni_hosts, ["pinned.example"])

        # F-d08eccf8: intermediate 3xx redirect to private IP is blocked before any socket connects to private IP
        hop_connects = []
        hop_dns = []

        def redirect_dns(host, port, *args, **kwargs):
            hop_dns.append(host)
            if host == "start.example":
                return [(probe.socket.AF_INET, probe.socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]
            if host == "rebind-hop.example":
                return [(probe.socket.AF_INET, probe.socket.SOCK_STREAM, 6, "", ("10.0.0.5", port))]
            return [(probe.socket.AF_INET, probe.socket.SOCK_STREAM, 6, "", ("93.184.216.35", port))]

        class RedirectSocket(FakeSocket):
            def connect(self, sockaddr):
                hop_connects.append(sockaddr)
                self._peer = sockaddr
            def makefile(self, mode="r", *args, **kwargs):
                buf = io.BytesIO(
                    b"HTTP/1.1 302 Found\r\nLocation: https://rebind-hop.example/secret\r\nContent-Length: 0\r\nConnection: close\r\n\r\n"
                )
                buf._sock = self
                return buf

        with mock.patch.object(probe.socket, "getaddrinfo", side_effect=redirect_dns), \
                mock.patch.object(probe.socket, "socket", side_effect=RedirectSocket), \
                mock.patch("ssl.SSLContext.wrap_socket", autospec=True, side_effect=fake_wrap):
            with self.assertRaises(ValueError):
                probe.fetch_safe_bytes("https://start.example/go", headers={"User-Agent": probe.UA})
        self.assertEqual(hop_connects, [("93.184.216.34", 443)])
        self.assertEqual(hop_dns, ["start.example", "rebind-hop.example"])

        # gh_json fields, FileNotFoundError, TimeoutExpired, and empty list preservation
        done_list = subprocess.CompletedProcess([], 0, stdout="[]", stderr="")
        with mock.patch.object(probe.subprocess, "run", return_value=done_list) as run:
            self.assertEqual(probe.gh_json("repos/a/b/releases", "per_page=5"), [])
        self.assertEqual(run.call_args.args[0][-2:], ["-f", "per_page=5"])

        with mock.patch.object(probe.subprocess, "run", side_effect=FileNotFoundError("no gh")):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.gh_json("repos/a/b")
            self.assertEqual(ctx.exception.code, "PROBE_GH_FAILED")

        with mock.patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired(["gh"], 20)):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.gh_json("repos/a/b")
            self.assertEqual(ctx.exception.code, "PROBE_GH_FAILED")

    def test_api_schema_drift_and_all_unknown_paths(self):
        # Nested schema drift must degrade to None instead of raising AttributeError/TypeError/KeyError
        gh_out = probe.from_github(
            {"license": "MIT", "archived": 1, "pushed_at": 123},
            {"tag_name": ["v1"], "published_at": 456},
            {"total_count": True, "items": ["bad", {"path": 99}, {"path": "ok.py"}]},
        )
        self.assertIsNone(gh_out["licence"])
        self.assertIsNone(gh_out["updated"])
        self.assertIsNone(gh_out["latest"])
        self.assertIsNone(gh_out["telemetry_hits"])
        self.assertEqual(gh_out["telemetry_paths"], ["ok.py"])

        hf_out = probe.from_huggingface({"cardData": ["bad"], "tags": "license:mit", "gated": None, "lastModified": 99})
        self.assertIsNone(hf_out["licence"])
        self.assertFalse(hf_out["gated"])

        pypi_out = probe.from_pypi({"info": {"version": ["1.0"], "classifiers": "License :: MIT", "license": 7}, "releases": "bad"})
        self.assertEqual(pypi_out, {"licence": None, "latest": None, "released": None})

        npm_out = probe.from_npm({"dist-tags": {"latest": ["1.0"]}, "license": 42, "time": "bad"})
        self.assertEqual(npm_out, {"licence": None, "latest": None, "released": None})

        # Non-dict / error responses in probe() set report["unknown"] cleanly
        def partial_gh(path, *f):
            if path == "repos/a/b":
                return {"license": {"spdx_id": "MIT"}}
            if path == "repos/a/b/releases/latest":
                return []
            raise probe.ProbeError("PROBE_GH_FAILED", "rate limited")

        rep = probe.probe("https://github.com/a/b", github=partial_gh)
        self.assertIn("release", rep["unknown"])
        self.assertIn("telemetry", rep["unknown"])
        self.assertIn("telemetry", probe.probe("https://github.com/a/b", github=lambda p, *_: {} if p != "search/code" else [])["unknown"])
        self.assertIn("repository", probe.probe("https://github.com/a/b", github=lambda *_: [])["unknown"])
        self.assertIn("model", probe.probe("https://huggingface.co/a/b", fetch=lambda *_: [])["unknown"])
        self.assertIn("package", probe.probe("https://www.npmjs.com/package/x", fetch=lambda *_: (_ for _ in ()).throw(TimeoutError("t")))["unknown"])

    def test_http_exception_hints_payload_codes_and_gh_diagnostics(self):
        # F-b871d4f7: http.client.HTTPException (IncompleteRead / BadStatusLine) degrades to unknown
        for exc in (http.client.IncompleteRead(b"part", 10), http.client.BadStatusLine("BAD")):
            out = probe.probe("https://pypi.org/project/x", fetch=lambda _u, e=exc: (_ for _ in ()).throw(e))
            self.assertIn(type(exc).__name__, out["unknown"]["project"])

        # F-89d050f9: ProbeError.hint survives into report["unknown"]
        out_hint = probe.probe(
            "https://github.com/a/b",
            github=lambda *_: (_ for _ in ()).throw(probe.ProbeError("PROBE_GH_FAILED", "no gh", "gh auth login")),
        )
        self.assertIn("gh auth login", out_hint["unknown"]["repository"])

        # F-66c8cd87: payload/redirect/header limits emit PROBE_BAD_PAYLOAD, not PROBE_UNSUPPORTED_URL
        class HeaderResp:
            def __init__(self, body: bytes, headers=None, url="https://pypi.org/pypi/x/json", peer=("93.184.216.34", 443)):
                self._buf = io.BytesIO(body)
                self.headers = headers
                self._url = url
                sock = mock.Mock()
                sock.getpeername.return_value = peer
                raw = mock.Mock()
                raw._sock = sock
                fp = mock.Mock()
                fp.raw = raw
                self.fp = fp

            def geturl(self):
                return self._url

            def read(self, n=-1):
                return self._buf.read(n)

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class OpenerOf:
            def __init__(self, resp):
                self.resp = resp

            def open(self, req, timeout=None):
                return self.resp

        with mock.patch.object(probe.socket, "getaddrinfo", return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            for bad_resp in (
                HeaderResp(b"{}", headers={"Content-Length": "abc"}),
                HeaderResp(b"{}", headers={"Content-Length": str(probe.MAX_JSON_BYTES + 1)}),
                HeaderResp(b"x" * 32),
            ):
                with mock.patch.object(probe, "MAX_JSON_BYTES", 8), \
                        mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(bad_resp)):
                    with self.assertRaises(probe.ProbeError) as ctx:
                        probe.http_json("https://pypi.org/pypi/x/json")
                    self.assertEqual(ctx.exception.code, "PROBE_BAD_PAYLOAD")
                    self.assertTrue(ctx.exception.hint)

            # Redirect limit exceeded emits PROBE_BAD_PAYLOAD
            with mock.patch.object(probe.urllib.request, "build_opener") as bo:
                def raise_redir(req, timeout=None):
                    raise probe.FetchResponseError("too many redirects (limit 5)", "redirect hint")
                bo.return_value.open.side_effect = raise_redir
                with self.assertRaises(probe.ProbeError) as ctx:
                    probe.http_json("https://pypi.org/pypi/x/json")
                self.assertEqual(ctx.exception.code, "PROBE_BAD_PAYLOAD")

            # DNS rebinding peer IP remains PROBE_UNSUPPORTED_URL
            rebound = HeaderResp(b"{}", peer=("127.0.0.1", 443))
            with mock.patch.object(probe.urllib.request, "build_opener", return_value=OpenerOf(rebound)):
                with self.assertRaises(probe.ProbeError) as ctx:
                    probe.http_json("https://pypi.org/pypi/x/json")
                self.assertEqual(ctx.exception.code, "PROBE_UNSUPPORTED_URL")

        # F-c6a8b449: gh_json tailors hints, adds timeout hint, and wraps JSONDecodeError
        for stderr, want_sub in (
            ("gh: Not Found (HTTP 404)", "exists"),
            ("gh: API rate limit exceeded (HTTP 403)", "rate limit"),
            ("gh: To get started with GitHub CLI, please run: gh auth login", "gh auth login"),
            ("error connecting to api.github.com: network timeout", "network"),
        ):
            failed = subprocess.CompletedProcess([], 1, stdout="", stderr=stderr)
            with mock.patch.object(probe.subprocess, "run", return_value=failed):
                with self.assertRaises(probe.ProbeError) as ctx:
                    probe.gh_json("repos/a/b")
                self.assertIn(want_sub, ctx.exception.hint.lower())

        with mock.patch.object(probe.subprocess, "run", side_effect=subprocess.TimeoutExpired(["gh"], 20)):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.gh_json("repos/a/b")
            self.assertTrue(ctx.exception.hint)

        bad_json = subprocess.CompletedProcess([], 0, stdout="{broken", stderr="")
        with mock.patch.object(probe.subprocess, "run", return_value=bad_json):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.gh_json("repos/a/b/releases")
            self.assertEqual(ctx.exception.code, "PROBE_GH_FAILED")
            self.assertIn("repos/a/b/releases", str(ctx.exception))

    def test_network_error_formatting_deadline_and_no_published_releases(self):
        # F-1c36349f: format_network_error classifies HTTP/DNS/timeout errors and closes HTTPError handles
        closed = []

        def make_http_err(code, msg, headers=None):
            fp = io.BytesIO(b"err")
            orig_close = fp.close

            def track_close():
                closed.append(code)
                orig_close()

            fp.close = track_close
            hdrs = http.client.HTTPMessage()
            for k, v in (headers or {}).items():
                hdrs[k] = v
            return probe.urllib.error.HTTPError("https://example.test/x", code, msg, hdrs, fp)

        err_429 = make_http_err(429, "Too Many Requests", {"Retry-After": "120"})
        msg_429 = probe.format_network_error(err_429)
        self.assertTrue(msg_429.startswith("HTTPError:"))
        self.assertIn("retry after 120s", msg_429.lower())
        self.assertIn(429, closed)

        err_503 = make_http_err(503, "Service Unavailable", {"Retry-After": "30"})
        msg_503 = probe.format_network_error(err_503)
        self.assertIn("retry after 30s", msg_503.lower())
        self.assertIn(503, closed)

        err_date = make_http_err(429, "Too Many Requests", {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})
        msg_date = probe.format_network_error(err_date)
        self.assertIn("retry after Wed, 21 Oct 2015 07:28:00 GMT)", msg_date)

        for code, reason, needle in (
            (401, "Unauthorized", "credentials"),
            (403, "Forbidden", "credentials"),
            (404, "Not Found", "not found"),
            (502, "Bad Gateway", "server error"),
        ):
            formatted = probe.format_network_error(make_http_err(code, reason))
            self.assertIn(needle, formatted.lower())
            self.assertIn(code, closed)

        dns_msg = probe.format_network_error(probe.socket.gaierror(11001, "getaddrinfo failed"))
        self.assertTrue(dns_msg.startswith("gaierror:"))
        self.assertIn("dns", dns_msg.lower())

        url_dns_msg = probe.format_network_error(probe.urllib.error.URLError(probe.socket.gaierror(11001, "offline")))
        self.assertTrue(url_dns_msg.startswith("URLError:"))
        self.assertIn("dns", url_dns_msg.lower())

        to_msg = probe.format_network_error(TimeoutError("timed out"))
        self.assertTrue(to_msg.startswith("TimeoutError:"))
        self.assertIn("timed out", to_msg.lower())

        # F-1c36349f: probe.probe() records 'no published releases (HTTP 404)' when repo exists but releases/latest 404s
        def no_rel_gh(path, *f):
            if path == "repos/NVIDIA/NeMo-Relay":
                return fixture("github-repo.json")
            if path == "repos/NVIDIA/NeMo-Relay/releases/latest":
                raise probe.ProbeError("PROBE_GH_FAILED", "gh: Not Found (HTTP 404)",
                                       "check that the repository or endpoint exists and is accessible to your account")
            return fixture("github-code.json")

        rep = probe.probe("https://github.com/NVIDIA/NeMo-Relay", github=no_rel_gh)
        self.assertEqual(rep["unknown"]["release"], "no published releases (HTTP 404)")

        # F-1c36349f: fetch_safe_bytes enforces an overall monotonic wall-clock deadline across slow-drip chunks
        class SlowDripResp:
            def __init__(self):
                sock = mock.Mock()
                sock.getpeername.return_value = ("93.184.216.34", 443)
                self._sock = sock
                self.headers = {}
                self.reads = 0

            def geturl(self):
                return "https://example.com/slow"

            def read(self, n=-1):
                self.reads += 1
                return b"a"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        class SlowOpener:
            def open(self, req, timeout=None):
                return SlowDripResp()

        # Monotonic clock advances 0.0 -> 0.5 -> 1.2 -> 2.5 across loop iterations with timeout=2.0
        clock = iter([0.0, 0.5, 1.2, 2.5, 3.0])
        with mock.patch.object(probe.socket, "getaddrinfo",
                               return_value=[(None, None, None, None, ("93.184.216.34", 443))]), \
                mock.patch.object(probe.urllib.request, "build_opener", return_value=SlowOpener()), \
                mock.patch.object(probe.time, "monotonic", side_effect=lambda: next(clock)):
            with self.assertRaises(TimeoutError):
                probe.fetch_safe_bytes("https://example.com/slow", headers={}, max_bytes=1024, timeout=2.0)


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
        self.assertEqual(run.call_args.kwargs.get("stdin"), subprocess.DEVNULL)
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

    def test_catalog_dirs_load_schema_errors_and_sync_branches(self):
        # Missing catalogs/ dir
        empty_root = self.tmp / "empty"
        empty_root.mkdir()
        self.assertEqual(catalog.catalog_dirs(empty_root), [])

        # Missing catalog.json + non-dict source.json/catalog.json/review.json/lanes/items branches
        (self.cat_dir / "source.json").write_text("[]", encoding="utf-8")
        meta, items, problems = catalog.load(self.cat_dir)
        self.assertIsNone(meta)
        self.assertTrue(any("no catalog.json yet" in p for p in problems))

        (self.cat_dir / "source.json").write_text("{bad", encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text("[]", encoding="utf-8")
        meta, _, problems = catalog.load(self.cat_dir)
        self.assertIsNone(meta)
        self.assertTrue(any("source.json" in p for p in problems))
        self.assertTrue(any("catalog.json: must be a JSON object" in p for p in problems))

        (self.cat_dir / "source.json").write_text('{"repo": "x/y"}', encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text(json.dumps({"items": "not-list"}), encoding="utf-8")
        meta, _, problems = catalog.load(self.cat_dir)
        self.assertIsNone(meta)
        self.assertTrue(any("'items' must be a list" in p for p in problems))

        (self.cat_dir / "catalog.json").write_text(json.dumps({"items": [{"name": "a", "family": "f"}], "lanes": "not-list"}), encoding="utf-8")
        for bad_rev in ("null", "[]", json.dumps({"families": None, "items": None}), json.dumps({"families": [], "items": []})):
            (self.cat_dir / "review.json").write_text(bad_rev, encoding="utf-8")
            meta, _, problems = catalog.load(self.cat_dir)
            self.assertIsNotNone(meta)
            self.assertEqual(meta["lanes"], [])
        (self.cat_dir / "review.json").write_text(json.dumps({
            "families": {"f": {"fit": "bogus"}},
            "items": {"ghost": {"fit": "direct"}},
        }), encoding="utf-8")
        _, _, problems = catalog.load(self.cat_dir)
        self.assertTrue(any("fit must be one of" in p for p in problems))
        self.assertTrue(any("is not in the snapshot" in p for p in problems))

        # _gh FileNotFoundError, nonzero returncode, and invalid JSON in _gh_json
        with mock.patch.object(catalog.subprocess, "run", side_effect=FileNotFoundError("missing")):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog._gh(["api", "repos/x/y"])
            self.assertEqual(ctx.exception.code, "GH_MISSING")
        with mock.patch.object(catalog.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, stdout="", stderr="err")):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog._gh(["api", "repos/x/y"])
            self.assertEqual(ctx.exception.code, "GH_FAILED")
        with mock.patch.object(catalog, "_gh", return_value="{bad-json"):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog._gh_json(["api", "repos/x/y"], "repos/x/y")
            self.assertEqual(ctx.exception.code, "GH_FAILED")

        # sync invalid name, instruments escape, missing/bad source.json, bad match/families/prefer_prefix
        with self.assertRaises(catalog.CatalogError):
            catalog.sync(self.tmp, "../bad")
        missing_root = self.tmp / "no_src"
        (missing_root / "catalogs" / "demo").mkdir(parents=True)
        with self.assertRaises(catalog.CatalogError) as ctx:
            catalog.sync(missing_root, "demo")
        self.assertEqual(ctx.exception.code, "CATALOG_UNKNOWN")

        inst_dir = (self.tmp / "instruments" / "demo")
        inst_dir.mkdir(parents=True)
        with mock.patch.object(Path, "resolve", side_effect=[inst_dir, (self.tmp / "catalogs"), inst_dir.parent]):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertEqual(ctx.exception.code, "CATALOG_UNKNOWN")

        for bad_src in (
            "[]",
            json.dumps({"repo": "x/y", "match": ""}),
            json.dumps({"repo": "x/y", "match": "sub/SKILL.md"}),
            json.dumps({"repo": "x/y", "families": "nope"}),
            json.dumps({"repo": "x/y", "families": [123]}),
            json.dumps({"repo": "x/y", "prefer_prefix": 42}),
        ):
            (self.cat_dir / "source.json").write_text(bad_src, encoding="utf-8")
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertEqual(ctx.exception.code, "CATALOG_INVALID")

        # sync GH API edge errors: non-dict info, bad tree, truncated tree, bad sha, GraphQL errors, bad groupings
        (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y", "groupings_file": "lanes.json"}), encoding="utf-8")
        with mock.patch.object(catalog, "_gh_json", return_value=[]):
            with self.assertRaises(catalog.CatalogError):
                catalog.sync(self.tmp, "demo")
        with mock.patch.object(catalog, "_gh_json", side_effect=[{}, []]):
            with self.assertRaises(catalog.CatalogError):
                catalog.sync(self.tmp, "demo")
        with mock.patch.object(catalog, "_gh_json", side_effect=[{}, {"sha": "a" * 40, "tree": [], "truncated": True}]):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertIn("truncated", str(ctx.exception))
        with mock.patch.object(catalog, "_gh_json", side_effect=[{}, {"sha": "bad/sha", "tree": []}]):
            with self.assertRaises(catalog.CatalogError):
                catalog.sync(self.tmp, "demo")
        with mock.patch.object(catalog, "_gh_json", side_effect=[
            {},
            {"sha": "a" * 40, "tree": [{"path": "skills/s1/SKILL.md", "type": "blob"}]},
            {"errors": [{"message": "boom"}], "data": {"repository": {}}},
        ]):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog.sync(self.tmp, "demo")
            self.assertIn("errors", str(ctx.exception))

        # Bad groupings payloads
        for bad_b64 in (
            base64.b64encode(b"{bad").decode("ascii"),
            base64.b64encode(b"[]").decode("ascii"),
            base64.b64encode(b'{"groupings": "nope"}').decode("ascii"),
        ):
            with mock.patch.object(catalog, "_gh_json", side_effect=[
                {},
                {"sha": "a" * 40, "tree": [{"path": "skills/s1/SKILL.md", "type": "blob"}]},
                {"data": {"repository": {"f0": None}}},
                {"content": bad_b64},
            ]):
                with self.assertRaises(catalog.CatalogError):
                    catalog.sync(self.tmp, "demo")

        # Full sync: prefer_prefix dedup, null GraphQL blob, non-dict grouping ignored, URL percent-encoding, tmp cleanup
        (self.cat_dir / "source.json").write_text(
            json.dumps({"repo": "x/y", "prefer_prefix": "pref/", "groupings_file": "lanes.json", "families": ["my"]}),
            encoding="utf-8",
        )
        good_groupings = base64.b64encode(json.dumps({
            "groupings": ["skip-non-dict", {"title": "Core", "description": "d", "skills": ["dup-skill"]}]
        }).encode("utf-8")).decode("ascii")
        logs = []
        with mock.patch.object(catalog, "_gh_json", side_effect=[
            {"license": {"spdx_id": "MIT"}},
            {"sha": "a" * 40, "tree": [
                {"path": "alt/dup-skill/SKILL.md", "type": "blob"},
                {"path": "pref/dup-skill/SKILL.md", "type": "blob"},
                {"path": "zz/dup-skill/SKILL.md", "type": "blob"},
                {"path": "other/my space#1/SKILL.md", "type": "blob"},
                {"path": "other/my-null/SKILL.md", "type": "blob"},
            ]},
            {"data": {"repository": {
                "f0": {"text": "---\nname: dup-skill\ndescription: first\n---\n", "byteSize": 10},
                "f1": {"text": "---\nname: dup-skill\ndescription: preferred\n---\n", "byteSize": 20},
                "f2": {"text": "---\nname: dup-skill\ndescription: later\n---\n", "byteSize": 30},
                "f3": {"text": "---\nunclosed frontmatter\n", "byteSize": 25},
                "f4": None,
            }}},
            {"content": good_groupings},
        ]):
            snap = catalog.sync(self.tmp, "demo", log=logs.append)
        by_name = {it["name"]: it for it in snap["items"]}
        self.assertEqual(by_name["dup-skill"]["path"], "pref/dup-skill/SKILL.md")
        self.assertEqual(by_name["dup-skill"]["lanes"], ["Core"])
        self.assertIn("my%20space%231/SKILL.md", by_name["my space#1"]["url"])
        self.assertEqual(by_name["my-null"]["family"], "my")
        self.assertEqual(len(snap["unparsed"]), 1)

        with mock.patch.object(catalog, "_gh_json", side_effect=[{}, {"sha": "b" * 40, "tree": []}]), \
                mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
            (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y"}), encoding="utf-8")
            with self.assertRaises(OSError):
                catalog.sync(self.tmp, "demo", log=lambda *_: None)
        self.assertFalse((self.cat_dir / "catalog.json.tmp").exists())

    def test_gh_stdout_fallback_and_no_duplicate_path_in_load_problems(self):
        # F-be2414e2: _gh falls back to stdout when stderr is empty
        with mock.patch.object(catalog.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, stdout="API rate limit", stderr="")):
            with self.assertRaises(catalog.CatalogError) as ctx:
                catalog._gh(["api", "repos/x/y"])
            self.assertIn("API rate limit", str(ctx.exception))

        # F-be2414e2: catalog.load does not duplicate the full filesystem path in problems
        (self.cat_dir / "source.json").write_text("{bad", encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text("{bad", encoding="utf-8")
        _, _, problems = catalog.load(self.cat_dir)
        for p in problems:
            self.assertNotIn(str(self.cat_dir), p)
            self.assertNotIn(self.cat_dir.as_posix(), p)
        (self.cat_dir / "source.json").write_text('{"repo": "x/y"}', encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text(json.dumps({"items": [{"name": "a", "family": "f"}]}), encoding="utf-8")
        (self.cat_dir / "review.json").write_text("{bad", encoding="utf-8")
        _, _, rev_problems = catalog.load(self.cat_dir)
        self.assertEqual(len(rev_problems), 1)
        self.assertNotIn(str(self.cat_dir), rev_problems[0])
        self.assertNotIn(self.cat_dir.as_posix(), rev_problems[0])

    def test_load_rejects_invalid_fit_override_non_string_note_and_null_meta(self):
        # F-37ceedb3: invalid item fit does not override valid family fit; non-string note flagged; null meta normalized
        (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y", "title": None}), encoding="utf-8")
        (self.cat_dir / "catalog.json").write_text(json.dumps({
            "upstream": None,
            "ref": None,
            "synced_at": None,
            "license": None,
            "items": [{"name": "a", "family": "f"}],
        }), encoding="utf-8")
        (self.cat_dir / "review.json").write_text(json.dumps({
            "families": {"f": {"fit": "direct", "note": "family note"}},
            "items": {"a": {"fit": "bogus", "note": 12345}},
        }), encoding="utf-8")
        meta, items, problems = catalog.load(self.cat_dir)
        self.assertEqual(items[0]["fit"], "direct")
        self.assertEqual(items[0]["note"], "")
        self.assertEqual(items[0]["family_note"], "family note")
        self.assertTrue(any("fit must be one of" in p for p in problems))
        self.assertTrue(any("note must be a string" in p for p in problems))
        self.assertEqual(meta["title"], "demo")
        for key in ("upstream", "ref", "synced_at", "license"):
            self.assertEqual(meta[key], "")

    def test_gh_error_classification_and_graphql_batch_error_formatting(self):
        # F-5bfbac82: catalog._gh classifies 429/403 rate limit, 401 auth, 404, and offline/DNS distinctly
        for stderr, want in (
            ("gh: API rate limit exceeded (HTTP 403)", "rate limit"),
            ("gh: HTTP 429 Too Many Requests", "rate limit"),
            ("gh: Bad credentials (HTTP 401)", "gh auth login"),
            ("gh: Not Found (HTTP 404)", "exists"),
            ("dial tcp: lookup api.github.com: no such host", "network"),
        ):
            failed = subprocess.CompletedProcess([], 1, stdout="", stderr=stderr)
            with mock.patch.object(catalog.subprocess, "run", return_value=failed):
                with self.assertRaises(catalog.CatalogError) as ctx:
                    catalog._gh(["api", "repos/x/y"])
                self.assertEqual(ctx.exception.code, "GH_FAILED")
                self.assertIn(want, ctx.exception.hint.lower())

        # F-5bfbac82: GraphQL batch errors format type/message, include batch progress, and keep existing catalog.json intact
        (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y"}), encoding="utf-8")
        existing_snap = json.dumps({"upstream": "https://github.com/x/y", "items": [{"name": "old", "family": "f"}]})
        (self.cat_dir / "catalog.json").write_text(existing_snap, encoding="utf-8")
        tree_entries = [{"path": f"skills/s{i:02d}/SKILL.md", "type": "blob"} for i in range(catalog.BATCH + 1)]
        first_batch_data = {f"f{i}": {"text": f"---\nname: s{i:02d}\n---\n", "byteSize": 10} for i in range(catalog.BATCH)}

        for gql_err, want_hint in (
            ([{"type": "RATE_LIMITED", "message": "API rate limit already exceeded"}], "rate limit"),
            ([{"type": "FORBIDDEN", "message": "Resource not accessible by integration"}], "access denied"),
            ([{"type": "NOT_FOUND", "message": "Could not resolve to a Repository"}], "not found"),
        ):
            with mock.patch.object(catalog, "_gh_json", side_effect=[
                {},
                {"sha": "a" * 40, "tree": tree_entries},
                {"data": {"repository": first_batch_data}},
                {"errors": gql_err, "data": {"repository": {}}},
            ]):
                with self.assertRaises(catalog.CatalogError) as ctx:
                    catalog.sync(self.tmp, "demo", log=lambda *_: None)
                msg = str(ctx.exception)
                self.assertIn("batch 2/2", msg)
                self.assertIn(gql_err[0]["type"], msg)
                self.assertIn(gql_err[0]["message"], msg)
                self.assertNotIn("{'type':", msg)
                self.assertIn(want_hint, ctx.exception.hint.lower())
                self.assertIn("existing catalog.json snapshot was left untouched", ctx.exception.hint)
                self.assertEqual((self.cat_dir / "catalog.json").read_text(encoding="utf-8"), existing_snap)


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

    def test_root_dir_missing_empty_query_invalid_fts_missing_db_and_multi_kb_sorting(self):
        import os

        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(readouts.root_dir(), Path(readouts.DEFAULT_ROOT))
        with mock.patch.dict(os.environ, {"RND_READOUTS": str(self.tmp / "env-ro")}):
            self.assertEqual(readouts.root_dir(), self.tmp / "env-ro")
        self.assertEqual(readouts.root_dir(self.tmp / "explicit"), self.tmp / "explicit")

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.knowledge_bases(self.tmp / "absent")
        self.assertEqual(ctx.exception.code, "READOUTS_MISSING")

        root = self.tmp / "multi"
        self._make_db(root / "kb1.db", [
            ("low", "Low hit", "widget mentioned once"),
        ])
        self._make_db(root / "kb2.db", [
            ("high", "Widget widget widget", "widget widget widget best match"),
            ("mid", "Widget second", "widget"),
        ])
        outside = self.tmp / "outside_escape.db"
        self._make_db(outside, [("x", "X", "widget")])
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "bad-fts", "db": "kb1.db", "fts": "bad-name!"},
            {"name": "no-db", "db": "missing.db", "fts": "findings_fts"},
            {"name": "kb-low", "noun": "notes", "db": "kb1.db", "fts": "findings_fts"},
            {"name": "kb-high", "noun": "notes", "db": "kb2.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")

        self.assertEqual(readouts.search(root, "   "), ([], []))
        rows, problems = readouts.search(root, "widget")
        self.assertTrue(any("no usable fts/db" in p for p in problems))
        self.assertTrue(any("database missing" in p for p in problems))
        self.assertEqual([r["kb"] for r in rows], ["kb-high", "kb-high", "kb-low"])
        self.assertEqual([r["slug"] for r in rows[:2]], ["high", "mid"])

        filtered, _ = readouts.search(root, "widget", kb="kb-low")
        self.assertEqual([r["slug"] for r in filtered], ["low"])
        self.assertEqual(readouts.prefix_query("alpha beta", any_word=True), '"alpha"* OR "beta"*')

        # Symlink escape detected at resolve time
        try:
            import os as _os
            _os.symlink(outside, root / "link.db")
        except OSError:
            return
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "sym", "db": "link.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")
        _, sym_probs = readouts.search(root, "widget")
        self.assertTrue(any("escapes readouts root" in p for p in sym_probs))

    def test_unknown_kb_and_tokenless_queries(self):
        # F-b70fa784: unknown --kb raises ReadoutsError listing available KBs; tokenless non-empty query explains why
        root = self.tmp / "ro_filter"
        self._make_db(root / "kb1.db", [("s1", "Alpha", "alpha beta")])
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "alpha-kb", "db": "kb1.db", "fts": "findings_fts"},
            {"name": "beta-kb", "db": "kb1.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.search(root, "alpha", kb="alpha-kbb")
        self.assertEqual(ctx.exception.code, "READOUTS_UNKNOWN_KB")
        self.assertIn("alpha-kb", ctx.exception.hint)
        self.assertIn("beta-kb", ctx.exception.hint)

        rows, problems = readouts.search(root, "!!! ---")
        self.assertEqual(rows, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("no searchable tokens", problems[0])
        self.assertIn("'_' ", problems[0].replace("'_',", "'_' "))
        self.assertEqual(readouts.prefix_query("_id"), '"_id"*')

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.search(self.tmp / "missing_ro", "!!!")
        self.assertEqual(ctx.exception.code, "READOUTS_MISSING")

        # F-c73032f7: limit validation and strict/quoted fts table identifiers
        for bad_limit in (-1, 0, None, True, False, "5"):
            with self.assertRaises(readouts.ReadoutsError) as ctx:
                readouts.search(root, "alpha", limit=bad_limit)
            self.assertEqual(ctx.exception.code, "READOUTS_BAD_LIMIT")

        kw_root = self.tmp / "ro_kw"
        kw_db = kw_root / "kw.db"
        kw_db.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(kw_db)
        con.execute('CREATE VIRTUAL TABLE "order" USING fts5(slug, name, claim)')
        con.execute('INSERT INTO "order" VALUES (?,?,?)', ("k1", "Order item", "quoted sql keyword table"))
        con.commit()
        con.close()
        (kw_root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "digit-fts", "db": "kw.db", "fts": "123table"},
            {"name": "kw-fts", "db": "kw.db", "fts": "order"},
        ]}), encoding="utf-8")
        kw_rows, kw_probs = readouts.search(kw_root, "keyword")
        self.assertEqual([r["slug"] for r in kw_rows], ["k1"])
        self.assertTrue(any("digit-fts: index entry has no usable fts/db" in p for p in kw_probs))

        # F-c0242fcf: public docstrings and structured error hints across probe, catalog, and readouts
        for obj in (
            probe.ProbeError, probe.fetch_safe_bytes, probe.http_json, probe.from_github,
            probe.from_huggingface, probe.from_pypi, probe.from_npm, probe.probe, probe.probe_many,
            catalog.CatalogError, catalog.catalog_dirs, catalog.family_of, catalog.diff_snapshots, catalog.sync,
            readouts.ReadoutsError, readouts.root_dir, readouts.knowledge_bases, readouts.show,
        ):
            self.assertTrue(bool(obj.__doc__), obj)
        with self.assertRaises(probe.ProbeError) as ctx:
            probe.gh_json("--bad")
        self.assertTrue(ctx.exception.hint)
        with self.assertRaises(catalog.CatalogError) as ctx:
            catalog._validate_groupings_file("../bad.json")
        self.assertTrue(ctx.exception.hint)

    def test_unreadable_index_specific_fts_db_errors_and_sqlite_remediation(self):
        # F-8f69f324: OSError reading index.json raises READOUTS_UNREADABLE with permissions/I/O hint
        root = self.tmp / "ro_err"
        root.mkdir()
        (root / "index.json").write_text('{"knowledge_bases": []}', encoding="utf-8")
        with mock.patch.object(Path, "read_text", side_effect=PermissionError("access denied")):
            with self.assertRaises(readouts.ReadoutsError) as ctx:
                readouts.knowledge_bases(root)
        self.assertEqual(ctx.exception.code, "READOUTS_UNREADABLE")
        self.assertIn("permissions", ctx.exception.hint.lower())
        self.assertNotIn("gen_root_index", ctx.exception.hint)

        # F-8f69f324: search() names missing/invalid fts and db fields distinctly and adds sqlite3 remediation cue
        (root / "empty.db").write_text("", encoding="utf-8")
        (root / "corrupt.db").write_bytes(b"not a sqlite database")
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "no-fts", "db": "empty.db"},
            {"name": "bad-fts", "db": "empty.db", "fts": "bad!name"},
            {"name": "no-db", "fts": "findings_fts", "db": 123},
            {"name": "missing-table", "db": "empty.db", "fts": "findings_fts"},
            {"name": "corrupt-kb", "db": "corrupt.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")
        rows, problems = readouts.search(root, "alpha")
        self.assertEqual(rows, [])
        by_kb = {p.split(":", 1)[0]: p for p in problems}
        self.assertIn("missing or non-string 'fts'", by_kb["no-fts"])
        self.assertIn("invalid 'fts' identifier 'bad!name'", by_kb["bad-fts"])
        self.assertIn("missing or non-string 'db'", by_kb["no-db"])
        self.assertIn("rebuild the KB database", by_kb["missing-table"])
        self.assertIn("verify file permissions or rebuild the KB database / index.json", by_kb["corrupt-kb"])

    def test_show_returns_full_entry_read_only_and_supports_default_root(self):
        import os

        root = self.tmp / "ro_show"
        db_path = root / "kb" / "models.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(db_path)
        con.execute("CREATE VIRTUAL TABLE entries_fts USING fts5(slug, name, claim, source_url, verified)")
        con.executemany(
            "INSERT INTO entries_fts VALUES (?,?,?,?,?)",
            [
                ("qwen-3-8b", "Qwen 3 8B", "Apache-2.0 dense model", "https://example.test/q3", "2026-10-13"),
                ("qwen-3-32b", "Qwen 3 32B", "Larger sibling", "https://example.test/q32", "2026-10-13"),
            ],
        )
        con.commit()
        con.close()
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "models-kb", "noun": "models", "db": "kb/models.db", "fts": "entries_fts"},
        ]}), encoding="utf-8")

        real_connect = sqlite3.connect
        seen_uris = []

        def spy_connect(database, *args, **kwargs):
            seen_uris.append((database, kwargs.get("uri")))
            return real_connect(database, *args, **kwargs)

        with mock.patch.object(readouts.sqlite3, "connect", side_effect=spy_connect):
            got = readouts.show(root, "models-kb", "qwen-3-8b")
        self.assertEqual(len(seen_uris), 1)
        self.assertTrue(seen_uris[0][0].endswith("?mode=ro"))
        self.assertTrue(seen_uris[0][1])
        self.assertEqual(got["kb"], "models-kb")
        self.assertEqual(got["noun"], "models")
        self.assertEqual(got["db"], "kb/models.db")
        self.assertEqual(got["slug"], "qwen-3-8b")
        self.assertEqual(got["name"], "Qwen 3 8B")
        self.assertEqual(
            got["fields"],
            {
                "slug": "qwen-3-8b",
                "name": "Qwen 3 8B",
                "claim": "Apache-2.0 dense model",
                "source_url": "https://example.test/q3",
                "verified": "2026-10-13",
            },
        )

        # root=None falls back to RND_READOUTS
        with mock.patch.dict(os.environ, {"RND_READOUTS": str(root)}):
            got_env = readouts.show(kb="models-kb", slug="qwen-3-32b")
        self.assertEqual(got_env["name"], "Qwen 3 32B")

    def test_show_missing_slug_suggestions_and_guard_errors(self):
        root = self.tmp / "ro_show_err"
        self._make_db(
            root / "kb1.db",
            [
                ("alpha-one", "Alpha One", "c1"),
                ("alpha-two", "Alpha Two", "c2"),
                ("alpha-three", "Alpha Three", "c3"),
                ("alpha-four", "Alpha Four", "c4"),
                ("alpha-five", "Alpha Five", "c5"),
                ("alpha-six", "Alpha Six", "c6"),
                ("beta-item", "Beta Item", "c7"),
            ],
        )
        outside = self.tmp / "outside_show.db"
        self._make_db(outside, [("secret", "Secret", "leak")])
        (root / "bad.db").write_bytes(b"not sqlite")
        (root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "ok-kb", "db": "kb1.db", "fts": "findings_fts"},
            {"name": "trav-kb", "db": "../outside_show.db", "fts": "findings_fts"},
            {"name": "bad-fts-kb", "db": "kb1.db", "fts": "bad!ident"},
            {"name": "missing-db-kb", "db": "nope.db", "fts": "findings_fts"},
            {"name": "corrupt-kb", "db": "bad.db", "fts": "findings_fts"},
        ]}), encoding="utf-8")

        # Typo yields close-match suggestions capped at 5
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "ok-kb", "alpha-onx")
        self.assertEqual(ctx.exception.code, "READOUTS_NOT_FOUND")
        self.assertIn("alpha-one", ctx.exception.hint)

        # Short prefix falls back to prefix matching (capped at 5)
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "ok-kb", "alp")
        self.assertEqual(ctx.exception.code, "READOUTS_NOT_FOUND")
        self.assertIn("did you mean:", ctx.exception.hint)
        suggested = [s.strip() for s in ctx.exception.hint.split("did you mean:", 1)[1].split(",")]
        self.assertLessEqual(len(suggested), 5)
        self.assertTrue(all(s.startswith("alpha-") for s in suggested))

        # Unrelated slug gives search hint; empty slug raises READOUTS_NOT_FOUND
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "ok-kb", "zzzz-nomatch")
        self.assertEqual(ctx.exception.code, "READOUTS_NOT_FOUND")
        self.assertIn("rnd readouts --kb ok-kb", ctx.exception.hint)
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "ok-kb", "")
        self.assertEqual(ctx.exception.code, "READOUTS_NOT_FOUND")

        # Unknown KB lists available KBs
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "unknown-kb", "alpha-one")
        self.assertEqual(ctx.exception.code, "READOUTS_UNKNOWN_KB")
        self.assertIn("ok-kb", ctx.exception.hint)

        # Path escape, bad fts identifier, missing DB, and corrupt DB all fail cleanly
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "trav-kb", "secret")
        self.assertEqual(ctx.exception.code, "READOUTS_INDEX_INVALID")
        self.assertIn("escapes readouts root", str(ctx.exception))

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "bad-fts-kb", "alpha-one")
        self.assertEqual(ctx.exception.code, "READOUTS_INDEX_INVALID")

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "missing-db-kb", "alpha-one")
        self.assertEqual(ctx.exception.code, "READOUTS_MISSING")

        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.show(root, "corrupt-kb", "alpha-one")
        self.assertEqual(ctx.exception.code, "READOUTS_UNREADABLE")
        self.assertTrue(ctx.exception.hint)
        # Ensure handle was closed on Windows after sqlite3.Error
        (root / "bad.db").unlink()


class CatalogDiffAndSyncTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cat_dir = self.tmp / "catalogs" / "demo"
        self.cat_dir.mkdir(parents=True)

    def test_diff_snapshots_tracks_added_removed_changed_stale_and_unreviewed(self):
        old_snap = {
            "ref": "1" * 40,
            "items": [
                {"name": "keep", "family": "core", "license": "MIT", "description": "same", "path": "a/keep/SKILL.md"},
                {"name": "mod", "family": "core", "license": "MIT", "description": "v1", "path": "a/mod/SKILL.md"},
                {"name": "gone", "family": "old", "license": "MIT", "description": "bye", "path": "a/gone/SKILL.md"},
            ],
        }
        new_snap = {
            "ref": "2" * 40,
            "items": [
                {"name": "keep", "family": "core", "license": "MIT", "description": "same", "path": "a/keep/SKILL.md"},
                {"name": "mod", "family": "gpu", "license": "Apache-2.0", "description": "v2", "path": "b/mod/SKILL.md"},
                {"name": "new-reviewed-fam", "family": "core", "license": "MIT", "description": "hi", "path": "a/nrf/SKILL.md"},
                {"name": "new-unreviewed", "family": "misc", "license": "MIT", "description": "hi", "path": "a/nu/SKILL.md"},
            ],
        }
        review = {
            "families": {"core": {"fit": "direct"}},
            "items": {"gone": {"fit": "adjacent"}, "keep": {"fit": "direct"}},
        }
        diff = catalog.diff_snapshots(old_snap, new_snap, review=review)
        self.assertEqual(diff["old_ref"], "1" * 40)
        self.assertEqual(diff["new_ref"], "2" * 40)
        self.assertFalse(diff["unchanged"])
        self.assertEqual(diff["added"], ["new-reviewed-fam", "new-unreviewed"])
        self.assertEqual(diff["removed"], ["gone"])
        self.assertEqual(diff["stale_reviews"], ["gone"])
        self.assertEqual(diff["unreviewed_added"], ["new-unreviewed"])
        self.assertEqual(len(diff["changed"]), 1)
        self.assertEqual(diff["changed"][0]["name"], "mod")
        self.assertEqual(
            set(diff["changed"][0]["fields"].keys()),
            {"family", "license", "description", "path"},
        )

        # Identical snapshot with same ref reports unchanged=True
        same = catalog.diff_snapshots(new_snap, new_snap, review=review)
        self.assertTrue(same["unchanged"])
        self.assertEqual(same["added"], [])
        self.assertEqual(same["removed"], [])
        self.assertEqual(same["changed"], [])
        self.assertEqual(same["stale_reviews"], ["gone"])

        # First-ever snapshot (old_snap=None)
        initial = catalog.diff_snapshots(None, new_snap)
        self.assertFalse(initial["unchanged"])
        self.assertEqual(initial["old_ref"], "")
        self.assertEqual(len(initial["added"]), 4)

    def test_sync_short_circuits_unchanged_ref_supports_force_and_logs_delta_and_stale(self):
        (self.cat_dir / "source.json").write_text(json.dumps({"repo": "x/y"}), encoding="utf-8")
        (self.cat_dir / "review.json").write_text(
            json.dumps({"items": {"skill-a": {"fit": "direct"}, "skill-b": {"fit": "adjacent"}}}),
            encoding="utf-8",
        )
        sha1 = "a" * 40
        sha2 = "b" * 40

        # 1. Initial sync writes catalog.json (without 'diff' key on disk) and returns diff.
        logs1 = []
        with mock.patch.object(catalog, "_gh_json", side_effect=[
            {"license": {"spdx_id": "MIT"}},
            {"sha": sha1, "tree": [
                {"path": "skills/skill-a/SKILL.md", "type": "blob"},
                {"path": "skills/skill-b/SKILL.md", "type": "blob"},
            ]},
            {"data": {"repository": {
                "f0": {"text": "---\nname: skill-a\ndescription: alpha\nlicense: MIT\n---\n", "byteSize": 40},
                "f1": {"text": "---\nname: skill-b\ndescription: beta\nlicense: MIT\n---\n", "byteSize": 40},
            }}},
        ]):
            snap1 = catalog.sync(self.tmp, "demo", log=logs1.append)
        disk1 = (self.cat_dir / "catalog.json").read_text(encoding="utf-8")
        self.assertNotIn("diff", json.loads(disk1))
        self.assertEqual(snap1["diff"]["added"], ["skill-a", "skill-b"])
        self.assertFalse(snap1["diff"]["unchanged"])
        self.assertEqual(snap1["diff"]["stale_reviews"], [])

        # 2. Second sync at same sha short-circuits before GraphQL and leaves catalog.json untouched.
        logs2 = []
        gh_calls = []

        def gh_same(args, label):
            gh_calls.append(label)
            if label == "repos/x/y":
                return {"license": {"spdx_id": "MIT"}}
            if label == "trees for x/y":
                return {"sha": sha1, "tree": [{"path": "skills/skill-a/SKILL.md", "type": "blob"}]}
            raise AssertionError(f"should not run GraphQL/contents on unchanged sha: {label}")

        with mock.patch.object(catalog, "_gh_json", side_effect=gh_same):
            snap2 = catalog.sync(self.tmp, "demo", log=logs2.append)
        self.assertEqual(gh_calls, ["repos/x/y", "trees for x/y"])
        self.assertTrue(snap2["diff"]["unchanged"])
        self.assertEqual(snap2["diff"]["added"], [])
        self.assertEqual((self.cat_dir / "catalog.json").read_text(encoding="utf-8"), disk1)
        self.assertTrue(any("already up to date" in line for line in logs2))

        # 3. force=True bypasses the short-circuit and re-fetches via GraphQL.
        logs3 = []
        gql_seen = []

        def gh_force(args, label):
            gql_seen.append(label)
            if label == "repos/x/y":
                return {"license": {"spdx_id": "MIT"}}
            if label == "trees for x/y":
                return {"sha": sha1, "tree": [
                    {"path": "skills/skill-a/SKILL.md", "type": "blob"},
                    {"path": "skills/skill-b/SKILL.md", "type": "blob"},
                ]}
            return {"data": {"repository": {
                "f0": {"text": "---\nname: skill-a\ndescription: alpha\nlicense: MIT\n---\n", "byteSize": 40},
                "f1": {"text": "---\nname: skill-b\ndescription: beta\nlicense: MIT\n---\n", "byteSize": 40},
            }}}

        with mock.patch.object(catalog, "_gh_json", side_effect=gh_force):
            snap3 = catalog.sync(self.tmp, "demo", log=logs3.append, force=True)
        self.assertTrue(any("graphql" in label for label in gql_seen))
        self.assertTrue(snap3["diff"]["unchanged"])

        # 4. Upstream change (sha2): skill-b removed (stale review!), skill-a changed, skill-c added.
        logs4 = []
        with mock.patch.object(catalog, "_gh_json", side_effect=[
            {"license": {"spdx_id": "MIT"}},
            {"sha": sha2, "tree": [
                {"path": "skills/skill-a/SKILL.md", "type": "blob"},
                {"path": "skills/skill-c/SKILL.md", "type": "blob"},
            ]},
            {"data": {"repository": {
                "f0": {"text": "---\nname: skill-a\ndescription: alpha v2\nlicense: Apache-2.0\n---\n", "byteSize": 50},
                "f1": {"text": "---\nname: skill-c\ndescription: gamma\nlicense: MIT\n---\n", "byteSize": 40},
            }}},
        ]):
            snap4 = catalog.sync(self.tmp, "demo", log=logs4.append)
        disk4 = json.loads((self.cat_dir / "catalog.json").read_text(encoding="utf-8"))
        self.assertNotIn("diff", disk4)
        self.assertEqual(disk4["ref"], sha2)
        self.assertFalse(snap4["diff"]["unchanged"])
        self.assertEqual(snap4["diff"]["added"], ["skill-c"])
        self.assertEqual(snap4["diff"]["removed"], ["skill-b"])
        self.assertEqual([c["name"] for c in snap4["diff"]["changed"]], ["skill-a"])
        self.assertEqual(snap4["diff"]["stale_reviews"], ["skill-b"])
        self.assertTrue(any("+1 added / -1 removed / ~1 changed" in line for line in logs4))
        self.assertTrue(any("stale review.json" in line and "skill-b" in line for line in logs4))


class ProbeConcurrencyTests(unittest.TestCase):
    def test_probe_github_parallelizes_release_and_code_when_github_is_none(self):
        barrier = threading.Barrier(2, timeout=2.0)
        main_tid = threading.get_ident()
        call_tids = {}
        lock = threading.Lock()
        repo_doc = fixture("github-repo.json")
        rel_doc = fixture("github-release.json")
        code_doc = fixture("github-code.json")

        def live_gh(path, *fields):
            with lock:
                call_tids[path] = threading.get_ident()
            if path == "repos/NVIDIA/NeMo-Relay":
                return repo_doc
            if path == "repos/NVIDIA/NeMo-Relay/releases/latest":
                barrier.wait()
                return rel_doc
            if path == "search/code":
                barrier.wait()
                return code_doc
            raise AssertionError(f"unexpected path {path}")

        with mock.patch.object(probe, "gh_json", side_effect=live_gh):
            out = probe.probe("https://github.com/NVIDIA/NeMo-Relay")

        self.assertEqual(out["licence"], "Apache-2.0")
        self.assertEqual(out["latest"], "0.10.0")
        self.assertGreater(out["telemetry_hits"], 0)
        self.assertEqual(call_tids["repos/NVIDIA/NeMo-Relay"], main_tid)
        self.assertNotEqual(call_tids["repos/NVIDIA/NeMo-Relay/releases/latest"], main_tid)
        self.assertNotEqual(call_tids["search/code"], main_tid)
        self.assertNotEqual(call_tids["repos/NVIDIA/NeMo-Relay/releases/latest"], call_tids["search/code"])

        # Custom github seam stays strictly sequential on the calling thread.
        seam_tids = []

        def seam_gh(path, *fields):
            seam_tids.append(threading.get_ident())
            if path == "repos/NVIDIA/NeMo-Relay":
                return repo_doc
            if path == "repos/NVIDIA/NeMo-Relay/releases/latest":
                return rel_doc
            return code_doc

        out_seq = probe.probe("https://github.com/NVIDIA/NeMo-Relay", github=seam_gh)
        self.assertEqual(out_seq, out)
        self.assertEqual(seam_tids, [main_tid, main_tid, main_tid])

    def test_probe_many_validates_workers_and_empty_inputs(self):
        for bad in (0, -2, True, False, 1.5, "4"):
            with self.assertRaises(probe.ProbeError) as ctx:
                probe.probe_many([], workers=bad)
            self.assertEqual(ctx.exception.code, "PROBE_BAD_WORKERS")
            self.assertTrue(ctx.exception.hint)
        self.assertEqual(probe.probe_many([]), [])

    def test_probe_many_default_workers_seam_sequential_and_live_bounded(self):
        urls = [f"https://pypi.org/project/pkg{i}" for i in range(6)]
        pypi_doc = fixture("pypi.json")
        main_tid = threading.get_ident()
        seam_tids = []

        def seam_fetch(url):
            seam_tids.append(threading.get_ident())
            return pypi_doc

        res_seam = probe.probe_many(urls, fetch=seam_fetch)
        self.assertEqual(len(res_seam), 6)
        self.assertTrue(all(tid == main_tid for tid in seam_tids))

        lock = threading.Lock()
        active = 0
        peak_active = 0
        seen_count = 0
        barrier = threading.Barrier(4, timeout=2.0)

        def live_http_json(url):
            nonlocal active, peak_active, seen_count
            with lock:
                idx = seen_count
                seen_count += 1
                active += 1
                if active > peak_active:
                    peak_active = active
            try:
                if idx < 4:
                    barrier.wait()
                return pypi_doc
            finally:
                with lock:
                    active -= 1

        with mock.patch.object(probe, "http_json", side_effect=live_http_json):
            res_live = probe.probe_many(urls)
        self.assertEqual([r["url"] for r in res_live], urls)
        self.assertEqual(peak_active, 4)

    def test_probe_many_preserves_order_isolates_errors_and_runs_sqlite_library_on_main_thread(self):
        urls = [
            "https://github.com/NVIDIA/NeMo-Relay",
            "https://example.com/unsupported",
            "https://pypi.org/project/nemo-relay",
            "https://huggingface.co/nvidia/Some-Model",
            "https://www.npmjs.com/package/nemo-relay",
            123,
        ]
        barrier = threading.Barrier(4, timeout=2.0)
        late_done = threading.Event()
        worker_tids = set()
        lock = threading.Lock()

        answers_gh = {
            "repos/NVIDIA/NeMo-Relay": fixture("github-repo.json"),
            "repos/NVIDIA/NeMo-Relay/releases/latest": fixture("github-release.json"),
            "search/code": fixture("github-code.json"),
        }
        pypi_doc = fixture("pypi.json")
        hf_doc = fixture("hf-model.json")
        npm_doc = fixture("npm.json")

        def gh_seam(path, *fields):
            with lock:
                worker_tids.add(threading.get_ident())
            if path == "repos/NVIDIA/NeMo-Relay":
                barrier.wait()
                # Force first URL to complete last so ordering must rely on input index.
                late_done.wait(timeout=2.0)
            return answers_gh[path]

        def fetch_seam(url):
            with lock:
                worker_tids.add(threading.get_ident())
            host = urllib.parse.urlparse(url).hostname
            if host == "pypi.org":
                barrier.wait()
                return pypi_doc
            if host == "huggingface.co":
                barrier.wait()
                return hf_doc
            if host == "registry.npmjs.org":
                barrier.wait()
                try:
                    return npm_doc
                finally:
                    late_done.set()
            raise AssertionError(f"unexpected url {url}")

        # Real SQLite connection with check_same_thread=True verifies library() only runs on main thread.
        con = sqlite3.connect(":memory:")
        self.addCleanup(con.close)
        con.row_factory = sqlite3.Row
        con.executescript(store.SCHEMA)
        con.execute(
            "INSERT INTO entries (id, title, kind, relevance, date, path) VALUES (?,?,?,?,?,?)",
            ("nemo-entry", "NeMo-Relay entry", "finding", "act", "2026-10-13", "nemo.md"),
        )
        con.execute(
            "INSERT INTO entries_fts (id, title, tags, body) VALUES (?,?,?,?)",
            ("nemo-entry", "NeMo-Relay entry", "relay", "NeMo-Relay and nemo-relay in library"),
        )

        main_tid = threading.get_ident()
        lib_calls = []

        def sqlite_library(short):
            self.assertEqual(threading.get_ident(), main_tid)
            lib_calls.append(short)
            ents, items = store.search(con, short, limit=5, exact=True)
            return [r["id"] for r in ents] + [f"{r['catalog']}:{r['name']}" for r in items]

        reports = probe.probe_many(urls, github=gh_seam, fetch=fetch_seam, library=sqlite_library, workers=4)

        self.assertGreaterEqual(len(worker_tids), 2)
        self.assertNotIn(main_tid, worker_tids)
        self.assertEqual([r["url"] for r in reports], urls)
        self.assertEqual([r["kind"] for r in reports], ["github", "invalid", "pypi", "huggingface", "npm", "invalid"])
        self.assertEqual(reports[0]["licence"], "Apache-2.0")
        self.assertEqual(reports[0]["library_hits"], ["nemo-entry"])
        self.assertEqual(reports[1]["error"]["code"], "PROBE_UNSUPPORTED_URL")
        self.assertTrue(reports[1]["error"]["message"])
        self.assertTrue(reports[1]["error"]["hint"])
        self.assertEqual(reports[5]["error"]["code"], "PROBE_UNSUPPORTED_URL")
        self.assertEqual(lib_calls, ["NeMo-Relay", "nemo-relay", "Some-Model", "nemo-relay"])

    def test_format_network_error_and_pinned_connection_guards(self):
        import email.message
        import http.client
        import io
        import socket
        import subprocess
        import urllib.error

        def mk_http_err(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
            hdrs = email.message.Message()
            if retry_after is not None:
                hdrs["Retry-After"] = retry_after
            return urllib.error.HTTPError("https://example.com/x", code, "err", hdrs, io.BytesIO(b""))

        self.assertIn("retry after 12s", probe.format_network_error(mk_http_err(429, "12")))
        self.assertIn("service temporarily unavailable; retry after 30s", probe.format_network_error(mk_http_err(503, "30")))
        self.assertIn("service temporarily unavailable; retry later", probe.format_network_error(mk_http_err(503)))
        self.assertIn("authentication or access denied", probe.format_network_error(mk_http_err(401)))
        self.assertIn("authentication or access denied", probe.format_network_error(mk_http_err(403)))
        self.assertIn("resource not found", probe.format_network_error(mk_http_err(404)))
        self.assertIn("remote server error", probe.format_network_error(mk_http_err(502)))

        self.assertIn("DNS lookup failed", probe.format_network_error(urllib.error.URLError(socket.gaierror("nxdomain"))))
        self.assertIn("request timed out", probe.format_network_error(urllib.error.URLError(TimeoutError("slow"))))
        self.assertIn("network request failed", probe.format_network_error(urllib.error.URLError(OSError("reset"))))
        self.assertIn("request timed out", probe.format_network_error(urllib.error.URLError("operation timed out")))
        self.assertIn("DNS lookup failed", probe.format_network_error(urllib.error.URLError("getaddrinfo failed")))
        self.assertIn("check network access and retry", probe.format_network_error(urllib.error.URLError("unexpected")))

        self.assertIn("DNS lookup failed", probe.format_network_error(socket.gaierror("dns")))
        self.assertIn("request timed out", probe.format_network_error(TimeoutError("t")))
        self.assertIn("request timed out", probe.format_network_error(subprocess.TimeoutExpired(["gh"], 5)))
        self.assertIn("incomplete or malformed HTTP response", probe.format_network_error(http.client.HTTPException("bad")))
        self.assertIn("network error", probe.format_network_error(OSError("broken pipe")))

        # _connect_pinned guards: non-global resolved IP, connection retry fallback, peer IP verification
        bad_pinned = {("example.com", 443): [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("127.0.0.1", 443))]}
        with self.assertRaisesRegex(ValueError, "non-global IP"):
            probe._connect_pinned("example.com", 443, 2.0, pinned_addrs=bad_pinned)

        fake_sock_fail = mock.MagicMock()
        fake_sock_fail.connect.side_effect = OSError("first addr unreachable")
        fake_sock_ok = mock.MagicMock()
        fake_sock_ok.getpeername.return_value = ("93.184.216.34", 443)
        multi_pinned = {
            ("example.com", 443): [
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.35", 443)),
                (socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443)),
            ]
        }
        with mock.patch("mcptoolshop_rnd.probe.socket.socket", side_effect=[fake_sock_fail, fake_sock_ok]):
            sock_ret, peer_ip = probe._connect_pinned(
                "example.com", 443, 2.0, source_address=("0.0.0.0", 0), pinned_addrs=multi_pinned
            )
        self.assertIs(sock_ret, fake_sock_ok)
        self.assertEqual(peer_ip, "93.184.216.34")
        fake_sock_fail.close.assert_called_once()

        for bad_peer, pattern in (
            (OSError("not connected"), "could not verify peer IP"),
            ((), "invalid peer address"),
            (("127.0.0.1", 443), "not a global IP"),
        ):
            fs = mock.MagicMock()
            if isinstance(bad_peer, Exception):
                fs.getpeername.side_effect = bad_peer
            else:
                fs.getpeername.return_value = bad_peer
            p_map = {("example.com", 443): [(socket.AF_INET, socket.SOCK_STREAM, 0, "", ("93.184.216.34", 443))]}
            with mock.patch("mcptoolshop_rnd.probe.socket.socket", return_value=fs):
                with self.assertRaisesRegex(ValueError, pattern):
                    probe._connect_pinned("example.com", 443, 2.0, pinned_addrs=p_map)
            fs.close.assert_called_once()

        # _SafeHTTPConnection / _SafeHTTPSConnection tunnel & TLS wrap cleanup
        http_con = probe._SafeHTTPConnection("example.com", 80)
        http_con._tunnel_host = "127.0.0.1"
        with self.assertRaisesRegex(ValueError, "HTTP proxy tunneling"):
            http_con.connect()

        https_con = probe._SafeHTTPSConnection("example.com", 443)
        https_con._tunnel_host = "127.0.0.1"
        with self.assertRaisesRegex(ValueError, "HTTPS proxy tunneling"):
            https_con.connect()

        https_con2 = probe._SafeHTTPSConnection("example.com", 443)
        raw_sock = mock.MagicMock()
        https_con2._context = mock.MagicMock()
        https_con2._context.wrap_socket.side_effect = OSError("tls handshake failed")
        with mock.patch("mcptoolshop_rnd.probe._connect_pinned", return_value=(raw_sock, "93.184.216.34")):
            with self.assertRaisesRegex(OSError, "tls handshake failed"):
                https_con2.connect()
        raw_sock.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
