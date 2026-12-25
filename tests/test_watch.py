"""rnd watch.

The parsers run on responses recorded from the live sources on 2026-10-13 (tests/fixtures/watch/, trimmed to the
fields read), and the page test uses the pattern from the shipped watchlist, so a change to either is caught here.
"""

import http.client
import io
import json
import tempfile
import threading
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import cli, watch

HERE = Path(__file__).resolve().parent
FIX = HERE / "fixtures" / "watch"
WATCHLIST = HERE.parent / "docs" / "watchlist.json"


def text(name):
    return (FIX / name).read_text(encoding="utf-8")


def fixture(name):
    return json.loads(text(name))


class ParserTests(unittest.TestCase):
    def test_releases_from_recorded_response(self):
        items = watch.from_releases(fixture("github-releases.json"))
        self.assertEqual(len(items), 3)
        self.assertTrue(items[0]["key"].startswith("v0.40"))
        self.assertTrue(items[0]["url"].startswith("https://github.com/ollama/ollama/releases/tag/"))

    def test_release_bodies_are_kept_and_capped(self):
        rows = [{"tag_name": "v1", "body": "x" * (watch.BODY_CAP + 50)}, {"tag_name": "v0"}]
        items = watch.from_releases(rows)
        self.assertEqual(len(items[0]["body"]), watch.BODY_CAP)
        self.assertEqual(items[1]["body"], "")
        message = "title" + "\n\n" + "more detail"
        commits = watch.from_commits([{"sha": "b" * 40, "commit": {"message": message}}])
        self.assertEqual((commits[0]["title"], commits[0]["body"]), ("title", message))

    def test_drafts_are_skipped(self):
        rows = [{"tag_name": "v2", "draft": True}, {"tag_name": "v1", "published_at": "2026-10-01T00:00:00Z"}]
        self.assertEqual([i["key"] for i in watch.from_releases(rows)], ["v1"])

    def test_commits_from_recorded_response(self):
        items = watch.from_commits(fixture("github-commits.json"))
        self.assertEqual(len(items[0]["key"]), 12)
        self.assertTrue(items[0]["title"])
        self.assertEqual(watch.from_commits([{"sha": "a" * 40, "commit": {"message": ""}}])[0]["title"], "")

    def test_hf_listing_from_recorded_response(self):
        items = watch.from_hf_list(fixture("hf-models.json"))
        self.assertTrue(all(i["key"].startswith("nvidia/") for i in items))
        self.assertEqual(items[0]["url"], f"https://huggingface.co/{items[0]['key']}")

    def test_atom_feed_takes_the_alternate_link_not_the_replies_link(self):
        items = watch.from_feed(text("feed-atom.xml"))
        self.assertEqual(len(items), 3)
        self.assertTrue(items[0]["key"].startswith("https://developer.nvidia.com/blog/?p="))
        self.assertNotIn("#comments", items[0]["url"])
        self.assertTrue(items[0]["title"].startswith("NVIDIA Run:ai"))
        self.assertEqual(items[0]["date"], "2026-10-13T14:19:40Z")

    def test_rss_feed_from_recorded_response(self):
        items = watch.from_feed(text("feed-rss.xml"))
        self.assertEqual([i["title"] for i in items], ["0.10.0", "0.10.0rc4", "0.10.0rc3"])
        self.assertEqual(items[0]["key"], "https://pypi.org/project/nemo-relay/0.10.0/")

    def test_cuda_page_with_the_shipped_pattern(self):
        src = next(s for s in watch.load_watchlist(WATCHLIST) if s["id"] == "cuda-toolkit")
        items = watch.from_page(text("cuda-page.html"), src["pattern"], src["url"])
        self.assertEqual([i["key"] for i in items], ["CUDA Toolkit 13.4 Update 2"])

    def test_from_feed_strips_whitespace_only_ids_guids_dates_and_atom_hrefs(self):
        # F-3e10894b: whitespace-only Atom <id>/<published>/<link href> fall back instead of dropping item
        atom = (
            '<?xml version="1.0"?>'
            '<feed xmlns="http://www.w3.org/2005/Atom">'
            '<entry>'
            '<id>   \n\t  </id>'
            '<title>  Atom Item  </title>'
            '<link rel="alternate" href="   "/>'
            '<link rel="alternate" href="  https://example.test/atom-1  "/>'
            '<published>  \n  </published>'
            '<updated> 2026-12-20T00:00:00Z </updated>'
            '</entry>'
            '</feed>'
        )
        atom_items = watch.from_feed(atom)
        self.assertEqual(len(atom_items), 1)
        self.assertEqual(atom_items[0]["key"], "https://example.test/atom-1")
        self.assertEqual(atom_items[0]["url"], "https://example.test/atom-1")
        self.assertEqual(atom_items[0]["date"], "2026-12-20T00:00:00Z")

        # F-3e10894b: whitespace-only RSS <guid> falls back to <link> or <title>
        rss = (
            '<?xml version="1.0"?>'
            '<rss version="2.0"><channel>'
            '<item><guid>  \n </guid><link> https://example.test/rss-1 </link><title>R1</title></item>'
            '<item><guid>  </guid><link>   </link><title> R2 Title </title></item>'
            '</channel></rss>'
        )
        rss_items = watch.from_feed(rss)
        self.assertEqual([i["key"] for i in rss_items], ["https://example.test/rss-1", "R2 Title"])

        rdf = (
            '<?xml version="1.0"?>'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/">'
            '<item><guid> \t </guid><title> RDF Title </title></item>'
            '</rdf:RDF>'
        )
        rdf_items = watch.from_feed(rdf)
        self.assertEqual([i["key"] for i in rdf_items], ["RDF Title"])

    def test_fetch_items_and_from_page_reject_invalid_kind_and_bad_page_patterns(self):
        # F-50ed306d: invalid kind and 0-group / 2-group / missing page patterns raise WatchError('WATCHLIST_INVALID')
        with self.assertRaises(watch.WatchError) as ctx:
            watch.fetch_items({"id": "bad", "kind": "unknown-kind", "url": "https://example.test/x"}, fetch=lambda _u: "ok")
        self.assertEqual(ctx.exception.code, "WATCHLIST_INVALID")

        for bad_pat in (None, "", "no-capture-group", r"(one)(two)", "(unclosed"):
            with self.assertRaises(watch.WatchError) as ctx:
                watch.from_page("no-capture-group onetwo", bad_pat, "https://example.test/p")
            self.assertEqual(ctx.exception.code, "WATCHLIST_INVALID")
            with self.assertRaises(watch.WatchError) as ctx:
                watch.fetch_items({"id": "p", "kind": "page", "url": "https://example.test/p", "pattern": bad_pat},
                                  fetch=lambda _u: "no-capture-group onetwo")
            self.assertEqual(ctx.exception.code, "WATCHLIST_INVALID")

        # check() isolates invalid kind / 0-group pattern into unknown without crashing sibling sources
        sources = [
            {"id": "bad-kind", "kind": "bogus", "url": "https://example.test/x", "why": "w"},
            {"id": "bad-pat", "kind": "page", "url": "https://example.test/p", "pattern": "no-group", "why": "w"},
            {"id": "good", "kind": "feed", "url": "https://example.test/f", "why": "w"},
        ]
        rep, _ = watch.check(sources, {}, fetch=lambda _u: text("feed-rss.xml"), now="t1")
        self.assertEqual(rep["unknown"], ["bad-kind", "bad-pat"])
        self.assertIsNone(rep["sources"][2]["unknown"])


class FetchTests(unittest.TestCase):
    def test_each_kind_goes_to_its_source(self):
        calls = []

        def github(path, *fields):
            calls.append(path)
            return fixture("github-commits.json")

        pages = {"https://hf.test/api": text("hf-models.json"), "https://docs.test/notes": text("cuda-page.html")}
        commits = watch.fetch_items({"kind": "github-commits", "url": "https://github.com/NVIDIA/skills"},
                                    github=github, fetch=pages.get)
        models = watch.fetch_items({"kind": "huggingface", "url": "https://hf.test/api"}, github=github, fetch=pages.get)
        page = watch.fetch_items({"kind": "page", "url": "https://docs.test/notes", "pattern": r"<title>(CUDA Toolkit [\d.]+)"},
                                 github=github, fetch=pages.get)
        self.assertEqual(calls, ["repos/NVIDIA/skills/commits"])
        self.assertEqual(len(commits[0]["key"]), 12)
        self.assertTrue(models[0]["key"].startswith("nvidia/"))
        self.assertEqual(page[0]["key"], "CUDA Toolkit 13.4")


class WatchlistTests(unittest.TestCase):
    def test_unreadable_watchlist(self):
        with self.assertRaises(watch.WatchError) as ctx:
            watch.load_watchlist(FIX / "missing.json")
        self.assertEqual(ctx.exception.code, "WATCHLIST_UNREADABLE")

    def test_shipped_watchlist_loads(self):
        sources = watch.load_watchlist(WATCHLIST)
        self.assertGreaterEqual(len(sources), 10)
        self.assertTrue(all(s.get("why") for s in sources))

    def test_invalid_watchlists_are_refused(self):
        bad = [
            [{"id": "a", "kind": "rss-ish", "url": "https://example.test/x"}],
            [{"id": "a", "kind": "feed", "url": "https://example.test/x"},
             {"id": "a", "kind": "feed", "url": "https://example.test/y"}],
            [{"id": "a", "kind": "github-releases", "url": "https://gitlab.com/a/b"}],
            [{"id": "a", "kind": "github-releases", "url": "https://github.com/../users"}],
            [{"id": "a", "kind": "github-commits", "url": "https://github.com/a/.."}],
            [{"id": "a", "kind": "feed", "url": "file:///etc/passwd"}],
            [{"id": "a", "kind": "feed", "url": "ftp://example.test/feed"}],
            [{"id": "a", "kind": "feed", "url": "http://example.test/feed"}],
            [{"id": "a", "kind": "feed", "url": "https://127.0.0.1/feed"}],
            [{"id": "a", "kind": "feed", "url": "https://169.254.169.254/latest"}],
            [{"id": "a", "kind": "feed", "url": "https://localhost/feed"}],
            [{"id": "a", "kind": "huggingface", "url": "https://evil.example/api/models"}],
            [{"id": "a", "kind": "page", "url": "https://example.test/x", "pattern": "no group"}],
            [{"id": "a", "kind": "page", "url": "https://example.test/x", "pattern": "(unclosed"}],
            ["not-a-dict"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "w.json"
            for sources in bad:
                path.write_text(json.dumps({"sources": sources}), encoding="utf-8")
                with self.assertRaises(watch.WatchError) as ctx:
                    watch.load_watchlist(path)
                self.assertEqual(ctx.exception.code, "WATCHLIST_INVALID")
            for root_doc in ([], {"sources": "not-a-list"}):
                path.write_text(json.dumps(root_doc), encoding="utf-8")
                with self.assertRaises(watch.WatchError) as ctx:
                    watch.load_watchlist(path)
                self.assertEqual(ctx.exception.code, "WATCHLIST_INVALID")


SOURCES = [
    {"id": "rel", "kind": "github-releases", "url": "https://github.com/o/r", "why": "w"},
    {"id": "blog", "kind": "feed", "url": "https://example.test/feed", "why": "w"},
]


class CheckTests(unittest.TestCase):
    def setUp(self):
        self.releases = [{"tag_name": "v2", "published_at": "2026-10-02T00:00:00Z"},
                         {"tag_name": "v1", "published_at": "2026-10-01T00:00:00Z"}]
        self.feed = text("feed-atom.xml")

    def github(self, path, *fields):
        self.assertEqual(path, "repos/o/r/releases")
        return self.releases

    def fetch(self, url):
        if isinstance(self.feed, Exception):
            raise self.feed
        return self.feed

    def test_first_run_is_a_baseline_and_reports_nothing_new(self):
        rep, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        self.assertEqual(rep["new_total"], 0)
        self.assertTrue(all(r["baseline"] for r in rep["sources"]))
        self.assertEqual(state["rel"]["seen"], ["v2", "v1"])
        self.assertEqual(rep["sources"][0]["latest"]["key"], "v2")

    def test_second_run_reports_only_the_new_items_newest_first(self):
        _, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        self.releases.insert(0, {"tag_name": "v3", "published_at": "2026-10-03T00:00:00Z"})
        rep, state2 = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        rel = rep["sources"][0]
        self.assertEqual([i["key"] for i in rel["new"]], ["v3"])
        self.assertFalse(rel["baseline"])
        self.assertEqual(state2["rel"]["seen"][:3], ["v3", "v2", "v1"])
        self.assertEqual(rep["new_total"], 1)
        self.assertEqual(state["rel"]["seen"], ["v2", "v1"], "the state passed in is not changed")

    def test_latest_is_the_newest_stable_release_and_a_newer_prerelease_is_reported_apart(self):
        # The first watch run reported Ollama's v0.40.4-rc1 as the latest version; the stable release was v0.40.3.
        self.releases.insert(0, {"tag_name": "v3-rc1", "prerelease": True, "published_at": "2026-10-03T00:00:00Z"})
        rep, _ = watch.check(SOURCES[:1], {}, github=self.github, fetch=self.fetch, now="t1")
        row = rep["sources"][0]
        self.assertEqual(row["latest"]["key"], "v2")
        self.assertEqual(row["latest_prerelease"]["key"], "v3-rc1")
        rep, _ = watch.check(SOURCES[:1], {}, github=lambda *a: [{"tag_name": "v9-rc1", "prerelease": True}],
                             fetch=self.fetch, now="t1")
        self.assertEqual(rep["sources"][0]["latest"]["key"], "v9-rc1")
        self.assertIsNone(rep["sources"][0]["latest_prerelease"])

    def test_unreachable_source_is_unknown_and_its_state_is_kept(self):
        _, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        self.feed = urllib.error.URLError("down")
        rep, state2 = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        blog = rep["sources"][1]
        self.assertIn("URLError", blog["unknown"])
        self.assertEqual(rep["unknown"], ["blog"])
        self.assertEqual(state2["blog"], state["blog"])

    def test_malformed_feed_is_unknown_not_a_crash(self):
        self.feed = "<feed><entry>"
        rep, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        self.assertIn("ParseError", rep["sources"][1]["unknown"])
        self.assertNotIn("blog", state)

    def test_only_limits_the_check_and_leaves_other_state_alone(self):
        prior = {"blog": {"seen": ["x"], "checked": "t0"}}
        rep, state = watch.check(SOURCES, prior, github=self.github, fetch=self.fetch, only={"rel"}, now="t1")
        self.assertEqual([r["id"] for r in rep["sources"]], ["rel"])
        self.assertEqual(state["blog"], prior["blog"])

    def test_seen_keys_are_capped(self):
        prior = {"rel": {"seen": [f"old{i}" for i in range(watch.KEEP)], "checked": "t0"}}
        _, state = watch.check(SOURCES[:1], prior, github=self.github, fetch=self.fetch, now="t1")
        self.assertEqual(len(state["rel"]["seen"]), watch.KEEP)
        self.assertEqual(state["rel"]["seen"][:2], ["v2", "v1"])

    def test_duplicate_keys_in_single_fetch_are_deduplicated(self):
        _, state = watch.check(SOURCES[:1], {}, github=self.github, fetch=self.fetch, now="t1")
        self.releases = [
            {"tag_name": "v3", "name": "first"},
            {"tag_name": "v3", "name": "duplicate"},
            {"tag_name": "v2"},
        ]
        rep, state2 = watch.check(SOURCES[:1], state, github=self.github, fetch=self.fetch, now="t2")
        self.assertEqual([i["key"] for i in rep["sources"][0]["new"]], ["v3"])
        self.assertEqual(state2["rel"]["seen"][:3], ["v3", "v2", "v1"])

    def test_unexpected_api_payload_marks_source_unknown_not_crash(self):
        rep, _ = watch.check(SOURCES[:1], {}, github=lambda *a: {"message": "API rate limit exceeded"}, now="t1")
        self.assertIn("WatchError", rep["sources"][0]["unknown"])
        self.assertEqual(rep["unknown"], ["rel"])

    def test_empty_github_release_list_via_gh_json_is_healthy_empty_not_unknown(self):
        from mcptoolshop_rnd import probe
        import subprocess
        done = subprocess.CompletedProcess([], 0, stdout="[]", stderr="")
        with mock.patch.object(probe.subprocess, "run", return_value=done):
            rep, state = watch.check(SOURCES[:1], {}, now="t1")
        self.assertEqual(rep["unknown"], [])
        self.assertEqual(state["rel"]["seen"], [])

    def test_feed_rejects_dtd_entity_bombs_non_feed_xml_and_oversize(self):
        bomb = (
            '<?xml version="1.0"?>'
            '<!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;">]>'
            '<rss version="2.0"><channel><item><title>&lol2;</title></item></channel></rss>'
        )
        with self.assertRaises(watch.WatchError) as ctx:
            watch.from_feed(bomb)
        self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")

        xhtml = "<html><head><title>502</title></head><body><item>nope</item></body></html>"
        with self.assertRaises(watch.WatchError) as ctx:
            watch.from_feed(xhtml)
        self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")

        self.feed = bomb
        rep, _ = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        self.assertIn("WatchError", rep["sources"][1]["unknown"])

        with mock.patch.object(watch, "MAX_FEED_BYTES", 64):
            with self.assertRaises(watch.WatchError) as ctx:
                watch.from_feed("<rss><channel><item><title>" + "x" * 80 + "</title></item></channel></rss>")
            self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")

        rdf = (
            '<?xml version="1.0"?>'
            '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" '
            'xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<item><title>RDF1</title><link>https://example.test/1</link><dc:date>2026-10-13</dc:date></item>'
            '</rdf:RDF>'
        )
        items = watch.from_feed(rdf)
        self.assertEqual(items[0]["title"], "RDF1")
        self.assertEqual(items[0]["date"], "2026-10-13")

    def test_http_exception_hints_and_zero_match_page_rot(self):
        # F-b871d4f7: IncompleteRead and BadStatusLine degrade gracefully to unknown while preserving state
        _, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        for exc in (http.client.IncompleteRead(b"x", 5), http.client.BadStatusLine("HTTP/1.1 ???")):
            self.feed = exc
            rep, state2 = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
            self.assertIn(type(exc).__name__, rep["sources"][1]["unknown"])
            self.assertEqual(rep["unknown"], ["blog"])
            self.assertEqual(state2["blog"], state["blog"])

        # F-89d050f9: WatchError and ProbeError hints survive into unknown diagnostics
        self.feed = watch.WatchError("WATCH_BAD_PAYLOAD", "bad feed", "check the feed URL")
        rep, _ = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        self.assertIn("check the feed URL", rep["sources"][1]["unknown"])

        # F-f255aad7: from_page zero matches flags WATCH_BAD_PAYLOAD instead of silent healthy empty
        with self.assertRaises(watch.WatchError) as ctx:
            watch.from_page("<html><body>502 Bad Gateway</body></html>", r"v(\d+\.\d+)", "https://example.test/notes")
        self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")

        page_src = [{"id": "notes", "kind": "page", "url": "https://example.test/notes",
                     "pattern": r"v(\d+\.\d+)", "why": "w"}]
        prior = {"notes": {"seen": ["1.0"], "checked": "t1"}}
        rep, state3 = watch.check(page_src, prior, fetch=lambda _u: "<html><body>maintenance</body></html>", now="t2")
        self.assertEqual(rep["unknown"], ["notes"])
        self.assertIn("WATCH_BAD_PAYLOAD" if "WATCH_BAD_PAYLOAD" in rep["sources"][0]["unknown"] else "WatchError",
                      rep["sources"][0]["unknown"])
        self.assertEqual(state3["notes"], prior["notes"])

    def test_network_error_hints_and_http_error_handle_closure(self):
        # F-1c36349f: watch._check_one formats 429 Retry-After, DNS gaierror, and TimeoutError with hints & closes HTTPError
        import socket

        _, state = watch.check(SOURCES, {}, github=self.github, fetch=self.fetch, now="t1")
        closed = []
        fp = io.BytesIO(b"rate limit")
        orig_close = fp.close

        def track_close():
            closed.append(True)
            orig_close()

        fp.close = track_close
        hdrs = http.client.HTTPMessage()
        hdrs["Retry-After"] = "60"
        self.feed = urllib.error.HTTPError("https://example.test/feed", 429, "Too Many Requests", hdrs, fp)
        rep, state2 = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        self.assertTrue(closed)
        self.assertIn("HTTPError:", rep["sources"][1]["unknown"])
        self.assertIn("retry after 60s", rep["sources"][1]["unknown"].lower())
        self.assertEqual(state2["blog"], state["blog"])

        self.feed = socket.gaierror(11001, "getaddrinfo failed")
        rep_dns, _ = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        self.assertIn("gaierror:", rep_dns["sources"][1]["unknown"])
        self.assertIn("dns", rep_dns["sources"][1]["unknown"].lower())

        self.feed = TimeoutError("timed out")
        rep_to, _ = watch.check(SOURCES, state, github=self.github, fetch=self.fetch, now="t2")
        self.assertIn("TimeoutError:", rep_to["sources"][1]["unknown"])
        self.assertIn("timed out", rep_to["sources"][1]["unknown"].lower())


class HttpGuardTests(unittest.TestCase):
    def test_http_text_blocks_ssrf_redirects_and_oversize(self):
        for bad in ("file:///etc/passwd", "http://example.com/a", "https://127.0.0.1/a", "https://10.0.0.1/a"):
            with self.assertRaises(watch.WatchError):
                watch.http_text(bad)

        with mock.patch("mcptoolshop_rnd.probe.socket.getaddrinfo",
                        return_value=[(None, None, None, None, ("127.0.0.1", 443))]):
            with self.assertRaises(watch.WatchError):
                watch.http_text("https://rebind.example/feed")

        class FakeResp(io.BytesIO):
            def __init__(self, payload: bytes, peer=("93.184.216.34", 443)):
                super().__init__(payload)
                sock = mock.Mock()
                sock.getpeername.return_value = peer
                self._sock = sock
            def geturl(self):
                return "https://example.com/feed"
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        class FakeOpener:
            def open(self, req, timeout=None):
                return FakeResp(b"0123456789")

        with mock.patch("mcptoolshop_rnd.probe.socket.getaddrinfo",
                        return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            with mock.patch("mcptoolshop_rnd.probe.urllib.request.build_opener", return_value=FakeOpener()):
                with mock.patch.object(watch, "MAX_HTTP_BYTES", 5):
                    with self.assertRaises(watch.WatchError):
                        watch.http_text("https://example.com/feed")

        # Redirect handler must reject private redirect targets and enforce hop cap
        from mcptoolshop_rnd.probe import _SafeRedirectHandler
        handler = _SafeRedirectHandler(max_redirects=2)
        req = watch.urllib.request.Request("https://example.com/start")
        with self.assertRaises(ValueError):
            handler.redirect_request(req, None, 302, "Found", {}, "https://169.254.169.254/latest/meta-data/")
        with mock.patch("mcptoolshop_rnd.probe.socket.getaddrinfo",
                        return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            handler2 = _SafeRedirectHandler(max_redirects=1)
            self.assertIsNotNone(handler2.redirect_request(req, None, 302, "Found", {}, "https://example.com/hop1"))
            with self.assertRaises(ValueError):
                handler2.redirect_request(req, None, 302, "Found", {}, "https://example.com/hop2")

        # fetch_items enforces feed-specific cap even before from_feed
        with mock.patch.object(watch, "http_text", return_value=text("feed-rss.xml")) as ht:
            watch.fetch_items({"kind": "feed", "url": "https://example.test/feed.xml"})
            self.assertEqual(ht.call_args.kwargs.get("max_bytes"), watch.MAX_FEED_BYTES)

        # F-66c8cd87: response size/header/redirect limits emit WATCH_BAD_PAYLOAD, not WATCH_INVALID_URL
        with mock.patch("mcptoolshop_rnd.probe.socket.getaddrinfo",
                        return_value=[(None, None, None, None, ("93.184.216.34", 443))]):
            with mock.patch("mcptoolshop_rnd.probe.urllib.request.build_opener", return_value=FakeOpener()):
                with mock.patch.object(watch, "MAX_HTTP_BYTES", 5):
                    with self.assertRaises(watch.WatchError) as ctx:
                        watch.http_text("https://example.com/feed")
                    self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")
                    self.assertTrue(ctx.exception.hint)
            with mock.patch("mcptoolshop_rnd.probe.urllib.request.build_opener") as bo:
                from mcptoolshop_rnd.probe import FetchResponseError
                bo.return_value.open.side_effect = FetchResponseError("too many redirects (limit 5)", "redir hint")
                with self.assertRaises(watch.WatchError) as ctx:
                    watch.http_text("https://example.com/feed")
                self.assertEqual(ctx.exception.code, "WATCH_BAD_PAYLOAD")


class StateTests(unittest.TestCase):
    def test_missing_state_is_empty_and_save_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "state.json"
            self.assertEqual(watch.load_state(path), {})
            watch.save_state(path, {"a": {"seen": ["é"], "checked": "t"}})
            self.assertEqual(watch.load_state(path)["a"]["seen"], ["é"])

    def test_corrupt_state_is_refused_not_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            for bad in ("{not json", "[]", '{"a": "not-dict"}', '{"a": {"seen": "not-list"}}'):
                path.write_text(bad, encoding="utf-8")
                with self.assertRaises(watch.WatchError) as ctx:
                    watch.load_state(path)
                self.assertEqual(ctx.exception.code, "WATCH_STATE_UNREADABLE")

    def test_save_state_writes_lf_and_cleans_tmp_on_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "state.json"
            watch.save_state(path, {"a": {"seen": ["1"], "checked": "t"}})
            self.assertNotIn(b"\r\n", path.read_bytes())
            tmp_file = path.with_suffix(".json.tmp")
            with mock.patch.object(Path, "replace", side_effect=OSError("disk full")):
                with self.assertRaises(watch.WatchError) as ctx:
                    watch.save_state(path, {"a": {"seen": ["2"], "checked": "t2"}})
                self.assertEqual(ctx.exception.code, "WATCH_STATE_UNWRITABLE")
                self.assertTrue(ctx.exception.hint)
            self.assertFalse(tmp_file.exists())


class CliTests(unittest.TestCase):
    def setUp(self):
        # --library sets the module's ROOT; put it back so later tests see the real library.
        self.addCleanup(setattr, cli, "ROOT", cli.ROOT)

    def run_cli(self, *argv):
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli.main(["--library", str(HERE.parent), *argv])
        return code, out.getvalue()

    def test_watch_saves_state_and_no_save_does_not(self):
        canned = {"rel": [{"key": "v1", "title": "v1", "date": None, "url": None}]}
        listing = [{"id": "rel", "kind": "github-releases", "url": "https://github.com/o/r", "why": "w"}]
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(watch, "fetch_items", side_effect=lambda s, **kw: canned[s["id"]]):
            wl, state = Path(tmp) / "w.json", Path(tmp) / "state.json"
            wl.write_text(json.dumps({"sources": listing}), encoding="utf-8")
            code, out = self.run_cli("watch", "--list", str(wl), "--state", str(state), "--no-save")
            self.assertEqual(code, 0)
            self.assertIn("baseline recorded", out)
            self.assertFalse(state.exists())
            code, out = self.run_cli("watch", "--list", str(wl), "--state", str(state), "--json")
            self.assertEqual(json.loads(out)["state"], "saved")
            self.assertEqual(watch.load_state(state)["rel"]["seen"], ["v1"])
            canned["rel"].insert(0, {"key": "v2", "title": "v2", "date": "2026-10-13T00:00:00Z", "url": "u"})
            code, out = self.run_cli("watch", "--list", str(wl), "--state", str(state))
            self.assertIn("1 new", out)
            self.assertIn("v2  2026-10-13  u", out)
            canned["rel"].insert(0, {"key": "v3-rc1", "title": "v3-rc1", "date": None, "url": None, "prerelease": True})
            code, out = self.run_cli("watch", "--list", str(wl), "--state", str(state), "--no-save")
            self.assertIn("latest v2", out)
            self.assertIn("pre-release v3-rc1", out)

    def test_unknown_source_and_quiet_source_text(self):
        listing = [{"id": "down", "kind": "feed", "url": "https://example.test/feed", "why": "w"},
                   {"id": "quiet", "kind": "feed", "url": "https://example.test/feed2", "why": "w"}]
        rows = {"down": OSError("refused"), "quiet": [{"key": "a", "title": "A", "date": None, "url": None}]}

        def fake(s, **kw):
            got = rows[s["id"]]
            if isinstance(got, Exception):
                raise got
            return got

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(watch, "fetch_items", side_effect=fake):
            wl, state = Path(tmp) / "w.json", Path(tmp) / "state.json"
            wl.write_text(json.dumps({"sources": listing}), encoding="utf-8")
            state.write_text(json.dumps({"quiet": {"seen": ["a"], "checked": "t0"}}), encoding="utf-8")
            code, out = self.run_cli("watch", "--list", str(wl), "--state", str(state))
        self.assertEqual(code, 0)
        self.assertIn("unknown: OSError: refused", out)
        self.assertIn("nothing new; latest A", out)

    def test_unreadable_state_is_a_structured_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "s.json"
            state.write_text("{", encoding="utf-8")
            code, _ = self.run_cli("watch", "--state", str(state))
        self.assertEqual(code, 2)

    def test_unknown_only_id_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _ = self.run_cli("watch", "--state", str(Path(tmp) / "s.json"), "--only", "nope")
        self.assertEqual(code, 2)

    def test_public_docstrings(self):
        for obj in (watch.WatchError, watch.http_text, watch.load_watchlist, watch.load_state,
                    watch.save_state, watch.from_releases, watch.from_commits, watch.from_hf_list,
                    watch.from_feed, watch.from_page, watch.fetch_items, watch.parse_item_date,
                    watch.check):
            self.assertTrue(bool(obj.__doc__), obj)


class SinceWindowTests(unittest.TestCase):
    def test_parse_item_date_iso_rfc2822_and_invalid(self):
        import datetime as dt

        utc = dt.timezone.utc
        self.assertEqual(watch.parse_item_date("2026-10-13T14:19:40Z"), dt.datetime(2026, 10, 13, 14, 19, 40, tzinfo=utc))
        self.assertEqual(
            watch.parse_item_date("2026-10-10T00:20:17.000Z"),
            dt.datetime(2026, 10, 10, 0, 20, 17, tzinfo=utc),
        )
        self.assertEqual(
            watch.parse_item_date("2026-10-10T00:20:17.5Z"),
            dt.datetime(2026, 10, 10, 0, 20, 17, 500000, tzinfo=utc),
        )
        self.assertEqual(
            watch.parse_item_date("2026-10-13T16:19:40+02:00"),
            dt.datetime(2026, 10, 13, 14, 19, 40, tzinfo=utc),
        )
        self.assertEqual(
            watch.parse_item_date("2026-10-13T09:19:40-0500"),
            dt.datetime(2026, 10, 13, 14, 19, 40, tzinfo=utc),
        )
        self.assertEqual(watch.parse_item_date("2026-10-13"), dt.datetime(2026, 10, 13, 0, 0, 0, tzinfo=utc))
        self.assertEqual(
            watch.parse_item_date("Thu, 08 Oct 2026 22:01:08 GMT"),
            dt.datetime(2026, 10, 8, 22, 1, 8, tzinfo=utc),
        )
        self.assertEqual(
            watch.parse_item_date(dt.date(2026, 10, 8)),
            dt.datetime(2026, 10, 8, 0, 0, 0, tzinfo=utc),
        )
        self.assertEqual(
            watch.parse_item_date(dt.datetime(2026, 10, 8, 12, 0)),
            dt.datetime(2026, 10, 8, 12, 0, tzinfo=utc),
        )
        for bad in (None, "", "   ", "not-a-date", 12345, True):
            self.assertIsNone(watch.parse_item_date(bad), repr(bad))

    def test_invalid_since_raises_watch_since_with_hint_before_fetching(self):
        fetched = []
        for bad in ("", "   ", "yesterday", "2026-02-30", "10/10/2026", "2026-13-01", 123, True, False, []):
            with self.assertRaises(watch.WatchError, msg=repr(bad)) as ctx:
                watch.check(SOURCES, {}, fetch=lambda u: fetched.append(u) or "", since=bad)
            self.assertEqual(ctx.exception.code, "WATCH_SINCE")
            self.assertTrue(ctx.exception.hint)
        self.assertEqual(fetched, [])

    def test_stateless_since_filters_dated_items_instead_of_baselining(self):
        import datetime as dt

        sources = [
            {"id": "rel", "kind": "github-releases", "url": "https://github.com/o/r", "why": "w"},
            {"id": "atom", "kind": "feed", "url": "https://example.test/atom", "why": "w"},
            {"id": "rss", "kind": "feed", "url": "https://example.test/rss", "why": "w"},
            {"id": "hf", "kind": "huggingface", "url": "https://huggingface.co/api/models", "why": "w"},
            {"id": "pg", "kind": "page", "url": "https://example.test/page", "pattern": r"v(\d+\.\d+)", "why": "w"},
        ]
        releases = [
            {"tag_name": "v3", "published_at": "2026-10-12T00:00:00Z"},
            {"tag_name": "v2", "published_at": "2026-10-08T12:00:00Z"},
            {"tag_name": "v1", "published_at": "2026-10-01T00:00:00Z"},
        ]
        pages = {
            "https://example.test/atom": text("feed-atom.xml"),
            "https://example.test/rss": text("feed-rss.xml"),
            "https://huggingface.co/api/models": text("hf-models.json"),
            "https://example.test/page": "v1.2 and v1.1",
        }
        rep, state = watch.check(
            sources,
            {},
            github=lambda *_: releases,
            fetch=pages.__getitem__,
            now="t1",
            since="2026-10-08T12:00:00Z",
        )
        by_id = {r["id"]: r for r in rep["sources"]}
        self.assertEqual(rep["since"], "2026-10-08T12:00:00+00:00")
        self.assertTrue(all(not r["baseline"] for r in rep["sources"]))
        self.assertEqual([i["key"] for i in by_id["rel"]["new"]], ["v3", "v2"])
        self.assertEqual(len(by_id["atom"]["new"]), 3)
        # RSS fixture dates: Oct 08 22:01 GMT (keep), Oct 08 00:34 GMT (drop), Oct 07 01:02 GMT (drop)
        self.assertEqual([i["title"] for i in by_id["rss"]["new"]], ["0.10.0"])
        self.assertEqual(len(by_id["hf"]["new"]), 3)
        # Undated page items cannot match a time window on a stateless run, but state is recorded.
        self.assertEqual(by_id["pg"]["new"], [])
        self.assertEqual(state["pg"]["seen"], ["1.2", "1.1"])
        self.assertEqual(state["rel"]["seen"], ["v3", "v2", "v1"])
        self.assertEqual(rep["new_total"], 9)

        # YYYY-MM-DD string and date/datetime objects are accepted too.
        rep_date, _ = watch.check(
            sources[:1], {}, github=lambda *_: releases, now="t1", since="2026-10-12"
        )
        self.assertEqual([i["key"] for i in rep_date["sources"][0]["new"]], ["v3"])
        rep_dt, _ = watch.check(
            sources[:1], {}, github=lambda *_: releases, now="t1",
            since=dt.datetime(2026, 10, 12, 0, 0, tzinfo=dt.timezone.utc),
        )
        self.assertEqual([i["key"] for i in rep_dt["sources"][0]["new"]], ["v3"])

    def test_stateful_since_intersects_unseen_and_keeps_unseen_page_items(self):
        sources = [
            {"id": "rel", "kind": "github-releases", "url": "https://github.com/o/r", "why": "w"},
            {"id": "pg", "kind": "page", "url": "https://example.test/page", "pattern": r"v(\d+\.\d+)", "why": "w"},
        ]
        prior = {
            "rel": {"seen": ["v3"], "checked": "t0"},
            "pg": {"seen": ["1.0"], "checked": "t0"},
        }
        releases = [
            {"tag_name": "v4", "published_at": "2026-10-13T00:00:00Z"},  # unseen & recent -> keep
            {"tag_name": "v3", "published_at": "2026-10-12T00:00:00Z"},  # seen & recent -> drop
            {"tag_name": "v1", "published_at": "2026-10-01T00:00:00Z"},  # unseen & old -> drop
        ]
        rep_seq, state_seq = watch.check(
            sources,
            prior,
            github=lambda *_: releases,
            fetch=lambda _u: "v2.0 and v1.0",
            now="t1",
            since="2026-10-10",
            workers=1,
        )
        rep_par, state_par = watch.check(
            sources,
            prior,
            github=lambda *_: releases,
            fetch=lambda _u: "v2.0 and v1.0",
            now="t1",
            since="2026-10-10",
            workers=2,
        )
        self.assertEqual(rep_par, rep_seq)
        self.assertEqual(state_par, state_seq)
        self.assertEqual([i["key"] for i in rep_seq["sources"][0]["new"]], ["v4"])
        self.assertEqual([i["key"] for i in rep_seq["sources"][1]["new"]], ["2.0"])
        self.assertEqual(rep_seq["new_total"], 2)
        self.assertEqual(state_seq["rel"]["seen"], ["v4", "v1", "v3"])

    def test_since_none_preserves_baseline_and_report_keys(self):
        rep, _ = watch.check(
            SOURCES[:1], {}, github=lambda *_: [{"tag_name": "v1", "published_at": "2026-10-13T00:00:00Z"}],
            now="t1", since=None,
        )
        self.assertTrue(rep["sources"][0]["baseline"])
        self.assertEqual(rep["sources"][0]["new"], [])
        self.assertNotIn("since", rep)


class ConcurrencyTests(unittest.TestCase):
    def test_invalid_workers_are_rejected(self):
        for bad in (0, -1, -5, True, False, 1.5, "4"):
            with self.assertRaises(watch.WatchError) as ctx:
                watch.check([], {}, workers=bad)
            self.assertEqual(ctx.exception.code, "WATCH_BAD_WORKERS")
            self.assertTrue(ctx.exception.hint)

    def test_default_workers_sequential_with_seams_and_bounded_live(self):
        sources = [
            {"id": f"s{i}", "kind": "feed", "url": f"https://example.test/feed{i}", "why": "w"}
            for i in range(6)
        ]
        rss = text("feed-rss.xml")
        main_tid = threading.get_ident()
        seam_tids = []

        def seam_fetch(url):
            seam_tids.append(threading.get_ident())
            return rss

        rep, _ = watch.check(sources, {}, fetch=seam_fetch, now="t1")
        self.assertEqual(len(rep["sources"]), 6)
        self.assertTrue(all(tid == main_tid for tid in seam_tids))

        # Live path (github=None, fetch=None) defaults to min(4, max(1, len(selected))).
        lock = threading.Lock()
        active = 0
        peak_active = 0
        barrier = threading.Barrier(4, timeout=2.0)
        call_count = 0

        def live_http(url, *, allow_http=False, max_bytes=None):
            nonlocal active, peak_active, call_count
            with lock:
                idx = call_count
                call_count += 1
                active += 1
                if active > peak_active:
                    peak_active = active
            try:
                if idx < 4:
                    barrier.wait()
                return rss
            finally:
                with lock:
                    active -= 1

        with mock.patch.object(watch, "http_text", side_effect=live_http):
            rep_live, state_live = watch.check(sources, {}, now="t1")
        self.assertEqual([r["id"] for r in rep_live["sources"]], [f"s{i}" for i in range(6)])
        self.assertEqual(peak_active, 4)
        self.assertEqual(len(state_live), 6)

    def test_parallel_workers_preserve_order_and_isolate_failures(self):
        sources = [
            {"id": "s0_gh", "kind": "github-releases", "url": "https://github.com/o/r0", "why": "w"},
            {"id": "s1_ok", "kind": "feed", "url": "https://example.test/f1", "why": "w"},
            {"id": "s2_err_http", "kind": "feed", "url": "https://example.test/f2", "why": "w"},
            {"id": "s3_err_os", "kind": "page", "url": "https://example.test/p3", "pattern": r"v(\d+)", "why": "w"},
            {"id": "s4_bad_url", "kind": "feed", "url": "http://example.test/insecure", "why": "w"},
            {"id": "s5_late", "kind": "feed", "url": "https://example.test/f5", "why": "w"},
        ]
        prior = {
            "s1_ok": {"seen": ["https://pypi.org/project/nemo-relay/0.10.0/"], "checked": "t0"},
            "s2_err_http": {"seen": ["old-key"], "checked": "t0"},
            "s3_err_os": {"seen": ["1"], "checked": "t0"},
        }
        prior_snapshot = json.loads(json.dumps(prior))
        rss = text("feed-rss.xml")
        barrier = threading.Barrier(4, timeout=2.0)
        late_done = threading.Event()
        worker_tids = set()
        lock = threading.Lock()

        def gh_seam(path, *fields):
            with lock:
                worker_tids.add(threading.get_ident())
            barrier.wait()
            # Force s0_gh to finish after s5_late to verify index-order merging.
            late_done.wait(timeout=2.0)
            return [{"tag_name": "v2.0", "published_at": "2026-10-13T00:00:00Z"}]

        def fetch_seam(url):
            with lock:
                worker_tids.add(threading.get_ident())
            if url.endswith("/f1"):
                barrier.wait()
                return rss
            if url.endswith("/f2"):
                barrier.wait()
                raise http.client.IncompleteRead(b"part", 5)
            if url.endswith("/p3"):
                barrier.wait()
                raise OSError("connection reset")
            if url.endswith("/f5"):
                try:
                    return rss
                finally:
                    late_done.set()
            raise AssertionError(f"unexpected url {url}")

        rep_seq, state_seq = watch.check(
            sources,
            prior,
            github=lambda *_: [{"tag_name": "v2.0", "published_at": "2026-10-13T00:00:00Z"}],
            fetch=lambda u: (
                rss if u.endswith(("/f1", "/f5"))
                else (_ for _ in ()).throw(
                    http.client.IncompleteRead(b"part", 5) if u.endswith("/f2") else OSError("connection reset")
                )
            ),
            now="t1",
            workers=1,
        )
        rep_par, state_par = watch.check(
            sources,
            prior,
            github=gh_seam,
            fetch=fetch_seam,
            now="t1",
            workers=4,
        )

        self.assertGreaterEqual(len(worker_tids), 2)
        self.assertNotIn(threading.get_ident(), worker_tids)
        self.assertEqual(rep_par, rep_seq)
        self.assertEqual(state_par, state_seq)
        self.assertEqual(prior, prior_snapshot)
        self.assertEqual([r["id"] for r in rep_par["sources"]], [s["id"] for s in sources])
        self.assertEqual(rep_par["unknown"], ["s2_err_http", "s3_err_os", "s4_bad_url"])
        self.assertEqual(state_par["s2_err_http"], prior["s2_err_http"])
        self.assertEqual(state_par["s3_err_os"], prior["s3_err_os"])
        self.assertNotIn("s4_bad_url", state_par)
        self.assertEqual(state_par["s0_gh"]["seen"], ["v2.0"])
        self.assertEqual(rep_par["new_total"], 2)


if __name__ == "__main__":
    unittest.main()
