import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from mcptoolshop_rnd import catalog, frontmatter, model, readouts, store

ENTRY = """---
id: 2026-01-02-sample
title: Sample entry
date: 2026-01-02
kind: finding
relevance: watch
fields: [gpu-computing, systems-performance]
tags:
  - cuda
  - graphs
---

## Summary

CUDA graphs cut launch overhead for small kernels.

## Studio relevance

Mostly already in our engines. See [[2026-01-03-other]].

## Claims

- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)
- [unverified] It helps decode more than diffusion.

## Sources

- [primary] https://developer.nvidia.com/blog/cuda-graphs/ — NVIDIA blog
- [primary] [Guide](https://docs.nvidia.com/cuda/) — programming guide
- [rig] nvidia-smi on the rig
"""


def write(root, rel, text):
    path = Path(root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


class FrontmatterTests(unittest.TestCase):
    def test_scalars_lists_and_nesting(self):
        meta, body = frontmatter.read(
            "---\nname: x\ntags: [a, 'b, c', d]\nitems:\n  - one\n  - two\n"
            "metadata:\n  author: NVIDIA\n  domain: skills\n---\nbody\n")
        self.assertEqual(meta["name"], "x")
        self.assertEqual(meta["tags"], ["a", "b, c", "d"])
        self.assertEqual(meta["items"], ["one", "two"])
        self.assertEqual(meta["metadata"], {"author": "NVIDIA", "domain": "skills"})
        self.assertEqual(body, "body\n")

    def test_block_scalars(self):
        meta, _ = frontmatter.read("---\nd: >-\n  folded\n  text\nl: |\n  line1\n  line2\n---\n")
        self.assertEqual(meta["d"], "folded text")
        self.assertEqual(meta["l"], "line1\nline2")

    def test_wrapped_plain_and_quoted_scalars(self):
        meta, _ = frontmatter.read(
            '---\na: first part\n  second part\nb: "quoted and\n  continued"\nc: next\n---\n')
        self.assertEqual(meta["a"], "first part second part")
        self.assertEqual(meta["b"], "quoted and continued")
        self.assertEqual(meta["c"], "next")

    def test_list_of_maps(self):
        meta, _ = frontmatter.read("---\nsib:\n  - name: a\n    folder: a/\n  - name: b\n---\n")
        self.assertEqual(meta["sib"], [{"name": "a", "folder": "a/"}, {"name": "b"}])

    def test_url_with_hash_survives(self):
        meta, _ = frontmatter.read("---\nu: https://x.org/a#frag\n---\n")
        self.assertEqual(meta["u"], "https://x.org/a#frag")

    def test_unclosed_frontmatter_raises(self):
        with self.assertRaises(frontmatter.FrontmatterError):
            frontmatter.read("---\na: b\n")

    def test_bom_frontmatterless_comments_none_and_block_chomping(self):
        # UTF-8 BOM stripped, blank/comment lines skipped, None-valued keys, inline comments,
        # blank lines inside | and > block scalars, and + chomping.
        raw = (
            "\ufeff---\n"
            "\n"
            "# leading comment\n"
            "title: Plain value # inline comment\n"
            "empty_key:\n"
            "  # comment before sibling\n"
            "next_key: 'single ''quoted''' # comment\n"
            'escaped_dq: "say \\"hi\\" \\\\ ok"\n'
            "wrapped_list: [one,\n"
            "  'two, # keep', \"three[x]\"] # list comment\n"
            "lit_blank: |\n"
            "  line1\n"
            "\n"
            "  line2\n"
            "\n"
            "fold_para: >\n"
            "  para1 a\n"
            "  para1 b\n"
            "\n"
            "  para2\n"
            "\n"
            "lit_keep: |+\n"
            "  keep1\n"
            "\n"
            "fold_keep: >+\n"
            "  keep2\n"
            "\n"
            "empty_keep: |+\n"
            "\n"
            "list_empty_item:\n"
            "  - \n"
            "  - plain\n"
            "---\n"
            "Body text\n"
        )
        meta, body = frontmatter.read(raw)
        self.assertEqual(body, "Body text\n")
        self.assertEqual(meta["title"], "Plain value")
        self.assertIsNone(meta["empty_key"])
        self.assertEqual(meta["next_key"], "single 'quoted'")
        self.assertEqual(meta["escaped_dq"], 'say "hi" \\ ok')
        self.assertEqual(meta["wrapped_list"], ["one", "two, # keep", "three[x]"])
        self.assertEqual(meta["lit_blank"], "line1\n\nline2")
        self.assertEqual(meta["fold_para"], "para1 a para1 b\npara2")
        self.assertEqual(meta["lit_keep"], "keep1\n\n")
        self.assertEqual(meta["fold_keep"], "keep2\n\n")
        self.assertEqual(meta["empty_keep"], "\n")
        self.assertEqual(meta["list_empty_item"], ["", "plain"])
        self.assertEqual(frontmatter.read("no frontmatter\nbody\n"), ({}, "no frontmatter\nbody\n"))
        self.assertEqual(frontmatter._unquote("plain"), "plain")

    def test_frontmatter_rejects_tabs_unclosed_and_malformed_constructs(self):
        bad_cases = [
            "---\n\ta: 1\n---\n",
            "---\na:\n\t- 1\n---\n",
            "---\na: x\n\tmore\n---\n",
            "---\na: |\n\tline\n---\n",
            "---\na:\n  b: |\n  \tline\n---\n",
            "---\n  a: 1\n---\n",
            "---\na:\n  - 1\n    b: 2\n---\n",
            "---\na: 1\n- trailing\n---\n",
            '---\na: "unclosed\n---\n',
            "---\na: 'unclosed\n---\n",
            '---\na: "closed" trailing\n---\n',
            "---\na: [one, two\n---\n",
            "---\na: [one, 'two]'\n---\n",
            "---\na: [one, 'two\n---\n",
            "---\na: [one] trailing\n---\n",
            '---\na: ["x" junk]\n---\n',
            "---\na: |+-\n  x\n---\n",
            "---\na: >bad\n  x\n---\n",
        ]
        for doc in bad_cases:
            with self.assertRaises(frontmatter.FrontmatterError, msg=doc):
                frontmatter.read(doc)
        with self.assertRaises(frontmatter.FrontmatterError):
            frontmatter._split_commas("'unclosed")

        # Scalar and inline-list errors from multi-line frontmatter report 1-based line numbers.
        line_cases = [
            '---\na: ok\nb: ok\nc: "unclosed\n---\n',
            "---\na: ok\nb: ok\nc: [one, two\n---\n",
            '---\na: ok\nb: ok\nc: "closed" trailing\n---\n',
            '---\na: ok\nb: ok\nc: ["x" junk]\n---\n',
            '---\na: ok\nitems:\n  - "unclosed\n---\n',
        ]
        expected_lines = ("line 3:", "line 3:", "line 3:", "line 3:", "line 3:")
        for doc, needle in zip(line_cases, expected_lines):
            with self.assertRaises(frontmatter.FrontmatterError, msg=doc) as ctx:
                frontmatter.read(doc)
            self.assertIn(needle, str(ctx.exception), doc)

    def test_inline_comment_immediately_after_colon_parses_none_list_and_map(self):
        # F-a25191e5
        raw = (
            "---\n"
            "empty_tag: # none yet\n"
            "tags: # list below\n"
            "  - cuda\n"
            "  - graphs\n"
            "nested: # map below\n"
            "  key: val\n"
            'quoted_hash: "# literal"\n'
            "---\n"
            "body\n"
        )
        meta, _ = frontmatter.read(raw)
        self.assertIsNone(meta["empty_tag"])
        self.assertEqual(meta["tags"], ["cuda", "graphs"])
        self.assertEqual(meta["nested"], {"key": "val"})
        self.assertEqual(meta["quoted_hash"], "# literal")

    def test_inline_list_plain_items_with_interior_quotes(self):
        # F-f05f487b: plain inline-list items with interior apostrophes or quotes
        raw = (
            "---\n"
            "single_apos: [saint's-mile, gpu]\n"
            'single_dq: [3.5"-bay, nvme]\n'
            "multi_apos: [don't, can't]\n"
            'multi_dq: [a"b, c"d]\n'
            "mixed: [don't, 'b, c', 3.5\"-bay, \"x]y\", can't]\n"
            "wrapped: [saint's-mile,\n"
            "  don't, can't]\n"
            "---\n"
            "body\n"
        )
        meta, _ = frontmatter.read(raw)
        self.assertEqual(meta["single_apos"], ["saint's-mile", "gpu"])
        self.assertEqual(meta["single_dq"], ['3.5"-bay', "nvme"])
        self.assertEqual(meta["multi_apos"], ["don't", "can't"])
        self.assertEqual(meta["multi_dq"], ['a"b', 'c"d'])
        self.assertEqual(meta["mixed"], ["don't", "b, c", '3.5"-bay', "x]y", "can't"])
        self.assertEqual(meta["wrapped"], ["saint's-mile", "don't", "can't"])
        with self.assertRaises(frontmatter.FrontmatterError):
            frontmatter.read("---\nbad: [ok, 'unclosed]\n---\n")


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_parses_sources_claims_links(self):
        path = write(self.root, "entries/2026/2026-01-02-sample.md", ENTRY)
        entry, problems = model.load(path, self.root)
        self.assertEqual([p for p in problems if p.level == "error"], [])
        self.assertEqual(entry.tags, ["cuda", "graphs"])
        self.assertEqual([s["tier"] for s in entry.sources], ["primary", "primary", "rig"])
        self.assertEqual(entry.sources[1]["url"], "https://docs.nvidia.com/cuda/")
        self.assertEqual(entry.sources[1]["label"], "Guide — programming guide")
        self.assertEqual(entry.claims[0]["via"], "NVIDIA docs, 2026-01-02")
        self.assertEqual(entry.links, ["2026-01-03-other"])
        self.assertIn("Mostly already", entry.relevance_note)

    def test_rejects_bad_enums_and_unsourced_verdicts(self):
        bad = (ENTRY.replace("kind: finding", "kind: rumour")
               .replace("(via: NVIDIA docs, 2026-01-02)", "")
               .replace("[primary] https://developer", "[blog] https://developer"))
        path = write(self.root, "entries/x.md", bad)
        _, problems = model.load(path, self.root)
        messages = " | ".join(p.message for p in problems if p.level == "error")
        self.assertIn("'kind'", messages)
        self.assertIn("needs '(via:", messages)
        self.assertIn("source tier [blog]", messages)

    def test_duplicate_ids_and_dangling_links(self):
        write(self.root, "entries/a.md", ENTRY)
        write(self.root, "entries/b.md", ENTRY)
        _, problems = model.load_all(self.root)
        self.assertTrue(any("duplicate id" in p.message for p in problems))
        self.assertTrue(any(p.level == "warning" and "points at no entry" in p.message for p in problems))

    def test_instrument_requires_invoke_and_status(self):
        text = ("---\nid: tool-x\ntitle: X\ndate: 2026-01-02\nkind: instrument\nrelevance: reference\n"
                "fields: [studio-tooling]\n---\n## Summary\nx\n")
        path = write(self.root, "instruments/tool-x.md", text)
        _, problems = model.load(path, self.root)
        messages = " | ".join(p.message for p in problems)
        self.assertIn("instrument_status", messages)
        self.assertIn("'invoke'", messages)

    def test_template_files_are_skipped(self):
        write(self.root, "entries/_template.md", "---\ntitle: {{title}}\n---\n")
        self.assertEqual(list(model.entry_paths(self.root)), [])

    def test_rejects_invalid_calendar_dates(self):
        ent, probs = model.load_text(ENTRY.replace("2026-01-02", "2026-02-30"), "entries/2026/bad-date.md")
        self.assertIsNotNone(ent)
        self.assertTrue(any(p.level == "error" and "calendar date" in p.message for p in probs))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root)
        write(self.root, "entries/2026/2026-01-02-sample.md", ENTRY)
        cat = self.root / "catalogs" / "demo"
        write(self.root, "catalogs/demo/source.json", json.dumps({"repo": "x/y", "families": ["nemo-rl"]}))
        write(self.root, "catalogs/demo/catalog.json", json.dumps({
            "upstream": "https://github.com/x/y", "ref": "abc", "synced_at": "2026-01-02", "license": "MIT",
            "lanes": [{"title": "GPU Development", "description": "", "count": 1}],
            "items": [{"name": "tilegym-cutile-python", "family": "tilegym", "lanes": ["GPU Development"],
                       "description": "Write cuTile kernels", "license": "", "path": "p", "url": "u"},
                      {"name": "nemo-rl-docs", "family": "nemo-rl", "lanes": [],
                       "description": "NeMo RL docs", "license": "", "path": "p2", "url": "u2"}]}))
        write(self.root, "catalogs/demo/review.json", json.dumps({
            "families": {"tilegym": {"fit": "adjacent", "note": "kernel kit"}},
            "items": {"nemo-rl-docs": {"fit": "general", "note": "docs only"}}}))
        self.cat = cat
        self.db = self.root / "rnd.db"

    def test_build_and_search(self):
        counts, problems = store.build(self.root, self.db)
        self.assertEqual(counts, {"entries": 1, "questions": 0, "catalogs": 1, "catalog_items": 2,
                                  "experiments": 0, "runs": 0, "files": 0})
        con, _ = store.connect(self.root, self.db)
        self.addCleanup(con.close)
        ents, items = store.search(con, "cuda-graphs launch")  # the hyphen must not break FTS5
        self.assertEqual([e["id"] for e in ents], ["2026-01-02-sample"])
        _, items = store.search(con, "cuTile kernels")
        self.assertEqual(items[0]["name"], "tilegym-cutile-python")
        self.assertEqual(items[0]["fit"], "adjacent")
        fits = dict(con.execute("SELECT name, fit FROM catalog_items").fetchall())
        self.assertEqual(fits["nemo-rl-docs"], "general")

    def test_index_is_read_only(self):
        store.build(self.root, self.db)
        con, _ = store.connect(self.root, self.db)
        self.addCleanup(con.close)
        with self.assertRaises(sqlite3.OperationalError):
            con.execute("DELETE FROM entries")

    def test_errors_keep_previous_index(self):
        store.build(self.root, self.db)
        write(self.root, "entries/2026/broken.md", "---\ntitle: no date\n---\n")
        counts, problems = store.build(self.root, self.db)
        self.assertIsNone(counts)
        self.assertTrue(self.db.exists())
        con = sqlite3.connect(self.db)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT count(*) FROM entries").fetchone()[0], 1)

    def test_auto_rebuild_on_change(self):
        store.build(self.root, self.db)
        write(self.root, "entries/2026/2026-01-05-new.md",
              ENTRY.replace("2026-01-02-sample", "2026-01-05-new").replace("Sample entry", "Newer entry"))
        con, _ = store.connect(self.root, self.db)
        self.addCleanup(con.close)
        self.assertEqual(con.execute("SELECT count(*) FROM entries").fetchone()[0], 2)

    def test_build_creates_parent_cleans_tmp_on_error_and_handles_uri_special_chars(self):
        from unittest import mock
        nested_db = self.root / "sub #1%" / "rnd #1%.db"
        store.build(self.root, nested_db)
        self.assertTrue(nested_db.is_file())
        con, _ = store.connect(self.root, nested_db, rebuild=False)
        self.addCleanup(con.close)
        ents, _ = store.search(con, "cuda-graphs")
        self.assertEqual([e["id"] for e in ents], ["2026-01-02-sample"])
        self.assertFalse((self.root / "sub #1%" / "rnd ").exists())
        con.close()

        # Corrupt db triggers auto-rebuild cleanly without handle leak, and failing replace leaves no .db.tmp.
        nested_db.write_bytes(b"corrupt")
        con2, _ = store.connect(self.root, nested_db, rebuild=True)
        self.addCleanup(con2.close)
        self.assertEqual(con2.execute("SELECT count(*) FROM entries").fetchone()[0], 1)
        con2.close()

        with mock.patch.object(store.os, "replace", side_effect=OSError("denied")):
            with self.assertRaises(OSError):
                store.build(self.root, nested_db)
        self.assertEqual(list((self.root / "sub #1%").glob("*.db.tmp")), [])

        dir_db = self.root / "dir_as_db"
        dir_db.mkdir()
        with self.assertRaises(IsADirectoryError):
            store.build(self.root, dir_db)
        with self.assertRaises(IsADirectoryError):
            store.connect(self.root, dir_db)

    def test_read_search_misses_skips_non_dict_and_bad_bytes(self):
        mp = store.misses_path(self.root, self.db)
        mp.write_text('[]\n123\nnull\n{"query": "valid miss"}\n', encoding="utf-8")
        rep = store.read_search_misses(self.root, self.db)
        self.assertEqual(rep["misses"], 1)
        self.assertEqual(rep["top_misses"], [{"query": "valid miss", "count": 1}])
        mp.write_bytes(b"\xff\xfe")
        self.assertEqual(store.read_search_misses(self.root, self.db)["misses"], 0)

    def test_corrupt_or_partial_db_with_valid_fingerprint_rebuilds_or_returns_none(self):
        store.build(self.root, self.db)
        # Corrupt FTS5 shadow data table while leaving meta.fingerprint intact.
        con = sqlite3.connect(self.db)
        con.execute("DELETE FROM claims_fts_data")
        con.execute("DROP TABLE entries_fts")
        con.commit()
        con.close()

        # With valid files on disk, store.connect rebuilds the corrupt/partial DB cleanly.
        rebuilt, probs = store.connect(self.root, self.db, rebuild=True)
        self.addCleanup(rebuilt.close)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        ents, _ = store.search(rebuilt, "cuda-graphs")
        self.assertEqual([e["id"] for e in ents], ["2026-01-02-sample"])
        rebuilt.close()

        # When the DB is corrupt AND a library file has an error (build returns None),
        # store.connect must return (None, problems) instead of opening the corrupt DB.
        self.db.write_bytes(b"corrupt")
        write(self.root, "entries/2026/broken.md", "---\ntitle: missing date\n---\n")
        bad_con, bad_probs = store.connect(self.root, self.db, rebuild=True)
        self.assertIsNone(bad_con)
        self.assertTrue(any(p.level == "error" for p in bad_probs))

    def test_review_rejects_unknown_fit_and_item(self):
        (self.cat / "review.json").write_text(json.dumps({
            "families": {"tilegym": {"fit": "maybe"}}, "items": {"ghost": {"fit": "direct"}}}), encoding="utf-8")
        _, _, problems = catalog.load(self.cat)
        self.assertTrue(any("fit must be one of" in p for p in problems))
        self.assertTrue(any("'ghost' is not in the snapshot" in p for p in problems))

    def test_fingerprint_detects_backdated_edit_registry_change_and_handles_missing_stat(self):
        # F-e93fada7
        import os
        from unittest import mock

        p_sample = self.root / "entries/2026/2026-01-02-sample.md"
        p_newer = write(
            self.root,
            "entries/2026/2026-01-05-newer.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-05-newer").replace("Sample entry", "Newer"),
        )
        # Ensure p_newer has a strictly higher mtime than p_sample.
        st_new = p_newer.stat()
        os.utime(p_sample, ns=(st_new.st_atime_ns, st_new.st_mtime_ns - 10_000_000_000))
        fp1 = store.fingerprint(self.root)

        # Backdate p_sample's mtime (older than p_newer's mtime) and change size: fingerprint must change.
        p_sample.write_text(ENTRY + "\nextra\n", encoding="utf-8")
        os.utime(p_sample, ns=(st_new.st_atime_ns, st_new.st_mtime_ns - 20_000_000_000))
        fp2 = store.fingerprint(self.root)
        self.assertNotEqual(fp1, fp2)

        # Adding/changing licences/registry.json changes fingerprint.
        reg = write(self.root, "licences/registry.json", json.dumps({"entries": [{"id": "mit"}]}))
        fp3 = store.fingerprint(self.root)
        self.assertNotEqual(fp2, fp3)
        reg.write_text(json.dumps({"entries": [{"id": "mit"}, {"id": "apache-2.0"}]}), encoding="utf-8")
        fp4 = store.fingerprint(self.root)
        self.assertNotEqual(fp3, fp4)

        # Vanished path raising OSError during stat does not crash fingerprint.
        ghost = self.root / "entries/2026/vanished.md"
        with mock.patch.object(model, "entry_paths", return_value=[p_sample, ghost]):
            fp5 = store.fingerprint(self.root)
        self.assertTrue(fp5.startswith(store.SCHEMA_ID + ":"))

    def test_fingerprint_matches_reference_for_regular_symlinks_dotdot_vanished_and_external(self):
        import hashlib
        import os
        from unittest import mock
        from mcptoolshop_rnd import datapack, questions, runs

        def reference_fingerprint(root):
            root_path = Path(root)
            paths = list(model.entry_paths(root_path)) + list(questions.question_paths(root_path))
            for d in catalog.catalog_dirs(root_path):
                paths.extend(p for p in d.glob("*.json"))
            paths.extend(runs.source_paths(root_path))
            registry = root_path / "licences" / "registry.json"
            if registry.exists():
                paths.append(registry)
            root_res = root_path.resolve()
            entries = []
            for p in paths:
                try:
                    st = p.stat()
                except OSError:
                    continue
                try:
                    rel = p.resolve().relative_to(root_res).as_posix()
                except ValueError:
                    rel = p.as_posix()
                entries.append((rel, st.st_mtime_ns, st.st_size))
            h = hashlib.sha256()
            h.update(store.SCHEMA_ID.encode("ascii"))
            for rel, mtime_ns, size in sorted(set(entries)):
                h.update(f"\0{rel}\t{mtime_ns}\t{size}".encode("utf-8", "surrogateescape"))
            return f"{store.SCHEMA_ID}:{h.hexdigest()[:24]}"

        # External rnd-data directory outside self.root.
        ext_root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, ext_root)
        ext_manifest = write(ext_root, "runs/r1/manifest.json", json.dumps({"files": []}))
        ext_target = write(ext_root, "outside.md", ENTRY)
        reg_file = self.root / "entries/2026/2026-01-02-sample.md"
        dotdot_path = self.root / "entries" / "2026" / ".." / "2026" / "2026-01-02-sample.md"
        vanished = self.root / "entries/2026/ghost.md"

        # Datapack + hosted.json sibling to verify runs.source_paths calls datapack.manifests once.
        write(self.root, "datapacks/pack-a/datapack.json", json.dumps({"name": "pack-a"}))
        write(self.root, "datapacks/pack-a/hosted.json", json.dumps({"revision": "rev1"}))

        extra_entries = [reg_file, dotdot_path, vanished]
        symlinks_supported = True
        link_inside = self.root / "entries/2026/link-inside.md"
        link_outside = self.root / "entries/2026/link-outside.md"
        link_broken = self.root / "entries/2026/link-broken.md"
        root_link = ext_root / "root-symlink"
        try:
            os.symlink(reg_file, link_inside)
            os.symlink(ext_target, link_outside)
            os.symlink(self.root / "entries/2026/does-not-exist.md", link_broken)
            os.symlink(self.root, root_link, target_is_directory=True)
        except (OSError, NotImplementedError):
            symlinks_supported = False
        if symlinks_supported:
            extra_entries.extend([link_inside, link_outside, link_broken])

        with mock.patch.dict(os.environ, {"RND_DATA": str(ext_root)}):
            # Verify runs.source_paths collects external manifest and calls datapack.manifests once.
            with mock.patch.object(datapack, "manifests", wraps=datapack.manifests) as spy_manifests:
                sp = runs.source_paths(self.root)
            self.assertEqual(spy_manifests.call_count, 1)
            self.assertIn(ext_manifest, sp)
            self.assertIn(self.root / "datapacks/pack-a/hosted.json", sp)

            # Compare against reference on regular, dotdot, vanished, external, and symlink paths.
            with mock.patch.object(model, "entry_paths", return_value=extra_entries):
                self.assertEqual(store.fingerprint(self.root), reference_fingerprint(self.root))
                if symlinks_supported:
                    self.assertEqual(store.fingerprint(root_link), reference_fingerprint(root_link))

            # Compare when root is passed as relative ".".
            cwd = os.getcwd()
            try:
                os.chdir(self.root)
                self.assertEqual(store.fingerprint("."), reference_fingerprint("."))
            finally:
                os.chdir(cwd)

    def test_probe_db_reraises_locked_or_busy_without_clobbering_db(self):
        # F-c92222e8: locked/busy OperationalError must propagate instead of triggering store.build().
        from unittest import mock

        store.build(self.root, self.db)
        for msg in ("database is locked", "database is busy"):
            with mock.patch.object(store.sqlite3, "connect", side_effect=sqlite3.OperationalError(msg)), \
                    mock.patch.object(store, "build") as mock_build:
                with self.assertRaises(sqlite3.OperationalError):
                    store.connect(self.root, self.db, rebuild=True)
                mock_build.assert_not_called()

    def test_connect_reuses_probed_connection_without_quick_check(self):
        from unittest import mock

        store.build(self.root, self.db)
        traced_sql = []
        real_connect = sqlite3.connect

        def tracing_connect(*args, **kwargs):
            con = real_connect(*args, **kwargs)
            con.set_trace_callback(traced_sql.append)
            return con

        with mock.patch.object(store.sqlite3, "connect", side_effect=tracing_connect) as connect_spy, \
                mock.patch.object(store, "build") as mock_build:
            con, probs = store.connect(self.root, self.db, rebuild=True)
        try:
            self.assertEqual(probs, [])
            self.assertEqual(connect_spy.call_count, 1)
            mock_build.assert_not_called()
            self.assertIs(con.row_factory, sqlite3.Row)
            self.assertEqual(con.execute("PRAGMA query_only").fetchone()[0], 1)
            self.assertFalse(any("quick_check" in sql.lower() for sql in traced_sql), traced_sql)
            row = con.execute("SELECT id FROM entries").fetchone()
            self.assertEqual(row["id"], "2026-01-02-sample")
        finally:
            con.close()

        # When stale, the probed connection must be closed before store.build() runs.
        p = self.root / "entries/2026/2026-01-02-sample.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nUpdated line.\n", encoding="utf-8")

        events = []
        real_open_probed = store._open_probed_db
        real_build = store.build

        class TrackingConn:
            def __init__(self, inner):
                self._inner = inner

            def execute(self, *args, **kwargs):
                return self._inner.execute(*args, **kwargs)

            def close(self):
                events.append("close")
                return self._inner.close()

        def tracking_open_probed(path):
            valid, fp, inner = real_open_probed(path)
            return valid, fp, (TrackingConn(inner) if inner is not None else None)

        def tracking_build(*args, **kwargs):
            events.append("build")
            return real_build(*args, **kwargs)

        with mock.patch.object(store, "_open_probed_db", side_effect=tracking_open_probed), \
                mock.patch.object(store, "build", side_effect=tracking_build):
            rebuilt_con, probs = store.connect(self.root, self.db, rebuild=True)
        try:
            self.assertEqual([p for p in probs if p.level == "error"], [])
            self.assertEqual(events, ["close", "build"])
            self.assertIs(rebuilt_con.row_factory, sqlite3.Row)
        finally:
            rebuilt_con.close()

    def test_probe_db_corruption_and_locked_mid_probe_regressions(self):
        from unittest import mock

        # 1. Truncated SQLite file fails probe and triggers clean rebuild.
        store.build(self.root, self.db)
        raw = self.db.read_bytes()
        self.db.write_bytes(raw[:512])
        self.assertEqual(store._probe_db(self.db), (False, None))
        con, probs = store.connect(self.root, self.db, rebuild=True)
        self.assertIsNotNone(con)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        con.close()

        # 2. Non-SQLite garbage fails probe and triggers clean rebuild.
        self.db.write_bytes(b"corrupt-non-sqlite-header")
        self.assertEqual(store._probe_db(self.db), (False, None))
        con, probs = store.connect(self.root, self.db, rebuild=True)
        self.assertIsNotNone(con)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        con.close()

        # 3. Missing required table fails probe and triggers clean rebuild.
        rw = sqlite3.connect(self.db)
        rw.execute("DROP TABLE entry_tags")
        rw.commit()
        rw.close()
        self.assertEqual(store._probe_db(self.db), (False, None))
        con, probs = store.connect(self.root, self.db, rebuild=True)
        self.assertIsNotNone(con)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        con.close()

        # 4. Corrupt FTS5 shadow table fails probe and triggers clean rebuild.
        rw = sqlite3.connect(self.db)
        rw.execute("DROP TABLE entries_fts_data")
        rw.commit()
        rw.close()
        self.assertEqual(store._probe_db(self.db), (False, None))
        con, probs = store.connect(self.root, self.db, rebuild=True)
        self.assertIsNotNone(con)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        con.close()

        # 5. Locked/busy error mid-probe propagates without calling build and closes the handle.
        closed = []

        class LockedConn:
            def execute(self, *_args, **_kwargs):
                raise sqlite3.OperationalError("database is locked")

            def close(self):
                closed.append(True)

        with mock.patch.object(store.sqlite3, "connect", return_value=LockedConn()), \
                mock.patch.object(store, "build") as mock_build:
            with self.assertRaises(sqlite3.OperationalError):
                store.connect(self.root, self.db, rebuild=True)
            mock_build.assert_not_called()
        self.assertEqual(closed, [True])

    def test_probe_fts5_and_inspect_db_readonly(self):
        from unittest import mock

        self.assertTrue(store.probe_fts5())
        with mock.patch.object(store.sqlite3, "connect", side_effect=sqlite3.OperationalError("no such module: fts5")):
            self.assertFalse(store.probe_fts5())

        # Missing DB does not create any file.
        info = store.inspect_db(self.root, self.db)
        self.assertEqual(info["exists"], False)
        self.assertEqual(info["valid"], False)
        self.assertEqual(info["fresh"], False)
        self.assertEqual(info["locked"], False)
        self.assertFalse(self.db.exists())

        # Valid + fresh DB.
        store.build(self.root, self.db)
        info = store.inspect_db(self.root, self.db)
        self.assertEqual((info["exists"], info["valid"], info["fresh"], info["locked"]), (True, True, True, False))

        # Stale DB.
        p = self.root / "entries/2026/2026-01-02-sample.md"
        p.write_text(p.read_text(encoding="utf-8") + "\nChanged.\n", encoding="utf-8")
        info = store.inspect_db(self.root, self.db)
        self.assertEqual((info["exists"], info["valid"], info["fresh"], info["locked"]), (True, True, False, False))

        # Corrupt DB.
        self.db.write_bytes(b"not-a-db")
        info = store.inspect_db(self.root, self.db)
        self.assertEqual((info["exists"], info["valid"], info["fresh"], info["locked"]), (True, False, False, False))

        # Locked DB.
        with mock.patch.object(store, "_probe_db", side_effect=sqlite3.OperationalError("database is locked")):
            info = store.inspect_db(self.root, self.db)
        self.assertEqual((info["exists"], info["valid"], info["locked"]), (True, False, True))

        # Directory path at db_path.
        dir_db = self.root / "db-is-dir"
        dir_db.mkdir()
        info = store.inspect_db(self.root, dir_db)
        self.assertEqual((info["exists"], info["valid"], info["locked"]), (True, False, False))

    def test_wave16_secondary_indexes_question_tags_and_batched_flagged_claims(self):
        # Seed questions with tags and multiple entries with superseded/disputed claims.
        write(
            self.root,
            "questions/2026-01-02-q1.md",
            "---\nid: 2026-01-02-q1\ntitle: CUDA tag question?\ndate: 2026-01-02\n"
            "status: open\nfields: [gpu-computing]\ntags: [cuda, qtag]\n---\n\nCUDA graph question.\n",
        )
        write(
            self.root,
            "entries/2026/2026-01-03-flagged-a.md",
            "---\nid: 2026-01-03-flagged-a\ntitle: Flagged A\ndate: 2026-01-03\nkind: finding\n"
            "relevance: act\nfields: [gpu-computing]\ntags: [cuda, alpha]\n---\n\n"
            "## Summary\n\nCUDA graphs benchmark alpha.\n\n"
            "## Claims\n\n"
            "- [superseded] [c-old00001] Old CUDA graph claim. (superseded-by: c-new00001)\n",
        )
        write(
            self.root,
            "entries/2026/2026-01-04-flagged-b.md",
            "---\nid: 2026-01-04-flagged-b\ntitle: Flagged B\ndate: 2026-01-04\nkind: finding\n"
            "relevance: reference\nfields: [gpu-computing]\ntags: [cuda, beta]\n---\n\n"
            "## Summary\n\nCUDA graphs benchmark beta.\n\n"
            "## Claims\n\n"
            "- [verified] [c-new00001] Newer CUDA graph claim. (via: bench, 2026-01-04) "
            "(supersedes: c-old00001) (contradicts: c-dis00001)\n"
            "- [disputed] [c-dis00001] Disputed CUDA graph claim. (contradicted-by: c-new00001)\n",
        )

        con, probs = store.connect(self.root, self.db)
        self.assertEqual([p for p in probs if p.level == "error"], [])
        self.assertIsNotNone(con)
        self.addCleanup(con.close)

        # Verify all 6 new indexes exist and SQLite query plans use them.
        indexes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index'")}
        for idx in (
            "idx_question_tags",
            "idx_claims_entry_ord",
            "idx_sources_entry_ord",
            "idx_links_dst",
            "idx_claim_rel_src",
            "idx_claim_rel_dst",
        ):
            self.assertIn(idx, indexes)

        for sql, params, expected_idx in (
            ("SELECT question_id FROM question_tags WHERE tag = ?", ("qtag",), "idx_question_tags"),
            ("SELECT id FROM claims WHERE entry_id = ? ORDER BY ord", ("2026-01-02-sample",), "idx_claims_entry_ord"),
            ("SELECT url FROM sources WHERE entry_id = ? ORDER BY ord", ("2026-01-02-sample",), "idx_sources_entry_ord"),
            ("SELECT src FROM links WHERE dst = ?", ("2026-01-02-sample",), "idx_links_dst"),
            ("SELECT dst_id FROM claim_relations WHERE src_id = ?", ("c-new00001",), "idx_claim_rel_src"),
            ("SELECT src_id FROM claim_relations WHERE dst_id = ?", ("c-old00001",), "idx_claim_rel_dst"),
        ):
            plan = " ".join(str(r[-1]) for r in con.execute(f"EXPLAIN QUERY PLAN {sql}", params))
            self.assertIn(expected_idx, plan, (sql, plan))

        # Verify store.search filter parity and batched flagged_claims equality with entry_flagged_claims.
        ents, _ = store.search(con, "cuda", limit=10)
        self.assertGreaterEqual(len(ents), 3)
        for e in ents:
            self.assertEqual(e["flagged_claims"], store.entry_flagged_claims(con, e["id"]))

        ents_act, items_act = store.search(con, "cuda", relevance="act")
        self.assertEqual([e["id"] for e in ents_act], ["2026-01-03-flagged-a"])
        self.assertEqual(items_act, [])

        ents_tag, _ = store.search(con, "cuda", tag="beta")
        self.assertEqual([e["id"] for e in ents_tag], ["2026-01-04-flagged-b"])

        ents_range, _ = store.search(con, "cuda", since="2026-01-03", until="2026-01-03")
        self.assertEqual([e["id"] for e in ents_range], ["2026-01-03-flagged-a"])

        qs = store.search_questions(con, "cuda", tag="qtag", since="2026-01-01", until="2026-01-02")
        self.assertEqual([q["id"] for q in qs], ["2026-01-02-q1"])
        self.assertEqual(store.search_questions(con, "cuda", tag="missing"), [])
        self.assertEqual(store.search_questions(con, "cuda", since="2026-01-03"), [])

    def test_instruments_guard_and_sqlite_recovery_probes(self):
        from unittest import mock

        # _guard_not_instruments blocks writes inside instruments/ (direct and via store.build).
        inst_db = self.root / "instruments" / "rnd.db"
        with self.assertRaises(ValueError) as ctx:
            store._guard_not_instruments(self.root, inst_db)
        self.assertIn("instruments/", str(ctx.exception))
        with self.assertRaises(ValueError):
            store.build(self.root, inst_db)

        # Build a valid DB to exercise _probe_db, _is_outdated_schema_db, and inspect_db branches.
        store.build(self.root, self.db)

        class _FakeCursor:
            def __init__(self, row):
                self._row = row

            def fetchone(self):
                return self._row

        class _FakeConn:
            def __init__(self, qc_row=None, *, tables=None, db_err=False):
                self._qc_row = qc_row
                self._tables = tables
                self._db_err = db_err
                self.closed = False

            def execute(self, sql, *args, **kwargs):
                if sql == "PRAGMA query_only = ON":
                    return _FakeCursor((1,))
                if sql == "PRAGMA quick_check(1)":
                    return _FakeCursor(self._qc_row)
                if sql == "SELECT name FROM sqlite_master WHERE type='table'":
                    if self._db_err:
                        raise sqlite3.DatabaseError("database disk image is malformed")
                    return [(t,) for t in (self._tables or ())]
                raise AssertionError(f"unexpected SQL: {sql}")

            def close(self):
                self.closed = True

        # _probe_db: incomplete required tables or DatabaseError mid-probe returns (False, None) and closes handle.
        for fake in (_FakeConn(tables=("meta",)), _FakeConn(db_err=True)):
            with mock.patch.object(store.sqlite3, "connect", return_value=fake):
                self.assertEqual(store._probe_db(self.db), (False, None))
            self.assertTrue(fake.closed)

        # _probe_db: non-lock sqlite3.OperationalError returns (False, None).
        with mock.patch.object(
            store.sqlite3,
            "connect",
            side_effect=sqlite3.OperationalError("unable to open database file"),
        ):
            self.assertEqual(store._probe_db(self.db), (False, None))

        # _is_outdated_schema_db: missing file returns False.
        self.assertFalse(store._is_outdated_schema_db(self.root / "missing.db"))

        # _is_outdated_schema_db: failed PRAGMA quick_check(1) returns False.
        fake_qc = _FakeConn(("corrupt",))
        with mock.patch.object(store.sqlite3, "connect", return_value=fake_qc):
            self.assertFalse(store._is_outdated_schema_db(self.db))
        self.assertTrue(fake_qc.closed)

        # _is_outdated_schema_db: malformed fingerprint returns False, outdated SCHEMA_ID returns True.
        old_schema_id = "000000000000" if store.SCHEMA_ID != "000000000000" else "ffffffffffff"
        outdated_fp = f"{old_schema_id}:{'a' * 24}"
        con = sqlite3.connect(self.db)
        con.execute("UPDATE meta SET value = ? WHERE key = 'fingerprint'", ("malformed-fp",))
        con.commit()
        con.close()
        self.assertFalse(store._is_outdated_schema_db(self.db))

        con = sqlite3.connect(self.db)
        con.execute("UPDATE meta SET value = ? WHERE key = 'fingerprint'", (outdated_fp,))
        con.commit()
        con.close()
        self.assertTrue(store._is_outdated_schema_db(self.db))

        # _is_outdated_schema_db: locked OperationalError re-raises; non-lock returns False.
        with mock.patch.object(
            store.sqlite3,
            "connect",
            side_effect=sqlite3.OperationalError("database is locked"),
        ):
            with self.assertRaises(sqlite3.OperationalError):
                store._is_outdated_schema_db(self.db)

        with mock.patch.object(
            store.sqlite3,
            "connect",
            side_effect=sqlite3.OperationalError("unable to open database file"),
        ):
            self.assertFalse(store._is_outdated_schema_db(self.db))

        # inspect_db: valid DB with outdated schema fingerprint reports schema_outdated=True, fresh=False.
        info = store.inspect_db(self.root, self.db)
        self.assertEqual(
            (info["exists"], info["valid"], info["fresh"], info["locked"], info["schema_outdated"]),
            (True, True, False, False, True),
        )

        # inspect_db: OSError from _probe_db reports valid=False, fresh=False, locked=False.
        with mock.patch.object(store, "_probe_db", side_effect=OSError("disk error")):
            info = store.inspect_db(self.root, self.db)
        self.assertEqual(
            (info["exists"], info["valid"], info["fresh"], info["locked"], info["schema_outdated"]),
            (True, False, False, False, False),
        )

        # read_search_misses: skips blank lines and invalid JSON lines while counting valid rows.
        mp = store.misses_path(self.root, self.db)
        mp.write_text(
            '\n   \n{not-json\n{"query": "cuda"}\n\n{"query": "cuda"}\n{"query": "triton"}\n',
            encoding="utf-8",
        )
        rep = store.read_search_misses(self.root, self.db)
        self.assertEqual(rep["misses"], 3)
        self.assertEqual(
            rep["top_misses"],
            [{"query": "cuda", "count": 2}, {"query": "triton", "count": 1}],
        )

    def test_schema_ddl_batching_integrity_and_mid_build_cleanup(self):
        import contextlib
        from unittest import mock

        # SCHEMA_ID must stay identical so existing rnd.db files remain valid.
        self.assertEqual(store.SCHEMA_ID, "b7f89c2c1f61")

        counts, problems = store.build(self.root, self.db)
        self.assertIsNotNone(counts)
        self.assertEqual([p for p in problems if p.level == "error"], [])

        # Built DB passes quick_check(1), uses standard rollback-journal header, and leaves no sidecars.
        with contextlib.closing(sqlite3.connect(f"{self.db.resolve().as_uri()}?mode=ro", uri=True)) as con:
            self.assertEqual(con.execute("PRAGMA quick_check(1)").fetchone(), ("ok",))
            self.assertEqual(con.execute("PRAGMA journal_mode").fetchone()[0].lower(), "delete")
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertTrue(store.REQUIRED_TABLES <= tables)
        for suffix in ("-journal", "-wal", "-shm"):
            self.assertFalse(Path(f"{self.db}{suffix}").exists())

        # Exception mid-build must unlink the temporary DB file and preserve the existing DB.
        with mock.patch.object(store.model, "strip_binding_comments", side_effect=RuntimeError("mid-build boom")):
            with self.assertRaises(RuntimeError):
                store.build(self.root, self.db)
        self.assertEqual(list(self.db.parent.glob("*.db.tmp")), [])
        with contextlib.closing(sqlite3.connect(f"{self.db.resolve().as_uri()}?mode=ro", uri=True)) as con:
            self.assertEqual(con.execute("PRAGMA quick_check(1)").fetchone(), ("ok",))
            self.assertEqual(con.execute("SELECT count(*) FROM entries").fetchone()[0], 1)

        # Smoke-check the before-and-after benchmark helper on the fixture dataset.
        bench = benchmark_store_build(root=self.root, schema_runs=1, build_runs=1)
        self.assertGreater(bench["schema_before_median_ms"], 0)
        self.assertGreater(bench["schema_after_median_ms"], 0)
        self.assertGreater(bench["build_after_median_ms"], 0)


def benchmark_store_build(root=None, schema_runs=5, build_runs=3):
    """Time default vs batched schema DDL creation and full store.build() on a library root."""
    import contextlib
    import statistics
    import time

    target_root = Path(root) if root is not None else Path(__file__).resolve().parents[1]
    schema_before_ms = []
    schema_after_ms = []
    build_after_ms = []

    for _ in range(schema_runs):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "before.db"
            t0 = time.perf_counter()
            with contextlib.closing(sqlite3.connect(p)) as con:
                con.executescript(store.SCHEMA)
            schema_before_ms.append((time.perf_counter() - t0) * 1000.0)

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "after.db"
            t0 = time.perf_counter()
            with contextlib.closing(sqlite3.connect(p)) as con:
                con.execute("PRAGMA journal_mode = MEMORY")
                con.execute("PRAGMA synchronous = OFF")
                con.executescript(f"BEGIN;\n{store.SCHEMA}\nCOMMIT;")
            schema_after_ms.append((time.perf_counter() - t0) * 1000.0)

    for _ in range(build_runs):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "rnd.db"
            t0 = time.perf_counter()
            counts, _ = store.build(target_root, p)
            if counts is None:
                raise RuntimeError(f"store.build failed for {target_root}")
            build_after_ms.append((time.perf_counter() - t0) * 1000.0)

    return {
        "schema_id": store.SCHEMA_ID,
        "schema_before_median_ms": round(statistics.median(schema_before_ms), 2),
        "schema_after_median_ms": round(statistics.median(schema_after_ms), 2),
        "build_after_median_ms": round(statistics.median(build_after_ms), 2),
    }


class ReadoutsTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        kb = self.root / "vocology-knowledge"
        kb.mkdir()
        con = sqlite3.connect(kb / "findings.db")
        con.execute("CREATE VIRTUAL TABLE findings_fts USING fts5(slug, name, claim)")
        con.executemany("INSERT INTO findings_fts VALUES (?,?,?)", [
            ("mushra", "ITU-R BS.1534 MUSHRA", "Post-screen listeners with a hidden reference."),
            ("singmos", "SingMOS", "Singing MOS dataset for quality prediction."),
        ])
        con.commit()
        con.close()
        (self.root / "index.json").write_text(json.dumps({"knowledge_bases": [
            {"name": "vocology-knowledge", "noun": "findings", "entries": 2,
             "db": "vocology-knowledge/findings.db", "fts": "findings_fts"},
            {"name": "ghost-knowledge", "db": "ghost/ghost.db", "fts": "x_fts"},
        ]}), encoding="utf-8")

    def tearDown(self):
        shutil.rmtree(self.root)

    def test_prefix_search_and_missing_kb(self):
        rows, problems = readouts.search(self.root, "listener")  # prefix: matches "listeners"
        self.assertEqual([r["slug"] for r in rows], ["mushra"])
        self.assertIn("[listeners]", rows[0]["snip"])
        self.assertTrue(any("ghost-knowledge" in p for p in problems))

    def test_kb_filter_and_hostile_query(self):
        rows, _ = readouts.search(self.root, 'MOS "quality" -( *', kb="vocology-knowledge")
        self.assertEqual([r["slug"] for r in rows], ["singmos"])

    def test_any_word_ors_the_terms(self):
        self.assertEqual(readouts.search(self.root, "listener singing")[0], [])
        rows, _ = readouts.search(self.root, "listener singing", any_word=True)
        self.assertEqual(sorted(r["slug"] for r in rows), ["mushra", "singmos"])

    def test_missing_root_is_a_structured_error(self):
        with self.assertRaises(readouts.ReadoutsError) as ctx:
            readouts.knowledge_bases(self.root / "nowhere")
        self.assertEqual(ctx.exception.code, "READOUTS_MISSING")


class CatalogTests(unittest.TestCase):
    def test_family_prefers_longest_prefix(self):
        prefixes = ["nemo", "nemo-rl", "tao"]
        self.assertEqual(catalog.family_of("nemo-rl-docs", prefixes), "nemo-rl")
        self.assertEqual(catalog.family_of("nemo-x", prefixes), "nemo")
        self.assertEqual(catalog.family_of("warp-eval", prefixes), "warp")



class CliTests(unittest.TestCase):
    def test_version_flag(self):
        import contextlib
        import io

        from mcptoolshop_rnd import __version__, cli
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            cli.main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn(__version__, out.getvalue())

    def test_unexpected_error_is_structured_without_debug(self):
        import contextlib
        import io
        from unittest import mock

        from mcptoolshop_rnd import cli
        err = io.StringIO()
        with mock.patch.object(cli, "cmd_stats", side_effect=RuntimeError("boom")):
            with contextlib.redirect_stderr(err):
                code = cli.main(["stats"])
        self.assertEqual(code, 3)
        self.assertIn("error: INTERNAL: RuntimeError: boom", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


class ReleaseTests(unittest.TestCase):
    def test_bump_levels_reset_lower_segments(self):
        from mcptoolshop_rnd import release
        self.assertEqual(release.bump("1.0.0"), "1.0.0.0.1")
        self.assertEqual(release.bump("1.0.0.0.9", "micro"), "1.0.0.1.0")
        self.assertEqual(release.bump("1.2.3.4.5", "minor"), "1.3.0.0.0")
        with self.assertRaises(release.ReleaseError):
            release.bump("1.0.x")
        with self.assertRaises(release.ReleaseError):
            release.bump("1.0.0", "pico")
        with self.assertRaises(release.ReleaseError):
            release.parse("1.².0")
        with self.assertRaises(release.ReleaseError):
            release.parse("1.٣.0")

    def test_fragment_date_validation(self):
        from mcptoolshop_rnd import release
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        with self.assertRaises(release.ReleaseError) as ctx:
            release.add_fragment(root, "Note", today="2026-02-30")
        self.assertEqual(ctx.exception.code, "BAD_DATE")
        write(root, "changes/2026-02-30-bad.md", "---\nlevel: nano\ndate: 2026-02-30\n---\n\nBad date\n")
        frags, probs = release.load_fragments(root)
        self.assertEqual(frags, [])
        self.assertIn("calendar date", probs[0][1])

    def test_changelog_section_and_insert(self):
        from mcptoolshop_rnd import release
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        (root / "entries" / "2026").mkdir(parents=True)
        (root / "entries" / "2026" / "2026-01-02-sample.md").write_text(ENTRY, encoding="utf-8")
        (root / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n", encoding="utf-8")
        changed = [("A", "entries/2026/2026-01-02-sample.md"), ("M", "experiments/demo/README.md")]
        section = release.changelog_section(root, "1.0.0.0.1", changed, ["a note"], today="2026-01-02")
        self.assertIn("## [1.0.0.0.1] - 2026-01-02", section)
        self.assertIn("- Added `2026-01-02-sample`: Sample entry", section)
        self.assertIn("- Updated experiment `demo`", section)
        release.insert_changelog(root, section)
        text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertLess(text.index("[Unreleased]"), text.index("[1.0.0.0.1]"))
        self.assertLess(text.index("[1.0.0.0.1]"), text.index("[1.0.0]"))

    def test_release_errors_distinguish_missing_changelog_and_carry_hints(self):
        from mcptoolshop_rnd import release
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)

        with self.assertRaises(release.ReleaseError) as ctx:
            release._updated_changelog_text(root, "## [1.0.0]\n")
        self.assertEqual(ctx.exception.code, "BAD_CHANGELOG")
        self.assertIn("missing CHANGELOG.md", str(ctx.exception))
        self.assertTrue(ctx.exception.hint)

        write(root, "CHANGELOG.md", "# Changelog\n")
        with self.assertRaises(release.ReleaseError) as ctx:
            release._updated_changelog_text(root, "## [1.0.0]\n")
        self.assertIn("has no '## [Unreleased]'", str(ctx.exception))
        self.assertTrue(ctx.exception.hint)

        for fn in (
            lambda: release.parse("1.0.x"),
            lambda: release.bump("1.0.0", "pico"),
            lambda: release.read_version(root),
            lambda: release.add_fragment(root, "x", level="pico"),
            lambda: release.add_fragment(root, "x", today="bad-date"),
            lambda: release.add_fragment(root, "x", today="2026-02-30"),
        ):
            with self.assertRaises(release.ReleaseError) as ctx:
                fn()
            self.assertTrue(ctx.exception.hint, ctx.exception.code)

        write(root, "mcptoolshop_rnd/__init__.py", "no version here\n")
        with self.assertRaises(release.ReleaseError) as ctx:
            release.read_version(root)
        self.assertTrue(ctx.exception.hint)

    def test_questions_in_changelog_and_bad_changelog_encoding(self):
        # F-4b58af86
        from mcptoolshop_rnd import release
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        self.assertIn("questions", release.LIBRARY_DIRS)
        write(
            root,
            "questions/2026-01-10-q1.md",
            "---\nid: 2026-01-10-q1\ntitle: Does FP8 hold?\ndate: 2026-01-10\nstatus: open\nfields: [gpu-computing]\n---\n",
        )
        section = release.changelog_section(
            root,
            "1.0.0.0.1",
            [("A", "questions/2026-01-10-q1.md"), ("D", "questions/2026-01-01-old-q.md")],
            today="2026-01-10",
        )
        self.assertIn("- Added `2026-01-10-q1`: Does FP8 hold?", section)
        self.assertIn("- Removed `2026-01-01-old-q`", section)
        self.assertNotIn("version bump only", section)

        (root / "CHANGELOG.md").write_bytes(b"\xff\xfe")
        for fn in (
            lambda: release._updated_changelog_text(root, section),
            lambda: release._top_released_section(root),
        ):
            with self.assertRaises(release.ReleaseError) as ctx:
                fn()
            self.assertEqual(ctx.exception.code, "BAD_CHANGELOG")
            self.assertTrue(ctx.exception.hint)


class ShimAndMainTests(unittest.TestCase):
    def test_rnd_shim_reload_all_submodules_and_main_entry(self):
        import contextlib
        import importlib
        import io
        import os
        import runpy
        import subprocess
        import sys
        from unittest import mock

        import mcptoolshop_rnd
        import rnd

        reloaded = importlib.reload(rnd)
        self.assertEqual(reloaded.__version__, mcptoolshop_rnd.__version__)
        expected = {
            "abmine", "catalog", "cli", "collect", "datapack", "digest", "frontmatter", "layout",
            "model", "numbers", "probe", "questions", "rawdata", "readouts", "release", "runs",
            "similar", "store", "watch",
        }
        self.assertEqual(set(reloaded._SUBMODULES), expected)
        self.assertEqual(set(reloaded.__all__), {"__version__", *expected})
        for name in expected:
            self.assertIs(getattr(reloaded, name), getattr(mcptoolshop_rnd, name))
            self.assertIs(sys.modules[f"rnd.{name}"], getattr(mcptoolshop_rnd, name))

        # Preserve decoupling: mcptoolshop_rnd modules never import `rnd`.
        pkg_dir = Path(mcptoolshop_rnd.__file__).resolve().parent
        for py_file in pkg_dir.rglob("*.py"):
            src = py_file.read_text(encoding="utf-8")
            self.assertNotRegex(src, r"(?m)^\s*(?:import|from)\s+rnd\b", py_file.name)

        # In-process __main__ execution covers rnd/__main__.py and mcptoolshop_rnd/__main__.py.
        for mod_name in ("rnd", "mcptoolshop_rnd"):
            out = io.StringIO()
            with mock.patch.object(sys, "argv", [mod_name, "--version"]), \
                    contextlib.redirect_stdout(out), \
                    self.assertRaises(SystemExit) as ctx:
                runpy.run_module(mod_name, run_name="__main__")
            self.assertEqual(ctx.exception.code, 0)
            self.assertIn(mcptoolshop_rnd.__version__, out.getvalue())

        # Subprocess boundary: `python -m rnd --version`.
        repo = Path(__file__).resolve().parent.parent
        env = {**os.environ, "PYTHONPATH": str(repo)}
        proc = subprocess.run([sys.executable, "-m", "rnd", "--version"], cwd=repo, env=env,
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn(mcptoolshop_rnd.__version__, proc.stdout)


if __name__ == "__main__":
    unittest.main()
