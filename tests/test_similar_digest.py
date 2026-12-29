"""Tests for rnd 1.3 Part B: `rnd similar` and `rnd digest` (read-only commands and claims_fts)."""

import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import model

from .test_cli import CliBase
from .test_rnd import ENTRY, write


class SimilarCommandTests(CliBase):
    def _git(self, *args):
        return subprocess.run(
            ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.com", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        )

    def _seed_claims_library(self):
        id_s0 = model.make_claim_id("2026-01-02-sample", "Graphs replay with one call.")
        id_s1 = model.make_claim_id("2026-01-02-sample", "It helps decode more than diffusion.")
        write(
            self.root,
            "entries/2026/2026-01-05-newer-link.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-05-newer-link")
            .replace(
                "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                f"- [verified] [c-rep00001] CUDA graphs replay kernel launches in one call. "
                f"(via: bench, 2026-01-05) (supersedes: {id_s0})",
            )
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                f"- [verified] [c-con00002] Diffusion and decode benefit equally from graphs. "
                f"(via: bench, 2026-01-05) (contradicts: {id_s1})",
            )
            .replace("date: 2026-01-02", "date: 2026-01-05"),
        )
        self.assertEqual(self.run_cli("reconcile", "2026-01-05-newer-link")[0], 0)

        # Unlinked [disputed] claim so Review #324 B5 prints "! contradicted by unlinked".
        write(
            self.root,
            "entries/2026/2026-01-06-disputed-src.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-06-disputed-src")
            .replace("2026-01-02", "2026-01-06")
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [disputed] [c-srcdis1] Disputedsource gainz diverge across decode batch sizes.",
            ),
        )

        # Three entries on the same date whose entry ids sort REVERSE of their true BM25 rank
        # (a-low < b-mid < c-top lexicographically), proving ranking is genuinely BM25 descending (-bm25).
        rank_specs = [
            ("2026-01-04-a-low", "nvgraphlaunch lowers jitter slightly when queue depth stays short."),
            ("2026-01-04-b-mid", "nvgraphlaunch streamcapture lowers jitter across short queues."),
            ("2026-01-04-c-top", "nvgraphlaunch streamcapture warmupbatch tilekernel lowers jitter cleanly."),
        ]
        for eid, claim_text in rank_specs:
            write(
                self.root,
                f"entries/2026/{eid}.md",
                ENTRY.replace("2026-01-02-sample", eid)
                .replace("date: 2026-01-02", "date: 2026-01-04")
                .replace("- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)\n", "")
                .replace("- [unverified] It helps decode more than diffusion.", f"- [unverified] {claim_text}"),
            )
        return id_s0, id_s1

    def test_similar_ranks_other_entries_shows_superseded_disputed_clauses_and_never_writes(self):
        id_s0, id_s1 = self._seed_claims_library()
        draft = write(
            self.root,
            "entries/2026/2026-01-20-draft.md",
            "---\n"
            "id: 2026-01-20-draft\n"
            "title: Draft CUDA graph notes\n"
            "date: 2026-01-20\n"
            "kind: finding\n"
            "relevance: reference\n"
            "fields: [gpu-computing]\n"
            "---\n\n"
            "## Claims\n\n"
            "- [unverified] nvgraphlaunch streamcapture warmupbatch tilekernel replay.\n"
            "- [unverified] Replay kernel launches with CUDA graphs in one call.\n"
            "- [unverified] It helps decode more than diffusion.\n"
            "- [unverified] Disputedsource gainz diverge across decode batches.\n",
        )
        # Note: draft intentionally has no `## Sources` (check warning), and no `rnd.db` exists yet.
        db_file = self.root / "rnd.db"
        self.assertFalse(db_file.exists())

        code, out, err = self.run_cli("similar", "2026-01-20-draft", "--limit", "3")
        self.assertEqual(code, 0, err)
        self.assertFalse(db_file.exists(), "similar must never write rnd.db")
        self.assertIn(id_s0, out)
        self.assertIn("! replaced by c-rep00001 (2026-01-05-newer-link)", out)
        self.assertIn(id_s1, out)
        self.assertIn("! contradicted by c-con00002 (2026-01-05-newer-link)", out)
        self.assertIn("! contradicted by unlinked", out)
        self.assertIn("for example, for the top hit above", out)
        self.assertIn("(supersedes:", out)
        self.assertIn("(contradicts:", out)
        self.assertIn("(supports:", out)
        self.assertIn("rnd reconcile 2026-01-20-draft", out)

        code_j, out_j, err_j = self.run_cli("similar", "2026-01-20-draft", "--limit", "3", "--json")
        self.assertEqual(code_j, 0, err_j)
        rep = json.loads(out_j)
        self.assertEqual(rep["reconcile_command"], "rnd reconcile 2026-01-20-draft")
        for c in rep["claims"]:
            self.assertTrue(all(h["entry_id"] != "2026-01-20-draft" for h in c["hits"]))
            self.assertTrue(all(h["entry_id"] != "tool-x" for h in c["hits"]))

        # Item 5: explicitly assert ranked order and strictly decreasing positive scores on >= 3 hits.
        rank_hits = rep["claims"][0]["hits"]
        self.assertEqual(
            [h["entry_id"] for h in rank_hits],
            ["2026-01-04-c-top", "2026-01-04-b-mid", "2026-01-04-a-low"],
        )
        scores = [h["score"] for h in rank_hits]
        self.assertGreater(scores[0], scores[1])
        self.assertGreater(scores[1], scores[2])
        self.assertGreater(scores[2], 0.0)
        self.assertLess(out.index("2026-01-04-c-top"), out.index("2026-01-04-b-mid"))
        self.assertLess(out.index("2026-01-04-b-mid"), out.index("2026-01-04-a-low"))

        # Initialize git + build rnd.db and prove Item 11: `?mode=ro` index path is used and refs/HEAD/files stay identical.
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "seed")
        self.assertEqual(self.run_cli("build")[0], 0)
        self.assertTrue(db_file.is_file())
        db_before = db_file.read_bytes()
        draft_before = draft.read_bytes()
        head_bytes_before = (self.root / ".git" / "HEAD").read_bytes()
        rev_head_before = self._git("rev-parse", "HEAD").stdout
        refs_before = self._git("for-each-ref", "--format=%(refname) %(objectname)").stdout
        index_before = (self.root / ".git" / "index").read_bytes()

        with mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", wraps=sqlite3.connect) as connect_spy:
            code, json_out, err = self.run_cli("similar", str(draft), "--limit", "3", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(connect_spy.call_count, 1)
        conn_args, conn_kwargs = connect_spy.call_args
        self.assertIn("?mode=ro", str(conn_args[0]))
        self.assertTrue(conn_kwargs.get("uri"))
        self.assertNotIn(":memory:", str(conn_args[0]))

        parsed = json.loads(json_out)
        self.assertEqual(
            [h["entry_id"] for h in parsed["claims"][0]["hits"]],
            ["2026-01-04-c-top", "2026-01-04-b-mid", "2026-01-04-a-low"],
        )
        self.assertEqual(db_file.read_bytes(), db_before)
        self.assertEqual(draft.read_bytes(), draft_before)
        self.assertEqual((self.root / ".git" / "HEAD").read_bytes(), head_bytes_before)
        self.assertEqual(self._git("rev-parse", "HEAD").stdout, rev_head_before)
        self.assertEqual(self._git("for-each-ref", "--format=%(refname) %(objectname)").stdout, refs_before)
        self.assertEqual((self.root / ".git" / "index").read_bytes(), index_before)

        # Unassigned claim hit reports `entry#ord`, and stale/corrupt rnd.db falls back to memory without writing.
        other_p = self.root / "entries/2026/2026-01-03-other.md"
        other_p.write_text(
            other_p.read_text(encoding="utf-8").replace(
                "## Sources",
                "- [unverified] Unique unassigned token xylophonebench.\n\n## Sources",
            ),
            encoding="utf-8",
        )
        db_file.write_bytes(b"corrupt")
        corrupt_before = db_file.read_bytes()
        q_unassigned = write(
            self.root,
            "entries/2026/2026-01-21-xylo.md",
            "---\nid: 2026-01-21-xylo\ntitle: X\ndate: 2026-01-21\nkind: finding\nrelevance: reference\n"
            "fields: [gpu-computing]\n---\n\n## Claims\n\n- [unverified] xylophonebench.\n",
        )
        code, out, err = self.run_cli("similar", "2026-01-21-xylo")
        self.assertEqual(code, 0, err)
        self.assertIn("2026-01-03-other#2", out)
        self.assertEqual(db_file.read_bytes(), corrupt_before)
        # Handle on corrupt db_file must be closed so overwriting/unlinking succeeds immediately on Windows.
        db_file.unlink()
        q_unassigned.unlink()

        # Hash/percent/space in db_path must be percent-encoded in SQLite URI and never leak handles.
        special_dir = self.root / "db #1% dir"
        special_db = special_dir / "rnd #1%.db"
        self.assertEqual(self.run_cli("--db", str(special_db), "build")[0], 0)
        code, out_sp, err_sp = self.run_cli("--db", str(special_db), "similar", str(draft), "--limit", "3", "--json")
        self.assertEqual(code, 0, err_sp)
        self.assertFalse((special_dir / "rnd ").exists())
        self.assertEqual(
            [h["entry_id"] for h in json.loads(out_sp)["claims"][0]["hits"]],
            ["2026-01-04-c-top", "2026-01-04-b-mid", "2026-01-04-a-low"],
        )

    def test_similar_includes_later_dated_entries_and_matches_unicode_words(self):
        # Item 6: no "older" in --help or output; later-dated entries are included as "claims in other entries".
        from mcptoolshop_rnd import cli as rnd_cli
        parser = rnd_cli.build_parser()
        sub_actions = [a for a in parser._actions if getattr(a, "choices", None) and "similar" in a.choices]
        sim_parser = sub_actions[0].choices["similar"]
        self.assertNotIn("older", sim_parser.format_help().lower())
        self.assertIn("claims in other entries", sim_parser.description.lower())
        similar_line = next(ln for ln in parser.format_help().splitlines() if ln.lstrip().startswith("similar "))
        self.assertNotIn("older", similar_line.lower())

        early = write(
            self.root,
            "entries/2026/2026-01-10-early.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-10-early")
            .replace("2026-01-02", "2026-01-10")
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [unverified] Tensorcoregraph latermatch survives batching.",
            ),
        )
        write(
            self.root,
            "entries/2026/2026-02-15-later.md",
            ENTRY.replace("2026-01-02-sample", "2026-02-15-later")
            .replace("2026-01-02", "2026-02-15")
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [unverified] Tensorcoregraph latermatch also holds on February hardware.",
            ),
        )
        code, out, err = self.run_cli("similar", early.stem)
        self.assertEqual(code, 0, err)
        self.assertIn("2026-02-15-later", out)
        self.assertNotIn("older", out.lower())

        # Item 8: accented Latin words (naïve résumé) and CJK tokens (音声合成) are kept whole.
        write(
            self.root,
            "entries/2026/2026-01-12-accented.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-12-accented")
            .replace("date: 2026-01-02", "date: 2026-01-12")
            .replace("- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)\n", "")
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [unverified] Diacritics in naïve résumé survive FTS indexing cleanly.",
            ),
        )
        write(
            self.root,
            "entries/2026/2026-01-12-cjk.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-12-cjk")
            .replace("date: 2026-01-02", "date: 2026-01-12")
            .replace("- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)\n", "")
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [unverified] Streaming 音声合成 lowers first-packet latency.",
            ),
        )
        probe_uni = write(
            self.root,
            "entries/2026/2026-01-25-unicode-query.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-25-unicode-query")
            .replace("date: 2026-01-02", "date: 2026-01-25")
            .replace(
                "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                "- [unverified] naïve résumé",
            )
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [unverified] 音声合成",
            ),
        )
        code, json_out, err = self.run_cli("similar", probe_uni.stem, "--json")
        self.assertEqual(code, 0, err)
        uni_rep = json.loads(json_out)
        self.assertEqual(uni_rep["claims"][0]["query"], '"naïve" OR "résumé"')
        self.assertEqual(uni_rep["claims"][0]["hits"][0]["entry_id"], "2026-01-12-accented")
        self.assertEqual(uni_rep["claims"][1]["query"], '"音声合成"')
        self.assertEqual(uni_rep["claims"][1]["hits"][0]["entry_id"], "2026-01-12-cjk")

    def test_similar_handles_external_draft_empty_claims_and_errors(self):
        # Empty claims, stopword-only fallback query, and standalone file outside entries/.
        ext = self.root / "draft-outside.md"
        ext.write_text(
            "---\nid: draft-outside\ntitle: External\ndate: 2026-01-22\nkind: finding\nrelevance: reference\n"
            "fields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [unverified] is it on?\n"
            "- [unverified] ?\n",
            encoding="utf-8",
        )
        code, out, err = self.run_cli("similar", str(ext))
        self.assertEqual(code, 0, err)
        self.assertIn("draft-outside", out)

        empty_entry = write(
            self.root,
            "entries/2026/2026-01-22-empty.md",
            "---\nid: 2026-01-22-empty\ntitle: Empty\ndate: 2026-01-22\nkind: finding\nrelevance: reference\n"
            "fields: [gpu-computing]\n---\n\n## Summary\n\nNothing.\n",
        )
        code, out, err = self.run_cli("similar", "2026-01-22-empty")
        self.assertEqual(code, 0, err)
        self.assertIn("no claims in this entry", out)
        empty_entry.unlink()

        # Error cases: NOT_FOUND (exit 2), --limit 0 (USAGE, exit 2), UNREADABLE (exit 1).
        code, _, err = self.run_cli("similar", "missing-entry")
        self.assertEqual(code, 2)
        self.assertIn("NOT_FOUND", err)

        code, _, err = self.run_cli("similar", "2026-01-02-sample", "--limit", "0")
        self.assertEqual(code, 2)
        self.assertIn("USAGE", err)

        bad_in_entries = write(self.root, "entries/2026/2026-01-23-broken.md", "---\nunclosed: frontmatter\n")
        code, _, err = self.run_cli("similar", str(bad_in_entries))
        self.assertEqual(code, 1)
        self.assertIn("UNREADABLE", err)
        bad_in_entries.unlink()

        ext.write_text("---\nbroken\n", encoding="utf-8")
        code, _, err = self.run_cli("similar", str(ext))
        self.assertEqual(code, 1)
        self.assertIn("UNREADABLE", err)

    def test_similar_corrupt_fts_with_valid_fingerprint_degrades_to_memory(self):
        self.assertEqual(self.run_cli("build")[0], 0)
        db_file = self.root / "rnd.db"
        # Case 1: FTS5 shadow data deleted while meta.fingerprint remains valid.
        con = sqlite3.connect(db_file)
        con.execute("DELETE FROM claims_fts_data")
        con.commit()
        con.close()
        corrupt_before = db_file.read_bytes()
        code, out, err = self.run_cli("similar", "2026-01-03-other")
        self.assertEqual(code, 0, err)
        self.assertIn("2026-01-02-sample", out)
        self.assertEqual(db_file.read_bytes(), corrupt_before)

        # Case 2: Valid open DB raises DatabaseError mid-query -> falls back cleanly to :memory:.
        self.assertEqual(self.run_cli("build")[0], 0)
        from mcptoolshop_rnd import similar
        orig_query = similar._query_similar
        calls = 0

        def fail_disk_query(q_con, *args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise sqlite3.DatabaseError("corrupt FTS leaf")
            return orig_query(q_con, *args, **kwargs)

        with mock.patch.object(similar, "_query_similar", side_effect=fail_disk_query):
            code, out, err = self.run_cli("similar", "2026-01-03-other")
        self.assertEqual(code, 0, err)
        self.assertEqual(calls, 2)
        self.assertIn("2026-01-02-sample", out)

    def test_similar_text_claim_state_and_field_filters_without_and_with_db(self):
        from mcptoolshop_rnd import similar

        id_s0, _ = self._seed_claims_library()
        # Add an audio-field entry with mixed claim states
        write(
            self.root,
            "entries/2026/2026-01-12-audio.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-12-audio")
            .replace("date: 2026-01-02", "date: 2026-01-12")
            .replace("fields: [gpu-computing, systems-performance]", "fields: [audio]")
            .replace(
                "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                "- [verified] [c-aud00001] CUDA graphs cut launch jitter in streaming audio. (via: bench, 2026-01-12)",
            )
            .replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [wrong] [c-aud00002] CUDA graphs never help audio decode latency. (via: audit, 2026-01-12)",
            ),
        )
        # Add a multi-claim entry to test --claim selectors
        write(
            self.root,
            "entries/2026/2026-01-18-multi.md",
            "---\nid: 2026-01-18-multi\ntitle: Multi claim\ndate: 2026-01-18\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [verified] [c-mul00001] Streaming audio jitter drops with CUDA graphs. (via: bench, 2026-01-18)\n"
            "- [unverified] Unrelated memory bandwidth bottleneck claim.\n",
        )

        # 1. Without rnd.db (in-memory FTS5 including entry_fields): --text, --state, --field
        db_file = self.root / "rnd.db"
        self.assertFalse(db_file.exists())
        code, out, err = self.run_cli("similar", "--text", "CUDA graphs launch jitter audio", "--field", "audio")
        self.assertEqual(code, 0, err)
        self.assertFalse(db_file.exists(), "similar --text must never write rnd.db")
        self.assertIn("Ad-hoc claim query", out)
        self.assertIn("2026-01-12-audio", out)
        self.assertNotIn("2026-01-02-sample", out)

        code, out_j, err = self.run_cli(
            "similar", "--text", "CUDA graphs launch audio", "--state", "wrong", "--field", "audio", "--json",
        )
        self.assertEqual(code, 0, err)
        rep = json.loads(out_j)
        self.assertIsNone(rep["entry"])
        self.assertEqual(rep["text"], "CUDA graphs launch audio")
        self.assertEqual(rep["reconcile_command"], "rnd reconcile <entry>")
        self.assertEqual([h["id"] for h in rep["claims"][0]["hits"]], ["c-aud00002"])

        # Empty text query returning no hits renders cleanly in --text mode
        code, out_empty, err = self.run_cli("similar", "--text", "?", "--json")
        self.assertEqual(code, 0, err)
        self.assertIn("no matching claims", similar.render_similar(json.loads(out_empty)))

        # 2. Build rnd.db and verify identical results via ?mode=ro + repeatable --state / --field
        self.assertEqual(self.run_cli("build")[0], 0)
        db_before = db_file.read_bytes()
        code, out_db, err = self.run_cli(
            "similar", "--text", "CUDA graphs launch audio",
            "--state", "verified", "--state", "wrong",
            "--field", "audio", "--field", "gpu-computing", "--json",
        )
        self.assertEqual(code, 0, err)
        self.assertEqual(db_file.read_bytes(), db_before)
        hit_ids = {h["id"] for h in json.loads(out_db)["claims"][0]["hits"]}
        self.assertIn("c-aud00001", hit_ids)
        self.assertIn("c-aud00002", hit_ids)

        # 3. --claim selector by id, ordinal, #ord, entry#ord, and provisional id
        for sel in ("c-mul00001", "0", "#0", "2026-01-18-multi#0"):
            code, out_c, err = self.run_cli("similar", "2026-01-18-multi", "--claim", sel, "--json")
            self.assertEqual(code, 0, (sel, err))
            c_rep = json.loads(out_c)
            self.assertEqual(len(c_rep["claims"]), 1, sel)
            self.assertEqual(c_rep["claims"][0]["ord"], 0, sel)
            self.assertEqual(c_rep["claims"][0]["id"], "c-mul00001", sel)

        prov_1 = model.make_claim_id("2026-01-18-multi", "Unrelated memory bandwidth bottleneck claim.")
        code, out_p, err = self.run_cli("similar", "2026-01-18-multi", "--claim", prov_1, "--json")
        self.assertEqual(code, 0, err)
        p_rep = json.loads(out_p)
        self.assertEqual([c["ord"] for c in p_rep["claims"]], [1])

        # Positional compatibility + string state/field filters
        pos_rep = similar.find_similar(self.root, "2026-01-18-multi", 2, db_file)
        self.assertEqual(pos_rep["limit"], 2)
        str_rep = similar.find_similar(self.root, text="CUDA graphs launch audio", states="wrong", fields="audio")
        self.assertEqual([h["id"] for h in str_rep["claims"][0]["hits"]], ["c-aud00002"])
        self.assertEqual(id_s0[:2], "c-")

        # 4. Usage and error cases
        for bad_args in (
            ("similar",),
            ("similar", "2026-01-18-multi", "--text", "both"),
            ("similar", "--text", "abc", "--claim", "0"),
            ("similar", "--text", "   "),
            ("similar", "2026-01-18-multi", "--claim", ""),
            ("similar", "2026-01-18-multi", "--claim", "99"),
            ("similar", "2026-01-18-multi", "--claim", "c-doesnotexist"),
        ):
            code, _, err = self.run_cli(*bad_args)
            self.assertEqual(code, 2, bad_args)
            self.assertIn("hint:", err, bad_args)

        with self.assertRaises(similar.SimilarError) as ctx:
            similar.find_similar(self.root, text="cuda", states=["bogus"])
        self.assertEqual(ctx.exception.code, "USAGE")

    def test_warm_db_skips_full_library_markdown_parse_and_matches_cold_provisional_ids(self):
        from mcptoolshop_rnd import similar

        self._seed_claims_library()
        # Capture cold in-memory results (no rnd.db) for exact parity comparison.
        cold_entry = similar.find_similar(self.root, "2026-01-03-other", limit=5)
        cold_text = similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5)

        self.assertEqual(self.run_cli("build")[0], 0)

        # Warm DB + entry id: zero _load_entries calls, exactly 1 model.load call (target entry only), 1 sqlite3.connect.
        with mock.patch.object(similar, "_load_entries", side_effect=AssertionError("must not full-scan on warm DB")), \
                mock.patch.object(model, "load", wraps=model.load) as load_spy, \
                mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", wraps=sqlite3.connect) as conn_spy:
            warm_entry = similar.find_similar(self.root, "2026-01-03-other", limit=5)
        self.assertEqual(load_spy.call_count, 1)
        self.assertEqual(conn_spy.call_count, 1)
        self.assertEqual(warm_entry, cold_entry)

        # Warm DB + --text: zero _load_entries calls AND zero model.load calls!
        with mock.patch.object(similar, "_load_entries", side_effect=AssertionError("must not full-scan on warm DB")), \
                mock.patch.object(model, "load", side_effect=AssertionError("must not parse Markdown for --text on warm DB")), \
                mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", wraps=sqlite3.connect) as conn_spy:
            warm_text = similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5)
        self.assertEqual(conn_spy.call_count, 1)
        self.assertEqual(warm_text, cold_text)

        # Verify warm-DB provisional IDs match cold provisional IDs identically across all unassigned claims.
        warm_con = similar._try_open_warm_db(self.root, db_path=self.root / "rnd.db")
        self.assertIsNotNone(warm_con)
        try:
            warm_prov = similar._compute_provisional_ids_from_db(warm_con)
        finally:
            warm_con.close()
        cold_prov = similar._compute_provisional_ids(similar._load_entries(self.root))
        self.assertEqual(warm_prov, cold_prov)

    def test_try_open_warm_db_skips_quick_check_and_falls_back_on_corruption_or_lock(self):
        from mcptoolshop_rnd import similar

        self._seed_claims_library()
        expected = similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5)
        self.assertEqual(self.run_cli("build")[0], 0)
        db_file = self.root / "rnd.db"
        good_bytes = db_file.read_bytes()

        # Warm open must not run PRAGMA quick_check.
        traced_sql = []
        real_connect = sqlite3.connect

        def tracing_connect(*args, **kwargs):
            con = real_connect(*args, **kwargs)
            con.set_trace_callback(traced_sql.append)
            return con

        with mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", side_effect=tracing_connect):
            warm_con = similar._try_open_warm_db(self.root, db_path=db_file)
        self.assertIsNotNone(warm_con)
        warm_con.close()
        self.assertFalse(any("quick_check" in sql.lower() for sql in traced_sql), traced_sql)

        # Garbage bytes -> returns None and find_similar falls back to in-memory index.
        db_file.write_bytes(b"corrupt-non-sqlite-bytes")
        self.assertIsNone(similar._try_open_warm_db(self.root, db_path=db_file))
        self.assertEqual(similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5), expected)

        # Truncated DB -> returns None and falls back.
        db_file.write_bytes(good_bytes[:512])
        self.assertIsNone(similar._try_open_warm_db(self.root, db_path=db_file))
        self.assertEqual(similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5), expected)

        # Missing required table -> returns None and falls back.
        db_file.write_bytes(good_bytes)
        rw = sqlite3.connect(db_file)
        rw.execute("DROP TABLE claims_fts")
        rw.commit()
        rw.close()
        self.assertIsNone(similar._try_open_warm_db(self.root, db_path=db_file))
        self.assertEqual(similar.find_similar(self.root, text="nvgraphlaunch streamcapture jitter", limit=5), expected)

        # Locked DB (on connect or mid-probe) -> returns None and falls back cleanly.
        db_file.write_bytes(good_bytes)
        with mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", side_effect=sqlite3.OperationalError("database is locked")):
            self.assertIsNone(similar._try_open_warm_db(self.root, db_path=db_file))

        closed = []

        class LockedConn:
            row_factory = None

            def execute(self, *_args, **_kwargs):
                raise sqlite3.OperationalError("database is locked")

            def close(self):
                closed.append(True)

        with mock.patch("mcptoolshop_rnd.similar.sqlite3.connect", return_value=LockedConn()):
            self.assertIsNone(similar._try_open_warm_db(self.root, db_path=db_file))
        self.assertEqual(closed, [True])


class DigestCommandTests(CliBase):
    def _git(self, *args, commit_date=None, cwd=None):
        env = dict(os.environ)
        if commit_date:
            env["GIT_AUTHOR_DATE"] = commit_date
            env["GIT_COMMITTER_DATE"] = commit_date
        return subprocess.run(
            ["git", "-c", "user.name=tester", "-c", "user.email=tester@example.com", *args],
            cwd=cwd or self.root,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )

    def _setup_git_history(self):
        # Set up an initial commit at 2026-01-10 tagged v0.1.0 with assigned/unassigned claims & questions.
        write(
            self.root,
            "entries/2026/2026-01-02-sample.md",
            "---\n"
            "id: 2026-01-02-sample\n"
            "title: Sample entry\n"
            "date: 2026-01-02\n"
            "kind: finding\n"
            "relevance: watch\n"
            "fields: [gpu-computing]\n"
            "tags: [cuda]\n"
            "---\n\n"
            "## Summary\n\nInitial.\n\n"
            "## Claims\n\n"
            "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)\n"
            "- [unverified] Unassigned claim that gets reworded.\n"
            "- [unverified] [c-keep0001] Claim with id before reword.\n\n"
            "## Sources\n\n- [primary] https://example.com — docs\n",
        )
        write(
            self.root,
            "questions/2026-01-10-q-answer.md",
            "---\nid: 2026-01-10-q-answer\ntitle: Question to answer?\ndate: 2026-01-10\nstatus: open\n"
            "fields: [gpu-computing]\ntags: []\nanswered_by: []\n---\n\n## Question\n\nQ1\n",
        )
        write(
            self.root,
            "questions/2026-01-10-q-park.md",
            "---\nid: 2026-01-10-q-park\ntitle: Question to park?\ndate: 2026-01-10\nstatus: open\n"
            "fields: [gpu-computing]\ntags: []\nanswered_by: []\n---\n\n## Question\n\nQ2\n",
        )
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "initial", commit_date="2026-01-10T12:00:00+00:00")
        self._git("tag", "-a", "v0.1.0", "-m", "v0.1.0", commit_date="2026-01-10T12:00:00+00:00")

        # Second commit at 2026-01-15: new entry supersedes sample#0 & contradicts other#0,
        # rewords unassigned claim (must NOT be state change; appears as 1 removed + 1 added),
        # rewords+changes state on c-keep0001, answers q-answer, parks q-park, opens q-new.
        id_s0 = model.make_claim_id("2026-01-02-sample", "Graphs replay with one call.")
        id_o0 = model.make_claim_id("2026-01-03-other", "Graphs replay with one call.")
        write(
            self.root,
            "entries/2026/2026-01-15-followup.md",
            "---\nid: 2026-01-15-followup\ntitle: Followup findings\ndate: 2026-01-15\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\ntags: [cuda]\n---\n\n"
            "## Summary\n\nFollowup.\n\n## Claims\n\n"
            f"- [verified] [c-new11111] Graph replay needs warm cache. (via: bench, 2026-01-15) (supersedes: {id_s0})\n"
            f"- [verified] [c-new22222] Contradicts other entry claim. (via: bench, 2026-01-15) (contradicts: {id_o0})\n\n"
            "## Sources\n\n- [rig] bench\n",
        )
        self.assertEqual(self.run_cli("reconcile", "2026-01-15-followup")[0], 0)
        sample_p = self.root / "entries/2026/2026-01-02-sample.md"
        sample_p.write_text(
            sample_p.read_text(encoding="utf-8")
            .replace(
                "- [unverified] Unassigned claim that gets reworded.",
                "- [verified] Reworded unassigned claim. (via: audit, 2026-01-15)",
            )
            .replace(
                "- [unverified] [c-keep0001] Claim with id before reword.",
                "- [verified] [c-keep0001] Claim with id after reword. (via: audit, 2026-01-15)",
            ),
            encoding="utf-8",
        )
        write(
            self.root,
            "questions/2026-01-10-q-answer.md",
            "---\nid: 2026-01-10-q-answer\ntitle: Question to answer?\ndate: 2026-01-10\nstatus: answered\n"
            "fields: [gpu-computing]\ntags: []\nanswered_by: [c-new11111]\n---\n\n## Question\n\nQ1\n",
        )
        write(
            self.root,
            "questions/2026-01-10-q-park.md",
            "---\nid: 2026-01-10-q-park\ntitle: Question to park?\ndate: 2026-01-10\nstatus: parked\n"
            "fields: [gpu-computing]\ntags: []\nanswered_by: []\n---\n\n## Question\n\nQ2\n",
        )
        write(
            self.root,
            "questions/2026-01-15-q-new.md",
            "---\nid: 2026-01-15-q-new\ntitle: Brand new question?\ndate: 2026-01-15\nstatus: open\n"
            "fields: [gpu-computing]\ntags: []\nanswered_by: []\n---\n\n## Question\n\nQ3\n",
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "second", commit_date="2026-01-15T14:00:00+00:00")
        return id_s0, id_o0

    def test_digest_since_git_ref_and_date_tracks_entries_claims_states_and_questions(self):
        id_s0, id_o0 = self._setup_git_history()

        for since_arg in ("v0.1.0", "2026-01-10"):
            code, out, err = self.run_cli("digest", "--since", since_arg, "--json")
            self.assertEqual(code, 0, err)
            rep = json.loads(out)
            self.assertEqual(rep["counts"], {
                "entries_added": 1,
                "claims_added": 3,
                "claims_removed": 1,
                "claims_state_changed": 3,
                "questions_opened": 1,
                "questions_answered": 1,
                "questions_parked": 1,
            })
            for k, v in rep["counts"].items():
                self.assertEqual(v, len(rep[k]))
            self.assertEqual([e["id"] for e in rep["entries_added"]], ["2026-01-15-followup"])
            added_texts = {c["text"] for c in rep["claims_added"]}
            self.assertIn("Reworded unassigned claim.", added_texts)
            self.assertIn("Graph replay needs warm cache.", added_texts)
            self.assertIn("Contradicts other entry claim.", added_texts)
            self.assertEqual([c["text"] for c in rep["claims_removed"]], ["Unassigned claim that gets reworded."])

            changes = {c["id"]: c for c in rep["claims_state_changed"]}
            self.assertEqual(set(changes), {id_s0, id_o0, "c-keep0001"})
            self.assertEqual((changes[id_s0]["old_state"], changes[id_s0]["new_state"]), ("verified", "superseded"))
            self.assertEqual(changes[id_s0]["replaced_by"], [{"id": "c-new11111", "entry_id": "2026-01-15-followup"}])
            self.assertEqual((changes[id_o0]["old_state"], changes[id_o0]["new_state"]), ("verified", "disputed"))
            self.assertEqual(changes[id_o0]["contradicted_by"], [{"id": "c-new22222", "entry_id": "2026-01-15-followup"}])
            self.assertEqual((changes["c-keep0001"]["old_state"], changes["c-keep0001"]["new_state"]), ("unverified", "verified"))

            self.assertEqual([q["id"] for q in rep["questions_opened"]], ["2026-01-15-q-new"])
            self.assertEqual(rep["questions_answered"][0]["id"], "2026-01-10-q-answer")
            self.assertEqual(rep["questions_answered"][0]["answered_by"], ["c-new11111"])
            self.assertEqual([q["id"] for q in rep["questions_parked"]], ["2026-01-10-q-park"])

        code, txt, err = self.run_cli("digest", "--since", "v0.1.0")
        self.assertEqual(code, 0, err)
        self.assertIn("1 claims removed", txt)
        self.assertIn("Claims removed (1)", txt)
        self.assertIn("Unassigned claim that gets reworded.", txt)
        self.assertIn("verified -> superseded", txt)
        self.assertIn("replaced by c-new11111 (2026-01-15-followup)", txt)
        self.assertIn("verified -> disputed", txt)
        self.assertIn("contradicted by c-new22222 (2026-01-15-followup)", txt)
        self.assertIn("2026-01-10-q-answer -> c-new11111", txt)

    def test_digest_reworded_unassigned_claim_with_state_change_is_removed_and_added_only(self):
        bad_utf8 = self.root / "entries/2026/2026-01-01-bad-utf8.md"
        bad_utf8.write_bytes(b"\xff\xfe")
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base", commit_date="2026-01-10T12:00:00+00:00")
        bad_utf8.unlink()
        other_p = self.root / "entries/2026/2026-01-03-other.md"
        other_p.write_text(
            other_p.read_text(encoding="utf-8").replace(
                "- [unverified] It helps decode more than diffusion.",
                "- [wrong] Reworded unassigned statement after recheck. (via: audit, 2026-01-15)",
            ),
            encoding="utf-8",
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "reword", commit_date="2026-01-15T12:00:00+00:00")

        code, out, err = self.run_cli("digest", "--since", "HEAD~1", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["counts"], {
            "entries_added": 0,
            "claims_added": 1,
            "claims_removed": 1,
            "claims_state_changed": 0,
            "questions_opened": 0,
            "questions_answered": 0,
            "questions_parked": 0,
        })
        for k, v in rep["counts"].items():
            self.assertEqual(v, len(rep[k]))
        self.assertEqual(rep["claims_removed"][0]["state"], "unverified")
        self.assertEqual(rep["claims_removed"][0]["text"], "It helps decode more than diffusion.")
        self.assertEqual(rep["claims_added"][0]["state"], "wrong")
        self.assertEqual(rep["claims_added"][0]["text"], "Reworded unassigned statement after recheck.")

    def test_digest_since_date_follows_first_parent_not_merged_side_branch(self):
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "c0", commit_date="2026-01-10T12:00:00+00:00")
        main_branch = self._git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()

        # Side branch forked from C0 with a LATER commit timestamp on 2026-01-19.
        self._git("checkout", "-q", "-b", "side")
        write(
            self.root,
            "entries/2026/2026-01-19-side-entry.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-19-side-entry").replace("2026-01-02", "2026-01-19"),
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "side-s1", commit_date="2026-01-19T18:00:00+00:00")
        s1_sha = self._git("rev-parse", "HEAD").stdout.strip()

        # First-parent commit M1 on main with an EARLIER timestamp on 2026-01-19, then merge side later.
        self._git("checkout", "-q", main_branch)
        write(
            self.root,
            "entries/2026/2026-01-19-main-entry.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-19-main-entry").replace("2026-01-02", "2026-01-19"),
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "main-m1", commit_date="2026-01-19T10:00:00+00:00")
        m1_sha = self._git("rev-parse", "HEAD").stdout.strip()

        self._git("merge", "--no-ff", "-q", "side", "-m", "merge side", commit_date="2026-01-20T12:00:00+00:00")

        code, out, err = self.run_cli("digest", "--since", "2026-01-19", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["since_commit"], m1_sha)
        self.assertNotEqual(rep["since_commit"], s1_sha)
        self.assertEqual([e["id"] for e in rep["entries_added"]], ["2026-01-19-side-entry"])

    def test_digest_outside_git_repo_and_shallow_or_tagless_clones(self):
        self._setup_git_history()

        # 1. Non-git directory: both ref and date must give GIT_FAILED (exit 3).
        non_git = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, non_git, True)
        shutil.copytree(self.root / "entries", non_git / "entries")
        shutil.copytree(self.root / "instruments", non_git / "instruments")
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(non_git.parent)}):
            for since_arg in ("v0.1.0", "2026-01-10"):
                code, _, err = self.run_cli("--library", str(non_git), "digest", "--since", since_arg)
                self.assertEqual(code, 3, (since_arg, err))
                self.assertIn("GIT_FAILED", err)
                self.assertIn("not a git repository", err)

        # 2. Shallow clone: missing tag/date both give shallow --unshallow hint.
        parent_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, parent_dir, True)
        shallow_dir = parent_dir / "shallow"
        self._git("clone", "-q", "--depth", "1", "--no-tags", self.root.as_uri(), str(shallow_dir))

        code, _, err = self.run_cli("--library", str(shallow_dir), "digest", "--since", "v0.1.0")
        self.assertEqual(code, 2, err)
        self.assertIn("UNKNOWN_REF", err)
        self.assertIn("--unshallow", err)

        code, _, err = self.run_cli("--library", str(shallow_dir), "digest", "--since", "2026-01-10")
        self.assertEqual(code, 2, err)
        self.assertIn("BAD_SINCE", err)
        self.assertIn("--unshallow", err)

        # 3. Full clone with no tags: missing ref gives git fetch --tags hint.
        notags_dir = parent_dir / "notags"
        self._git("clone", "-q", "--no-tags", self.root.as_uri(), str(notags_dir))
        code, _, err = self.run_cli("--library", str(notags_dir), "digest", "--since", "v0.1.0")
        self.assertEqual(code, 2, err)
        self.assertIn("UNKNOWN_REF", err)
        self.assertIn("git fetch --tags", err)

    def test_digest_errors_on_unknown_ref_and_date_before_history_exit_2(self):
        self._setup_git_history()

        for since_arg in ("--since=no-such-ref", "--since=-bad", "--since="):
            code, _, err = self.run_cli("digest", since_arg)
            self.assertEqual(code, 2)
            self.assertIn("UNKNOWN_REF", err)

        code, _, err = self.run_cli("digest", "--since", "2020-01-01")
        self.assertEqual(code, 2)
        self.assertIn("BAD_SINCE", err)
        self.assertIn("2026-01-10", err)

        code, _, err = self.run_cli("digest", "--since", "2026-02-30")
        self.assertEqual(code, 2)
        self.assertIn("BAD_SINCE", err)

        with mock.patch("mcptoolshop_rnd.digest.subprocess.run", side_effect=OSError("missing git")):
            code, _, err = self.run_cli("digest", "--since", "v0.1.0")
        self.assertEqual(code, 3)
        self.assertIn("GIT_FAILED", err)

        from mcptoolshop_rnd import digest
        orig_run = digest.subprocess.run

        def fake_missing_blob(cmd, *args, **kwargs):
            if "cat-file" in cmd:
                sha = kwargs["input"].decode("ascii").splitlines()[0]
                return subprocess.CompletedProcess(cmd, 0, f"{sha} missing\n".encode("ascii"), b"")
            return orig_run(cmd, *args, **kwargs)

        with mock.patch("mcptoolshop_rnd.digest.subprocess.run", side_effect=fake_missing_blob):
            code, _, err = self.run_cli("digest", "--since", "v0.1.0")
        self.assertEqual(code, 3)
        self.assertIn("GIT_FAILED", err)
        self.assertIn("missing or corrupt git object", err)

    def test_digest_leaves_working_tree_and_rnd_db_byte_identical(self):
        self._setup_git_history()
        self.assertEqual(self.run_cli("build")[0], 0)
        # Add an uncommitted edit AND an untracked note so we prove digest reads them without touching disk.
        write(
            self.root,
            "entries/2026/2026-01-16-uncommitted.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-16-uncommitted").replace("2026-01-02", "2026-01-16"),
        )
        db_path = self.root / "rnd.db"
        index_path = self.root / ".git" / "index"
        head_path = self.root / ".git" / "HEAD"
        tracked_snapshot = {
            p.relative_to(self.root).as_posix(): p.read_bytes()
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and ".git/" not in p.relative_to(self.root).as_posix()
        }
        db_bytes_before = db_path.read_bytes()
        index_bytes_before = index_path.read_bytes()
        head_bytes_before = head_path.read_bytes()
        refs_before = self._git("for-each-ref", "--format=%(refname) %(objectname)").stdout
        git_status_before = self._git("status", "--porcelain").stdout

        empty_tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty_tmp, True)
        # tempfile caches its folder on first use, so the environment alone would not redirect it: set the cache too.
        with mock.patch.dict(os.environ, {"TMP": str(empty_tmp), "TEMP": str(empty_tmp), "TMPDIR": str(empty_tmp)}), \
                mock.patch.object(tempfile, "tempdir", str(empty_tmp)):
            code, out, err = self.run_cli("digest", "--since", "v0.1.0", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        self.assertEqual(rep["counts"]["entries_added"], 2)
        self.assertEqual(list(empty_tmp.iterdir()), [], "digest must parse in memory and write no temp files")

        tracked_after = {
            p.relative_to(self.root).as_posix(): p.read_bytes()
            for p in sorted(self.root.rglob("*"))
            if p.is_file() and ".git/" not in p.relative_to(self.root).as_posix()
        }
        self.assertEqual(tracked_after, tracked_snapshot)
        self.assertEqual(db_path.read_bytes(), db_bytes_before)
        self.assertEqual(index_path.read_bytes(), index_bytes_before)
        self.assertEqual(head_path.read_bytes(), head_bytes_before)
        self.assertEqual(self._git("for-each-ref", "--format=%(refname) %(objectname)").stdout, refs_before)
        self.assertEqual(self._git("status", "--porcelain").stdout, git_status_before)

    def test_digest_surfaces_unparseable_files_and_git_timeouts(self):
        # Commit broken frontmatter in git history and broken frontmatter in working tree.
        bad_hist = write(self.root, "entries/2026/2026-01-05-bad-hist.md", "---\nunclosed: frontmatter\n")
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base", commit_date="2026-01-10T12:00:00+00:00")
        bad_hist.unlink()
        write(self.root, "entries/2026/2026-01-11-bad-wt.md", "---\nunclosed: worktree\n")

        code, out, err = self.run_cli("digest", "--since", "HEAD", "--json")
        self.assertEqual(code, 0, err)
        rep = json.loads(out)
        sides = {(s["side"], s["path"]) for s in rep["skipped"]}
        self.assertIn(("since", "entries/2026/2026-01-05-bad-hist.md"), sides)
        self.assertIn(("worktree", "entries/2026/2026-01-11-bad-wt.md"), sides)
        self.assertTrue(any("2026-01-05-bad-hist.md" in w for w in rep["warnings"]))
        self.assertTrue(any("2026-01-11-bad-wt.md" in w for w in rep["warnings"]))
        self.assertIn("warning: since entries/2026/2026-01-05-bad-hist.md:", err)
        self.assertIn("warning: worktree entries/2026/2026-01-11-bad-wt.md:", err)

        code_txt, out_txt, _ = self.run_cli("digest", "--since", "HEAD")
        self.assertEqual(code_txt, 0)
        self.assertIn("Warnings (2)", out_txt)

        with mock.patch(
            "mcptoolshop_rnd.digest.subprocess.run",
            side_effect=subprocess.TimeoutExpired(["git", "rev-parse"], 60),
        ):
            code_to, _, err_to = self.run_cli("digest", "--since", "HEAD")
        self.assertEqual(code_to, 3)
        self.assertIn("GIT_FAILED", err_to)
        self.assertIn("timed out", err_to)

    def test_render_similar_and_digest_strip_binding_comments_in_text_only(self):
        from mcptoolshop_rnd import digest, similar

        sim_rep = {
            "entry": "2026-01-20-draft",
            "date": "2026-01-20",
            "limit": 5,
            "claims": [{
                "ord": 0,
                "id": "c-qry00001",
                "state": "verified",
                "text": "Kev scored 84.2%<!-- rnd:experiments/demo/results.json#accuracy:.1% --> on split.",
                "hits": [{
                    "id": "c-hit00002",
                    "ord": 0,
                    "entry_id": "2026-01-10-prev",
                    "date": "2026-01-10",
                    "state": "verified",
                    "score": 1.5,
                    "text": "Baseline hit 81.2%<!-- rnd:experiments/demo/results.json#base:.1% --> on split.",
                }],
            }],
            "relation_clauses": {
                "supersedes": "(supersedes: c-hit00002)",
                "contradicts": "(contradicts: c-hit00002)",
                "supports": "(supports: c-hit00002)",
            },
            "reconcile_command": "rnd reconcile 2026-01-20-draft",
        }
        sim_txt = similar.render_similar(sim_rep)
        self.assertIn("Kev scored 84.2% on split.", sim_txt)
        self.assertIn("Baseline hit 81.2% on split.", sim_txt)
        self.assertNotIn("<!--", sim_txt)
        self.assertIn("<!-- rnd:experiments/demo/results.json#accuracy:.1% -->", sim_rep["claims"][0]["text"])

        dig_rep = {
            "since": "v0.1.0",
            "since_commit": "a" * 40,
            "since_date": "2026-01-10",
            "counts": {
                "entries_added": 0,
                "claims_added": 1,
                "claims_removed": 1,
                "claims_state_changed": 1,
                "questions_opened": 0,
                "questions_answered": 0,
                "questions_parked": 0,
            },
            "entries_added": [],
            "claims_added": [{
                "id": "c-add00001", "ord": 0, "entry_id": "2026-01-15-a", "state": "verified",
                "text": "Added 84.2%<!-- rnd:experiments/demo/results.json#accuracy:.1% --> figure.",
            }],
            "claims_removed": [{
                "id": "c-rem00001", "ord": 0, "entry_id": "2026-01-12-b", "state": "unverified",
                "text": "Removed 80.0%<!-- rnd:experiments/demo/results.json#old:.1% --> figure.",
            }],
            "claims_state_changed": [{
                "id": "c-chg00001", "ord": 0, "entry_id": "2026-01-12-b",
                "old_state": "verified", "new_state": "superseded",
                "replaced_by": [{"id": "c-add00001", "entry_id": "2026-01-15-a"}],
                "contradicted_by": [],
                "text": "Changed 82.0%<!-- rnd:experiments/demo/results.json#mid:.1% --> figure.",
            }],
            "questions_opened": [],
            "questions_answered": [],
            "questions_parked": [],
            "warnings": [],
        }
        dig_txt = digest.render_digest(dig_rep)
        self.assertIn("Added 84.2% figure.", dig_txt)
        self.assertIn("Removed 80.0% figure.", dig_txt)
        self.assertIn("Changed 82.0% figure.", dig_txt)
        self.assertNotIn("<!--", dig_txt)
        self.assertIn("<!-- rnd:experiments/demo/results.json#accuracy:.1% -->", dig_rep["claims_added"][0]["text"])


class DigestRangeAndFilterTests(DigestCommandTests):
    def test_digest_until_and_field_kind_filters(self):
        from mcptoolshop_rnd import digest

        id_s0, id_o0 = self._setup_git_history()
        self._git("tag", "-a", "v0.2.0", "-m", "v0.2.0", commit_date="2026-01-15T14:00:00+00:00")

        # Add a third commit at 2026-01-20 with a different field/kind AND an uncommitted worktree entry.
        write(
            self.root,
            "entries/2026/2026-01-20-audio-decision.md",
            "---\nid: 2026-01-20-audio-decision\ntitle: Audio decision\ndate: 2026-01-20\n"
            "kind: decision\nrelevance: act\nfields: [audio]\ntags: []\n---\n\n"
            "## Claims\n\n- [verified] Audio path chosen. (via: bench, 2026-01-20)\n",
        )
        write(
            self.root,
            "questions/2026-01-20-q-audio.md",
            "---\nid: 2026-01-20-q-audio\ntitle: Audio question?\ndate: 2026-01-20\n"
            "status: open\nfields: [audio]\ntags: []\nanswered_by: []\n---\n\n## Question\n\nQ\n",
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "third", commit_date="2026-01-20T12:00:00+00:00")
        write(
            self.root,
            "entries/2026/2026-01-25-worktree-only.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-25-worktree-only").replace("2026-01-02", "2026-01-25"),
        )

        # Bounded range v0.1.0 -> v0.2.0 ignores third commit and uncommitted worktree entry
        empty_tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, empty_tmp, True)
        with mock.patch.dict(os.environ, {"TMP": str(empty_tmp), "TEMP": str(empty_tmp), "TMPDIR": str(empty_tmp)}), \
                mock.patch.object(tempfile, "tempdir", str(empty_tmp)):
            code, out, err = self.run_cli("digest", "--since", "v0.1.0", "--until", "v0.2.0", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(list(empty_tmp.iterdir()), [])
        rep = json.loads(out)
        self.assertEqual(rep["until"], "v0.2.0")
        self.assertEqual(rep["until_date"], "2026-01-15")
        self.assertTrue(rep["until_commit"])
        self.assertEqual([e["id"] for e in rep["entries_added"]], ["2026-01-15-followup"])
        self.assertEqual([q["id"] for q in rep["questions_opened"]], ["2026-01-15-q-new"])

        code, txt, err = self.run_cli("digest", "--since", "v0.1.0", "--until", "2026-01-15")
        self.assertEqual(code, 0, err)
        self.assertIn("Digest: v0.1.0 (", txt)
        self.assertIn(" -> 2026-01-15 (", txt)

        # --field audio against HEAD isolates audio entry and audio question
        code, out_aud, err = self.run_cli("digest", "--since", "v0.1.0", "--until", "HEAD", "--field", "audio", "--json")
        self.assertEqual(code, 0, err)
        aud_rep = json.loads(out_aud)
        self.assertEqual([e["id"] for e in aud_rep["entries_added"]], ["2026-01-20-audio-decision"])
        self.assertEqual([q["id"] for q in aud_rep["questions_opened"]], ["2026-01-20-q-audio"])
        self.assertEqual(aud_rep["counts"]["claims_state_changed"], 0)

        # --kind decision isolates decision entries and excludes questions; --kind question includes questions only
        code, out_dec, err = self.run_cli(
            "digest", "--since", "v0.1.0", "--until", "HEAD", "--kind", "decision", "--json",
        )
        self.assertEqual(code, 0, err)
        dec_rep = json.loads(out_dec)
        self.assertEqual([e["id"] for e in dec_rep["entries_added"]], ["2026-01-20-audio-decision"])
        self.assertEqual(dec_rep["questions_opened"], [])
        self.assertEqual(dec_rep["questions_answered"], [])
        self.assertEqual(dec_rep["questions_parked"], [])

        code, out_q, err = self.run_cli(
            "digest", "--since", "v0.1.0", "--until", "HEAD", "--kind", "question", "--field", "audio", "--json",
        )
        self.assertEqual(code, 0, err)
        q_rep = json.loads(out_q)
        self.assertEqual(q_rep["entries_added"], [])
        self.assertEqual([q["id"] for q in q_rep["questions_opened"]], ["2026-01-20-q-audio"])

        # Direct compute_digest compatibility with string filter & until_spec
        direct = digest.compute_digest(self.root, "v0.1.0", "v0.2.0", fields="gpu-computing", kinds=["finding"])
        self.assertEqual(direct["until"], "v0.2.0")
        self.assertEqual([e["id"] for e in direct["entries_added"]], ["2026-01-15-followup"])
        self.assertEqual(direct["questions_opened"], [])
        self.assertEqual({c["id"] for c in direct["claims_state_changed"]}, {id_s0, id_o0, "c-keep0001"})

        # Bad --until ref fails cleanly with UNKNOWN_REF
        code, _, err = self.run_cli("digest", "--since", "v0.1.0", "--until", "missing-ref")
        self.assertEqual(code, 2)
        self.assertIn("UNKNOWN_REF", err)

        # Broken file in --until commit is reported with side="until"
        write(self.root, "entries/2026/2026-01-26-bad-until.md", "---\nunclosed: until\n")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "bad-until", commit_date="2026-01-26T12:00:00+00:00")
        code, out_bad, err_bad = self.run_cli("digest", "--since", "v0.1.0", "--until", "HEAD", "--json")
        self.assertEqual(code, 0)
        bad_rep = json.loads(out_bad)
        self.assertTrue(any(s["side"] == "until" and "2026-01-26-bad-until.md" in s["path"] for s in bad_rep["skipped"]))
        self.assertIn("warning: until entries/2026/2026-01-26-bad-until.md:", err_bad)

    def test_wave2_similar_and_digest_regressions(self):
        # F-1dda2a10 (a): similar by entry id on unreadable file returns UNREADABLE (exit 1), not NOT_FOUND.
        bad_entry = write(self.root, "entries/2026/2026-01-27-broken-id.md", "---\nunclosed: true\n")
        code, _, err = self.run_cli("similar", "2026-01-27-broken-id")
        self.assertEqual(code, 1)
        self.assertIn("UNREADABLE", err)
        bad_entry.unlink()

        # F-1dda2a10 (b): claims_fts strips <!-- rnd:... --> binding comments on both memory and disk DB paths.
        write(self.root, "experiments/demo/results.json", json.dumps({"accuracy": 0.842}))
        write(self.root, "experiments/demo/README.md", "# Demo\n")
        write(self.root, "experiments/demo/experiment.json", json.dumps({
            "schema": "rnd-experiment/v1", "name": "demo", "status": "running",
            "design": "README.md", "template": None, "budgets": [], "licences": [], "runs": [],
        }))
        bound_entry = write(
            self.root,
            "entries/2026/2026-01-28-bound-fts.md",
            "---\nid: 2026-01-28-bound-fts\ntitle: Bound FTS\ndate: 2026-01-28\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [verified] Accuracy reached 84.2%<!-- rnd:experiments/demo/results.json#accuracy:.1% -->. "
            "(via: experiments/demo/results.json, 2026-01-28)\n\n## Sources\n\n- [rig] bench\n",
        )
        # In-memory path (no rnd.db yet)
        code, out, err = self.run_cli("similar", "--text", "experiments results json", "--json")
        self.assertEqual(code, 0, err)
        hits_mem = json.loads(out)["claims"][0]["hits"]
        self.assertNotIn("2026-01-28-bound-fts", [h["entry_id"] for h in hits_mem])
        # Disk DB path
        self.assertEqual(self.run_cli("build")[0], 0)
        code, out, err = self.run_cli("similar", "--text", "experiments results json", "--json")
        self.assertEqual(code, 0, err)
        hits_disk = json.loads(out)["claims"][0]["hits"]
        self.assertNotIn("2026-01-28-bound-fts", [h["entry_id"] for h in hits_disk])
        bound_entry.unlink()

        # F-adc7bb0c: unclosed code fences warn symmetrically on since/until/worktree without claiming skipped.
        unclosed_doc = (
            "---\nid: 2026-01-29-fence\ntitle: Fence\ndate: 2026-01-29\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Summary\n\n```python\nx = 1\n"
        )
        write(self.root, "entries/2026/2026-01-29-fence.md", unclosed_doc)
        self._git("init", "-q")
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "base-fence", commit_date="2026-01-29T12:00:00+00:00")
        code, out, _ = self.run_cli("digest", "--since", "HEAD", "--json")
        self.assertEqual(code, 0)
        rep = json.loads(out)
        self.assertEqual(rep["skipped"], [])
        self.assertTrue(any("since entries/2026/2026-01-29-fence.md: unclosed code fence" in w for w in rep["warnings"]))
        self.assertTrue(any("worktree entries/2026/2026-01-29-fence.md: unclosed code fence" in w for w in rep["warnings"]))
        code, out_u, _ = self.run_cli("digest", "--since", "HEAD", "--until", "HEAD", "--json")
        self.assertEqual(code, 0)
        rep_u = json.loads(out_u)
        self.assertEqual(rep_u["skipped"], [])
        self.assertTrue(any("until entries/2026/2026-01-29-fence.md: unclosed code fence" in w for w in rep_u["warnings"]))

        # F-ba8e277b: Pass 2 claim diffing preserves unmatched old ID'd claim for subsequent unassigned new claim.
        write(
            self.root,
            "entries/2026/2026-01-30-pass2.md",
            "---\nid: 2026-01-30-pass2\ntitle: Pass 2\ndate: 2026-01-30\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [unverified] [c-old11111] Shared claim text.\n\n## Sources\n\n- [rig] bench\n",
        )
        self._git("add", "-A")
        self._git("commit", "-q", "-m", "pass2-before", commit_date="2026-01-30T12:00:00+00:00")
        write(
            self.root,
            "entries/2026/2026-01-30-pass2.md",
            "---\nid: 2026-01-30-pass2\ntitle: Pass 2\ndate: 2026-01-30\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [unverified] [c-new22222] Shared claim text.\n"
            "- [unverified] Shared claim text.\n\n## Sources\n\n- [rig] bench\n",
        )
        code, out_p2, err_p2 = self.run_cli("digest", "--since", "HEAD", "--json")
        self.assertEqual(code, 0, err_p2)
        rep_p2 = json.loads(out_p2)
        self.assertEqual(rep_p2["claims_removed"], [])
        self.assertEqual([c["id"] for c in rep_p2["claims_added"]], ["c-new22222"])

    def test_similar_entry_resolution_and_warm_db_fallbacks(self):
        from mcptoolshop_rnd import similar

        # 1. Custom frontmatter id differing from filename stem resolves cleanly on cold scan.
        write(
            self.root,
            "entries/2026/2026-01-31-file-stem.md",
            "---\nid: 2026-01-31-custom-id\ntitle: Custom ID\ndate: 2026-01-31\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [unverified] CUDA graphs reduce launch overhead on short kernels.\n\n## Sources\n\n- [rig] bench\n",
        )
        rep_custom = similar.find_similar(self.root, "2026-01-31-custom-id", limit=2)
        self.assertEqual(rep_custom["entry"], "2026-01-31-custom-id")

        # 2. External Markdown file outside library root resolves via candidate.is_file().
        ext_dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ext_dir, True)
        ext_md = ext_dir / "2026-02-01-external.md"
        ext_md.write_text(
            "---\nid: 2026-02-01-external\ntitle: External\ndate: 2026-02-01\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\n---\n\n## Claims\n\n"
            "- [unverified] CUDA graphs reduce launch overhead.\n\n## Sources\n\n- [rig] bench\n",
            encoding="utf-8",
        )
        rep_ext = similar.find_similar(self.root, str(ext_md), limit=2)
        self.assertEqual(rep_ext["entry"], "2026-02-01-external")

        # Bad external file (invalid UTF-8 / malformed frontmatter) raises UNREADABLE.
        bad_ext = ext_dir / "2026-02-01-bad.md"
        bad_ext.write_bytes(b"\xff\xfe")
        with self.assertRaises(similar.SimilarError) as ctx:
            similar.find_similar(self.root, str(bad_ext), limit=2)
        self.assertEqual(ctx.exception.code, "UNREADABLE")

        # 3. _open_claims_fts_readonly helper + warm DB fallback if _compute_provisional_ids_from_db errors.
        self.assertEqual(self.run_cli("build")[0], 0)
        con_ro, prov_ro = similar._open_claims_fts_readonly(self.root)
        con_ro.close()
        self.assertIsInstance(prov_ro, dict)

        with unittest.mock.patch.object(
            similar, "_compute_provisional_ids_from_db", side_effect=sqlite3.DatabaseError("corrupt")
        ):
            con_fb, prov_fb, entries_fb, used_warm = similar._open_claims_fts_with_entries(self.root)
            con_fb.close()
            self.assertFalse(used_warm)
            self.assertIsNotNone(entries_fb)
            self.assertIsInstance(prov_fb, dict)

        # 4. Unreadable stem file when searching for an unknown id surfaces UNREADABLE.
        bad_stem = self.root / "entries/2026/2026-02-02-broken-stem.md"
        bad_stem.write_bytes(b"\xff\xfe")
        with self.assertRaises(similar.SimilarError) as ctx2:
            similar._resolve_readable_entry(self.root, "2026-02-02-broken-stem")
        self.assertEqual(ctx2.exception.code, "UNREADABLE")
        bad_stem.unlink()


if __name__ == "__main__":
    unittest.main()
