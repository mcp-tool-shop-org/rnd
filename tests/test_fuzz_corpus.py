"""Deterministic cross-platform corpus tests for fuzz/fuzz_rnd.py."""

from __future__ import annotations

import random
import unittest
from unittest import mock

import fuzz.fuzz_rnd as fuzz_rnd
from fuzz.fuzz_rnd import TestOneInput

_CORPUS: tuple[bytes, ...] = (
    b"",
    b"plain text without frontmatter",
    b"\xef\xbb\xbf---\ntitle: Hello\n---\nBody\n",
    b"---\n---\n",
    b"---\ntitle: 'unclosed\n---\n",
    b'---\ntags: ["a", "b", unquoted]\n---\n',
    b'---\na: ["x" extra]\n---\n',
    b"---\nkey:\n  nested: value\n  list:\n    - one\n    - k: v\n---\n",
    b"---\nblock: |\n  line 1\n\tbad-tab\n---\n",
    b"---\nblock: |+\n  line 1\n\n---\n",
    b"---\nblock: >-\n  folded line\n\n  para 2\n---\n",
    b"## Sources\n- [primary] [docs](https://example.com) - title\n## Claims\n- [verified] [c-12345678] claim 84.2%<!-- rnd:experiments/demo/results.json#acc:.1% --> (via: docs) (supersedes: c-aaaaaaaa)\n",
    b"```python\n## Claims\n- [wrong] fake\n```\n84.2%<!-- rnd:experiments/demo/results.json#acc:.1% -->\n",
    b"experiments/demo/results.json#nested.key:.2f",
    b"bad/path#x:d",
    b"https://github.com/NVIDIA/NeMo-Relay",
    b"https://huggingface.co/meta-llama/Llama-3",
    b"https://pypi.org/project/mcptoolshop-rnd/",
    b"https://www.npmjs.com/package/@mcptoolshop/site-theme",
    b"http://127.0.0.1:8080/admin",
    b"https://[::ffff:127.0.0.1]/",
    b"https://user:pass@example.com:99999/",
    b"https://example.com/\x00evil",
    b"1.4.0.0.0",
    b"1.2.3",
    b"1.2.3.4.5.6",
    b"cuda graphs",
    b". + #",
    b'"""""AND OR NOT NEAR',
    b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><link rel="alternate" href="https://example.com"/><id>1</id><title>t</title></entry></feed>',
    b"<rss><channel><item><title>x</title><link>https://example.com</link></item></channel></rss>",
    b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><rss/>',
    b'{"license": {"spdx_id": "MIT"}, "archived": true, "pushed_at": 123}',
    b'{"cardData": {"license": "other", "license_name": "custom"}, "tags": ["license:mit"], "gated": "manual"}',
    b'{"info": {"version": "1.0", "classifiers": ["License :: MIT"], "license": "   "}, "releases": {"1.0": [{"upload_time_iso_8601": "2026-01-01T00:00:00Z"}]}}',
    b'{"dist-tags": {"latest": "1.0"}, "license": {"type": "MIT"}, "time": {"1.0": "2026-01-01T00:00:00Z"}}',
    b'[{"id": "org/model", "lastModified": "2026-01-01"}]',
    b'[{"tag_name": "v1.0", "published_at": "2026-01-01"}]',
    b'[{"sha": "0123456789abcdef", "commit": {"message": "msg\\nbody", "committer": {"date": "2026-01-01"}}}]',
    b'{"schema": "rnd-datapack/v1", "name": "fuzz-pack", "title": "t", "description": "d", "version": "1", "created": "2026-10-07", "licences": [{"applies_to": "data/*.json", "licence": "MIT"}], "generators": [], "host": {"kind": "none"}, "files": [{"path": "../escape.json", "bytes": 1, "sha256": "' + b"0" * 64 + b'"}], "totals": {"files": 1, "bytes": 1}, "manifest_sha256": "' + b"0" * 64 + b'"}',
    b"\xff\xfe\xfd\x00\x01\x02",
    b"\xff\xfe\xfd\x00\x01\x04",
)


class FuzzCorpusTests(unittest.TestCase):
    def test_seed_corpus_has_zero_unhandled_exceptions(self):
        for payload in _CORPUS:
            TestOneInput(payload)

    def test_structured_seeds_reach_parsers_intact(self):
        seen_raw: list[str] = []
        seen_decoded: list[object] = []
        seen_allow_http: set[object] = set()
        seen_raw_fts: set[object] = set()
        seen_exact: set[object] = set()
        seen_bump_levels: set[object] = set()
        seen_hashed: set[object] = set()

        orig_md = fuzz_rnd._exercise_markdown_and_numbers
        orig_pr = fuzz_rnd._exercise_probe_and_release
        orig_sw = fuzz_rnd._exercise_search_and_watch
        orig_dp = fuzz_rnd._exercise_datapack

        def capture_md(raw_text: str) -> None:
            seen_raw.append(raw_text)
            orig_md(raw_text)

        def capture_pr(raw_text: str, decoded: object, **kwargs: object) -> None:
            seen_decoded.append(decoded)
            seen_allow_http.add(kwargs.get("allow_http"))
            seen_bump_levels.add(kwargs.get("bump_level"))
            orig_pr(raw_text, decoded, **kwargs)  # type: ignore[arg-type]

        def capture_sw(raw_text: str, decoded: object, **kwargs: object) -> None:
            seen_raw_fts.add(kwargs.get("raw_fts"))
            seen_exact.add(kwargs.get("exact"))
            orig_sw(raw_text, decoded, **kwargs)  # type: ignore[arg-type]

        def capture_dp(raw_text: str, decoded: object, **kwargs: object) -> None:
            seen_hashed.add(kwargs.get("hashed"))
            orig_dp(raw_text, decoded, **kwargs)  # type: ignore[arg-type]

        with (
            mock.patch.object(fuzz_rnd, "_exercise_markdown_and_numbers", side_effect=capture_md),
            mock.patch.object(fuzz_rnd, "_exercise_probe_and_release", side_effect=capture_pr),
            mock.patch.object(fuzz_rnd, "_exercise_search_and_watch", side_effect=capture_sw),
            mock.patch.object(fuzz_rnd, "_exercise_datapack", side_effect=capture_dp),
        ):
            for payload in _CORPUS:
                TestOneInput(payload)

        valid_json = [d for d in seen_decoded if isinstance(d, (dict, list))]
        self.assertEqual(len(valid_json), 8, f"expected 8 valid JSON seeds, got {len(valid_json)}")
        datapack_seeds = [
            d for d in valid_json
            if isinstance(d, dict) and d.get("schema") == "rnd-datapack/v1"
        ]
        self.assertEqual(len(datapack_seeds), 1)
        self.assertEqual(datapack_seeds[0]["files"][0]["path"], "../escape.json")

        self.assertTrue(
            any("\ufffd" in r for r in seen_raw),
            "expected at least one invalid-UTF-8 seed decoded with errors='replace'",
        )
        self.assertEqual(seen_allow_http, {False, True})
        self.assertEqual(seen_raw_fts, {False, True})
        self.assertEqual(seen_exact, {False, True})
        self.assertEqual(seen_hashed, {False, True})
        self.assertEqual(seen_bump_levels, set(fuzz_rnd._BUMP_LEVELS))

        valid_urls = [r for r in seen_raw if r.startswith(("http://", "https://"))]
        self.assertEqual(len(valid_urls), 8, f"expected 8 intact URL seeds, got {len(valid_urls)}")

        valid_frontmatter = [r for r in seen_raw if r.startswith(("---", "\ufeff---"))]
        self.assertEqual(len(valid_frontmatter), 9, f"expected 9 intact frontmatter seeds, got {len(valid_frontmatter)}")

        valid_feeds = [r for r in seen_raw if r.startswith(("<feed ", "<rss>"))]
        self.assertEqual(len(valid_feeds), 2, f"expected 2 intact feed XML seeds, got {len(valid_feeds)}")

        for ver in ("1.4.0.0.0", "1.2.3", "1.2.3.4.5.6"):
            self.assertIn(ver, seen_raw)

        self.assertEqual(
            [r for r in seen_raw if r.startswith("<!DOCTYPE ")],
            ['<!DOCTYPE foo [<!ENTITY xxe "boom">]><rss/>'],
        )

    def test_oversized_payload_returns_cleanly(self):
        with (
            mock.patch.object(fuzz_rnd, "_exercise_markdown_and_numbers") as md,
            mock.patch.object(fuzz_rnd, "_exercise_probe_and_release") as pr,
            mock.patch.object(fuzz_rnd, "_exercise_search_and_watch") as sw,
            mock.patch.object(fuzz_rnd, "_exercise_datapack") as dp,
        ):
            TestOneInput(b"a" * (fuzz_rnd._MAX_INPUT_BYTES + 1))
        md.assert_not_called()
        pr.assert_not_called()
        sw.assert_not_called()
        dp.assert_not_called()

    def test_deterministic_mutated_corpus(self):
        rng = random.Random(20261208)
        for _ in range(500):
            base = bytearray(rng.choice(_CORPUS))
            for _ in range(rng.randint(1, 6)):
                op = rng.randint(0, 2)
                if op == 0 and base:
                    del base[rng.randrange(len(base))]
                elif op == 1:
                    pos = rng.randrange(len(base) + 1)
                    base.insert(pos, rng.randrange(256))
                elif base:
                    base[rng.randrange(len(base))] = rng.randrange(256)
            TestOneInput(bytes(base))


if __name__ == "__main__":
    unittest.main()
