"""rnd-data: ingest into the public store and its private companion, the blob store, tagging, and verify."""

import contextlib
import io
import json
import os
import re
import shutil
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import layout, rawdata

from .test_cli import CliBase
from .test_rnd import write

TAG = "T5-PRIVATE-" + "DO-NOT-PUBLISH"
TEST_COMMIT = "abcdef1234567890abcdef1234567890abcdef12"
DEFAULT_LICENCE = lambda _rel: "CC-BY-4.0"  # noqa: E731


def rmtree_force(path):
    """Blobs are read-only, and Windows won't delete a read-only file: clear the flag, then delete."""
    def unlock(func, p, _exc):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    shutil.rmtree(path, onerror=unlock)


def make_stores(base: Path):
    public, private, blobs = base / "rnd-data", base / "rnd-data-private", base / "blobs-root"
    write(public, "store.json", json.dumps({"schema": "rnd-data-store/v1"}))
    write(private, "README.md", "# private\n")
    blobs.mkdir()
    return public, private, blobs


def make_receipts(base: Path) -> Path:
    src = base / "receipts"
    write(src, "colab/window1-20261016/outcome.json", json.dumps({"window": "1"}))
    write(src, "colab/window1-20261016/job.log", "ran fine\n")
    write(src, "colab/window1-20261016/try1/outcome.json", json.dumps({"window": "1-try1"}))
    write(src, "colab/window1-20261016/launch.out", "C:/" + "Users/someone/x\n")  # identity
    write(src, "colab/window1-20261016/blind_key.json", "{}")                    # auto: blind
    (src / "colab/window1-20261016/big.bin").write_bytes(b"x" * (rawdata.SMALL_LIMIT + 1))
    write(src, "colab/window2-20261017/notes.txt", "no outcome here\n")
    (src / "colab/window2-20261017/big-copy.bin").write_bytes(b"x" * (rawdata.SMALL_LIMIT + 1))  # same bytes
    write(src, "colab/units-ledger.md", "ledger\n")
    write(src, "commandui/log.txt", "other product\n")
    write(src, "README.txt", "top\n")
    return src


class IngestTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        self.src = make_receipts(self.base)
        env = mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)})
        env.start()
        self.addCleanup(env.stop)
        reasons = {"colab/window1-20261016/launch.out": "identity"}

        def classify(rel):
            return reasons.get(rel) or ("blind" if layout.private_name(rel) else None)
        self.classify = classify

    def ingest(self, **kw):
        kw.setdefault("commit", TEST_COMMIT)
        kw.setdefault("licence_for", DEFAULT_LICENCE)
        return rawdata.ingest_tree(self.src, self.public, self.private, "receipts", self.classify, **kw)

    def manifest(self, rid):
        return json.loads((self.public / "runs" / rid / "manifest.json").read_text(encoding="utf-8"))

    def test_groups_split_and_blobs(self):
        st = self.ingest(link=False, commit="abcdef1")
        ids = sorted(p.parent.name for p in (self.public / "runs").glob("*/manifest.json"))
        self.assertEqual(ids, ["receipts", "receipts--colab", "receipts--colab--window1-20261016",
                               "receipts--colab--window1-20261016--try1", "receipts--colab--window2-20261017",
                               "receipts--commandui"])
        m = self.manifest("receipts--colab--window1-20261016")
        by_path = {f["path"]: f for f in m["files"]}
        self.assertEqual(by_path["launch.out"]["visibility"], "private")
        self.assertIsNone(by_path["launch.out"]["sha256"])        # identity: listed, no hash
        self.assertNotIn("blind_key.json", by_path)               # content reason: counted, not listed
        self.assertEqual(m["private_files"], {"blind": 1})
        self.assertEqual(m["rnd_commit"], "abcdef1")
        self.assertTrue((self.public / "runs/receipts--colab--window1-20261016/files/job.log").is_file())
        self.assertFalse((self.public / "runs/receipts--colab--window1-20261016/files/launch.out").exists())
        self.assertTrue((self.private / "runs/receipts--colab--window1-20261016/launch.out").is_file())
        self.assertEqual(st["blobs_copied"], 1)
        self.assertEqual(st["blobs_present"], 1)                  # the second copy of the same bytes
        self.assertEqual(len(list(self.blobs.glob("blobs/*/*"))), 1)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual({f["reason"] for f in pm["files"]}, {"identity", "blind"})
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

    def test_hardlink_is_the_same_file_and_read_only(self):
        self.ingest(link=True)
        sha = rawdata.sha256_file(self.src / "colab/window1-20261016/big.bin")
        blob = self.blobs / rawdata.blob_rel(sha)
        self.assertTrue(os.path.samefile(blob, self.src / "colab/window1-20261016/big.bin"))
        with self.assertRaises(PermissionError):
            blob.open("ab").write(b"an append through either name")  # the Publisher's case: it must not land

    def test_a_live_tree_is_copied_by_default(self):
        self.ingest()
        sha = rawdata.sha256_file(self.src / "colab/window1-20261016/big.bin")
        blob = self.blobs / rawdata.blob_rel(sha)
        self.assertFalse(os.path.samefile(blob, self.src / "colab/window1-20261016/big.bin"))
        with open(self.src / "colab/window1-20261016/big.bin", "ab") as f:
            f.write(b"appended to the live file")                      # the source keeps working...
        self.assertEqual(rawdata.sha256_file(blob), sha)                 # ...and the blob is untouched
        with self.assertRaises(PermissionError):
            blob.open("ab").write(b"x")

    def test_rerun_is_unchanged_and_a_changed_source_is_refused(self):
        self.ingest(link=False)
        self.assertEqual(self.ingest(link=False)["unchanged"], 6)
        write(self.src, "colab/window1-20261016/job.log", "edited\n")
        with self.assertRaises(rawdata.RawError) as ctx:
            self.ingest(link=False)
        self.assertEqual(ctx.exception.code, "RUN_CHANGED")

    def test_update_replaces_a_changed_run_and_drops_what_it_no_longer_has(self):
        self.ingest(link=False)
        write(self.src, "colab/window1-20261016/job.log", "corrected\n")
        (self.src / "colab/window1-20261016/launch.out").unlink()            # a private file moved away
        st = self.ingest(link=False, update=True)
        self.assertEqual((st["updated"], st["unchanged"]), (1, 5))
        m = self.manifest("receipts--colab--window1-20261016")
        self.assertNotIn("launch.out", {f["path"] for f in m["files"]})
        self.assertEqual((self.public / "runs/receipts--colab--window1-20261016/files/job.log").read_bytes(),
                         (self.src / "colab/window1-20261016/job.log").read_bytes())
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertNotIn("runs/receipts--colab--window1-20261016/launch.out", {f["path"] for f in pm["files"]})
        self.assertFalse((self.private / "runs/receipts--colab--window1-20261016/launch.out").exists())
        self.assertEqual(rawdata.verify(self.public, self.private), [])

    def test_dry_run_writes_nothing(self):
        st = self.ingest(dry_run=True)
        self.assertEqual(st["runs"], 6)
        self.assertFalse((self.public / "runs").exists())
        self.assertFalse((self.private / "manifest.json").exists())

    def test_verify_finds_damage_and_a_published_private_hash(self):
        self.ingest(link=False)
        (self.public / "runs/receipts--colab--window1-20261016/files/job.log").write_text("tampered")
        sha = rawdata.sha256_file(self.src / "colab/window1-20261016/big.bin")
        os.chmod(self.blobs / rawdata.blob_rel(sha), stat.S_IWRITE)  # damage it on purpose
        (self.blobs / rawdata.blob_rel(sha)).write_bytes(b"short")
        mp = self.public / "runs/receipts/manifest.json"
        m = json.loads(mp.read_text())
        m["files"].append({"path": "x", "sha256": "a" * 64, "bytes": 1, "visibility": "private"})
        mp.write_text(json.dumps(m))
        problems = " | ".join(rawdata.verify(self.public, self.private))
        self.assertIn("hash differs", problems)
        self.assertIn("size differs", problems)
        self.assertIn("is private but its hash is published", problems)
        self.assertEqual(rawdata.verify(self.public, run="nope"), ["no run 'nope' in this store"])

    def test_bad_inputs(self):
        with self.assertRaises(rawdata.RawError):
            rawdata.ingest_tree(self.src, self.base / "nowhere", self.private, "r", self.classify)
        with self.assertRaises(rawdata.RawError):
            rawdata.ingest_tree(self.src, self.public, self.private, "r", lambda rel: "secret-ish")
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.store_root(self.public)
            self.assertEqual(ctx.exception.code, "NO_STORE_ROOT")
            write(self.public, "store.local.json", json.dumps({"d": str(self.blobs)}))
            self.assertEqual(rawdata.store_root(self.public), self.blobs)
            write(self.public, "store.local.json", "{bad")
            with self.assertRaises(rawdata.RawError):
                rawdata.store_root(self.public)


class PrivateSourceTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        _, self.private, _ = make_stores(self.base)
        self.src = self.base / "rnd-local"
        write(self.src, "critic-signal/notes.md", "# notes\n")
        write(self.src, "critic-signal/items.jsonl", '{"a": 1}\n')
        write(self.src, "critic-signal/pinned.md", "# pinned\n")
        write(self.src, "projects/repo-scale/PLAN.md", "# the approved plan\n")
        write(self.src, "projects/skip/x.md", "excluded\n")

    def test_reasons_tags_and_pins(self):
        pinned = rawdata.sha256_file(self.src / "critic-signal/pinned.md")[:8]
        classify = lambda rel: None if rel.startswith("projects/repo-scale/") else "item-text"  # noqa: E731
        st = rawdata.ingest_private(self.src, self.private, "rnd-local", classify, pinned_text=f"pin {pinned}",
                                    exclude=("projects/skip",))
        self.assertEqual((st["private"], st["public_skipped"], st["tagged"], st["pinned_untagged"],
                          st["data_untagged"], st["excluded"]), (3, 1, 1, 1, 1, 1))
        m = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        f = {e["path"]: e for e in m["files"]}
        notes = f["private/rnd-local/critic-signal/notes.md"]
        self.assertTrue(notes["tagged"])
        self.assertTrue((self.private / notes["path"]).read_text().startswith(f"<!-- {TAG} -->"))
        self.assertEqual(notes["source_sha256"], rawdata.sha256_file(self.src / "critic-signal/notes.md"))
        self.assertIn("pinned elsewhere", f["private/rnd-local/critic-signal/pinned.md"]["untagged_why"])
        self.assertIn("data file", f["private/rnd-local/critic-signal/items.jsonl"]["untagged_why"])
        self.assertEqual((self.private / "private/rnd-local/critic-signal/items.jsonl").read_bytes(),
                         (self.src / "critic-signal/items.jsonl").read_bytes())
        with self.assertRaises(rawdata.RawError):
            rawdata.ingest_private(self.src, self.private, "rnd-local", classify)
        with self.assertRaises(rawdata.RawError):
            rawdata.ingest_private(self.src, self.private, "other", lambda rel: "nope")
        with self.assertRaises(rawdata.RawError):
            rawdata.ingest_private(self.src, self.base / "nowhere", "x", classify)
        self.assertEqual(rawdata.verify(self.base / "rnd-data", self.private), [])

    def test_the_library_check_reads_the_companion(self):
        lib = self.base / "lib"
        write(lib, "entries/x.md", "# notes\n")  # the untagged original of a tagged private note
        rawdata.ingest_private(self.src, self.private, "rnd-local", lambda rel: "item-text")
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(self.private)}):
            hashes, problem = layout.private_manifest(lib)
        self.assertIsNone(problem)
        self.assertIn(rawdata.sha256_file(self.src / "critic-signal/notes.md"), hashes)


class RawCommandTests(CliBase):
    def setUp(self):
        super().setUp()
        self.public, self.private, self.blobs = make_stores(self.root / "stores")
        self.src = make_receipts(self.root / "in")
        env = mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs), "RND_DATA": str(self.public),
                                           "RND_DATA_PRIVATE": str(self.private)})
        env.start()
        self.addCleanup(env.stop)

    def test_ingest_private_verify_and_where(self):
        from mcptoolshop_rnd import cli
        reasons = write(self.root, "reasons.json", json.dumps({"colab/window1-20261016/launch.out": "identity",
                                                               "commandui/": "unapproved"}))
        rules_file = write(self.root, "rules.json", json.dumps({
            "schema": rawdata.RULES_SCHEMA,
            "default": "unapproved",
            "public": [{"name": "*"}],
            "licences": [{"name": "*", "licence": "CC-BY-4.0"}],
        }))
        with mock.patch.object(cli, "_git_head", return_value=TEST_COMMIT):
            code, out, err = self.run_cli("raw", "ingest", str(self.src), "--prefix", "receipts",
                                          "--reasons", str(reasons), "--rules", str(rules_file), "--dry-run")
            self.assertEqual(code, 0, err)
            self.assertIn("would ingest: runs 6", out)
            code, out, err = self.run_cli("raw", "ingest", str(self.src), "--prefix", "receipts",
                                          "--reasons", str(reasons), "--rules", str(rules_file))
            self.assertEqual(code, 0, err)
        m = json.loads((self.public / "runs/receipts--commandui/manifest.json").read_text())
        self.assertEqual((m["files"], m["private_files"]), ([], {"unapproved": 1}))
        code, out, _ = self.run_cli("raw", "verify", "--deep")
        self.assertEqual(code, 0, out)
        self.assertIn("0 problems", out)
        self.assertIn("as rnd-data:receipts--colab--window1-20261016:job.log", self.run_cli("where", "job.log")[1])
        code, out, _ = self.run_cli("where", "launch.out", "--json")
        self.assertEqual(json.loads(out)[0]["tier"], "T5")
        src2 = self.root / "local"
        write(src2, "a/plan.md", "# plan\n")
        code, out, err = self.run_cli("raw", "private", str(src2), "--as", "rnd-local")
        self.assertEqual(code, 0, err)
        self.assertIn("public_skipped 1", out)
        (self.public / "runs/receipts/files/README.txt").write_text("tampered")
        self.assertEqual(self.run_cli("raw", "verify")[0], 1)

    def test_usage(self):
        self.assertEqual(self.run_cli("raw", "ingest")[0], 2)
        self.assertEqual(self.run_cli("raw", "ingest", str(self.src))[0], 2)
        self.assertEqual(self.run_cli("raw", "private", str(self.src))[0], 2)
        bad = write(self.root, "bad.json", "[1]")
        self.assertEqual(self.run_cli("raw", "ingest", str(self.src), "--prefix", "r", "--reasons", str(bad))[0], 1)
        self.assertEqual(self.run_cli("raw", "ingest", str(self.src), "--prefix", "r", "--reasons", "missing.json")[0], 1)


RULES = Path(__file__).resolve().parent.parent / "docs" / "raw-data-rules" / "receipts.json"


class ReceiptRulesTests(unittest.TestCase):
    """The Publisher's P3 review classes, against the real rules file: each lands where it must."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.src = self.base / "receipts"
        w = "colab/window14b-x-20261019"
        self.files = {
            # must be private
            f"{w}/critic-eval-inputs.tar.gz": "item-text",
            f"{w}/out/items.jsonl": "item-text",
            f"{w}/out/items.jsonl.sha256": "item-text",
            f"{w}/pilot-out.tar": "item-text",
            f"{w}/timing/gw/drafts.jsonl": "item-text",
            f"{w}/midpoint/generations-w0.jsonl": "item-text",
            f"{w}/out/pilot/lesson-T02-plan.json": "item-text",
            "colab/window13t-rescore-20261018/out/rescore/rescore.log": "item-text",
            "colab/window13t-rescore-20261018/rescore-out.tar": "item-text",
            "colab/window13t-rescore-20261018/card-values.json": None,
            "colab/window13t-rescore-20261018/vm_gate.py": None,
            "colab/window13t-rescore-20261018/smoke_window.sh": None,
            "colab/window13t-rescore-20261018/upload/llama-server.gz.part00": None,
            "colab/window13v-rung-critic-eval-a-20261019/card-values.json": None,
            "colab/window13v-rung-critic-eval-a-20261019/out/critic-eval/s0/critic-eval.log": "item-text",
            "colab/window12g-20261017/resume/pilot-w0/granite-4.2-30b.jsonl.sha256": "item-text",
            f"{w}/critic-eval-out.json": "item-text",
            f"{w}/job-with-checkpoints.log": "item-text",
            # public by the Director's ruling (2026-10-19): R&D's benchmark data; held-out there is a calibration split
            "verifier-gold/README.md": None,
            "verifier-gold/reasoning-prs-2026-10-08.jsonl": None,
            "colab/window7b-20261017/known-answer-v1.jsonl": None,
            f"{w}/blind_key.json": "blind",
            "commandui/wack-report.xml": "unapproved",
            f"{w}/notes.md": "unapproved",
            f"{w}/launch.out": "identity",
            # public
            f"{w}/outcome.json": None,
            f"{w}/gate.jsonl": None,
            f"{w}/job.log": None,
            f"{w}/launch.sh": None,
            f"{w}/upload/llama-server.gz.part00": None,
            "colab/units-ledger.md": None,
        }
        for rel in self.files:
            body = "plain\n"
            if rel.endswith("job-with-checkpoints.log"):
                body = "step 1\nCALL_CHECKPOINT H4sIAAAA...\n"
            write(self.src, rel, body)
        self.rules = rawdata.load_rules(RULES)
        self.classify, self.licence_for = rawdata.rules_classifier(self.rules, self.src,
                                                                   {f"{w}/launch.out": "identity"})

    def test_every_class_lands_where_it_must(self):
        got = {rel: self.classify(rel) for rel in self.files}
        self.assertEqual(got, self.files)

    def test_licences_and_run_kinds(self):
        self.assertEqual(self.licence_for("colab/w/upload/llama-server.gz"), "MIT (llama.cpp, commit 620d2225)")
        # The Director's ruling (2026-10-19): rnd-data is licensed like rnd. First match wins.
        self.assertEqual(self.licence_for("colab/w/job.log"), "CC-BY-4.0")
        self.assertEqual(self.licence_for("colab/w/launch.sh"), "MIT")
        self.assertEqual(self.licence_for("colab/w/scripts/collect.py"), "MIT")
        self.assertTrue(self.licence_for("verifier-gold/reasoning-prs-2026-10-08.jsonl").startswith("CC-BY-4.0 (the code"))
        self.assertEqual(self.licence_for("verifier-gold/build.py"), "MIT")  # a script stays MIT, above the gold rule
        public, private, blobs = make_stores(self.base)
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(blobs)}):
            rawdata.ingest_tree(self.src, public, private, "receipts", self.classify, licence_for=self.licence_for,
                                link=False, commit=TEST_COMMIT)
        kinds = {p.parent.name: json.loads(p.read_text())["kind"] for p in (public / "runs").glob("*/manifest.json")}
        self.assertEqual(kinds["receipts--colab--window14b-x-20261019"], "run")
        self.assertEqual(kinds["receipts--verifier-gold"], "collection")
        m = json.loads((public / "runs/receipts--colab--window14b-x-20261019/manifest.json").read_text())
        public_paths = {f["path"] for f in m["files"] if f["visibility"] == "public"}
        self.assertEqual(public_paths, {"outcome.json", "gate.jsonl", "job.log", "launch.sh",
                                        "upload/llama-server.gz.part00"})
        self.assertEqual({f["path"]: f["licence"] for f in m["files"]}["upload/llama-server.gz.part00"],
                         "MIT (llama.cpp, commit 620d2225)")
        self.assertEqual(rawdata.verify(public, private), [])

    def test_bad_rules_are_refused(self):
        for bad in ({"schema": "x"}, {"schema": rawdata.RULES_SCHEMA, "default": "nope"},
                    {"schema": rawdata.RULES_SCHEMA, "default": "unapproved", "public": [{"why": "no pattern"}]}):
            p = write(self.base, "r.json", json.dumps(bad))
            with self.assertRaises(rawdata.RawError):
                rawdata.load_rules(p)
        with self.assertRaises(rawdata.RawError):
            rawdata.load_rules(self.base / "missing.json")

    def test_a_marker_split_across_chunks_is_found(self):
        p = self.base / "big.log"
        with mock.patch.object(rawdata, "_has_marker", wraps=rawdata._has_marker):
            p.write_bytes(b"x" * ((8 << 20) - 5) + b"CALL_CHECKPOINT")
            self.assertTrue(rawdata._has_marker(p, b"CALL_CHECKPOINT"))
            p.write_bytes(b"x" * ((8 << 20) + 10))
            self.assertFalse(rawdata._has_marker(p, b"CALL_CHECKPOINT"))


class PublicOnlyAndRelicenseTests(unittest.TestCase):
    """What a public clone (CI) can check, and reapplying a rules file's licences in place."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        self.src = make_receipts(self.base)
        self.reasons = {"colab/window1-20261016/launch.out": "identity"}
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            rawdata.ingest_tree(self.src, self.public, self.private, "receipts", self.classify,
                                commit=TEST_COMMIT, licence_for=lambda _rel: "MIT")

    def classify(self, rel):
        return self.reasons.get(rel) or ("blind" if layout.private_name(rel) else None)

    def verify(self, **kw):
        """As a public clone sees it: no blob store configured."""
        skipped = {}
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            return rawdata.verify(self.public, self.private, public_only=True, skipped=skipped, **kw), skipped

    def test_a_clean_clone_passes_and_counts_what_it_skipped(self):
        problems, skipped = self.verify()
        self.assertEqual(problems, [])
        self.assertEqual(skipped, {"d": 2})  # the two big files, both blobs
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            self.assertIn("no root for store 'd'", " ".join(rawdata.verify(self.public, self.private)))

    def test_it_still_rehashes_git_copies(self):
        (self.public / "runs/receipts--colab--window1-20261016/files/job.log").write_text("tampered")
        self.assertIn("hash differs", " ".join(self.verify()[0]))

    def test_the_tree_rules(self):
        write(self.public, "runs/receipts/files/stray.txt", "named by no manifest\n")
        write(self.public, "runs/receipts--colab/files/note.md", "<!-- " + TAG + " -->\nprivate\n")
        write(self.public, "site/sealed_answers.json", "{}")
        write(self.public, "SECURITY.md", "Report a file carrying " + TAG + ".\n")  # a page naming the tag is fine
        mp = self.public / "runs/receipts/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["licence_note"] = "copied from C:/" + "Users/someone/run"
        mp.write_text(json.dumps(m), encoding="utf-8")
        problems = " | ".join(self.verify()[0])
        self.assertIn("runs/receipts/files/stray.txt: under runs/ but named by no manifest", problems)
        self.assertIn("runs/receipts--colab/files/note.md: carries the private tag", problems)
        self.assertIn("site/sealed_answers.json: the name looks private", problems)
        self.assertIn("runs/receipts/manifest.json:1: a drive or machine path", problems)
        self.assertIn("runs/receipts/manifest.json:1: a home-directory path", problems)
        self.assertNotIn("SECURITY.md", problems)

    def test_one_run_scopes_the_tree_rules_to_that_run(self):
        write(self.public, "runs/receipts/files/stray.txt", "x\n")
        write(self.public, "runs/receipts--colab/files/other_stray.txt", "x\n")
        write(self.public, "site/sealed_answers.json", "{}")
        probs = self.verify(run="receipts")[0]
        self.assertEqual(len(probs), 1)
        self.assertEqual(getattr(probs[0], "rule", ""), "UNNAMED_FILE")
        self.assertIn("runs/receipts/files/stray.txt", probs[0])

    def test_relicense_changes_only_the_licence_field(self):
        before = {p: p.read_bytes() for p in (self.public / "runs").rglob("*") if p.is_file()}
        rules = rawdata.load_rules(RULES)
        dry = rawdata.relicense(self.public, rules, "receipts", dry_run=True)
        self.assertEqual({p: p.read_bytes() for p in before}, before)  # a dry run writes nothing
        st = rawdata.relicense(self.public, rules, "receipts")
        self.assertEqual(st, dry)
        self.assertGreater(st["files_changed"], 0)
        for p, old in before.items():
            if p.name != "manifest.json":
                self.assertEqual(p.read_bytes(), old)  # no data file is touched
                continue
            a, b = json.loads(old), json.loads(p.read_bytes())
            for e in b["files"]:
                if e["visibility"] != "public":
                    self.assertIsNone(e["licence"])  # a private entry stays null
            for e in a["files"] + b["files"]:
                if e["visibility"] == "public":
                    e["licence"] = None
            self.assertEqual(a, b)  # nothing else changed
        m = json.loads((self.public / "runs/receipts--colab--window1-20261016/manifest.json").read_text())
        self.assertEqual({f["path"]: f["licence"] for f in m["files"]}["job.log"], "CC-BY-4.0")
        self.assertEqual(rawdata.relicense(self.public, rules, "receipts")["files_changed"], 0)  # idempotent
        self.assertEqual(self.verify()[0], [])
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.relicense(self.public, rules, "nothing-here")
        self.assertEqual(ctx.exception.code, "NO_RUNS")

    def test_an_ingest_after_relicense_is_unchanged(self):
        rules = rawdata.load_rules(RULES)
        rawdata.relicense(self.public, rules, "receipts")
        _, licence_for = rawdata.rules_classifier(rules, self.src, {})
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            st = rawdata.ingest_tree(self.src, self.public, self.private, "receipts", self.classify,
                                     licence_for=licence_for, commit=TEST_COMMIT)
        self.assertEqual(st["unchanged"], 6)


class RawPublicOnlyCommandTests(CliBase):
    def setUp(self):
        super().setUp()
        self.public, self.private, self.blobs = make_stores(self.root / "stores")
        src = make_receipts(self.root / "in")
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            rawdata.ingest_tree(src, self.public, self.private, "receipts",
                                lambda rel: "identity" if rel.endswith("launch.out")  # it holds a home path
                                else ("blind" if layout.private_name(rel) else None),
                                commit=TEST_COMMIT, licence_for=lambda _rel: "MIT")
        env = mock.patch.dict(os.environ, {"RND_DATA": str(self.public), "RND_DATA_PRIVATE": str(self.private)})
        env.start()
        self.addCleanup(env.stop)

    def test_verify_public_only_and_relicense(self):
        code, out, err = self.run_cli("raw", "verify", "--public-only")
        self.assertEqual(code, 0, err)
        self.assertIn("verified rnd-data, public only (copies skipped: 2 in store d): 0 problems", out)
        self.assertEqual(self.run_cli("raw", "verify", "--public-only", "--deep")[0], 2)
        code, _, err = self.run_cli("raw", "verify", "--public-only", "--require-private")
        self.assertEqual(code, 2)
        self.assertIn("RAW_USAGE", err)
        code, out, err = self.run_cli("raw", "relicense", "--rules", str(RULES), "--prefix", "receipts", "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertIn("would relicense: manifests 6", out)
        code, out, err = self.run_cli("raw", "relicense", "--rules", str(RULES), "--prefix", "receipts")
        self.assertEqual(code, 0, err)
        self.assertIn("relicensed: manifests 6", out)
        self.assertEqual(self.run_cli("raw", "relicense", "--prefix", "receipts")[0], 2)
        self.assertEqual(self.run_cli("raw", "relicense", "--rules", str(RULES), "--prefix", "none")[0], 1)

    def test_verify_run_flag_catches_privacy_defect_and_exits_one(self):
        run_id = "receipts--colab--window1-20261016"
        p = self.public / f"runs/{run_id}/files/job.log"
        p.write_text("ok\ncd /home/secretuser/work\n", encoding="utf-8")
        mp = self.public / f"runs/{run_id}/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        sha = rawdata.sha256_file(p)
        for f in m["files"]:
            if f["path"] == "job.log":
                f["sha256"], f["bytes"] = sha, p.stat().st_size
        for c in m["copies"]:
            if c["location"] == f"runs/{run_id}/files/job.log":
                c["sha256"] = sha
        mp.write_text(json.dumps(m), encoding="utf-8")

        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            code, out, err = self.run_cli("raw", "verify", "--run", run_id, "--json")
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertEqual(data["schema"], "rnd-data-verify/v1")
        self.assertIn("HOME_PATH", {item["rule"] for item in data["problems"]})
        self.assertNotIn("secretuser", out + err)

        code_pub, out_pub, err_pub = self.run_cli("raw", "verify", "--public-only", "--run", run_id)
        self.assertEqual(code_pub, 1)
        self.assertIn("a home-directory path", err_pub)
        self.assertNotIn("secretuser", out_pub + err_pub)


class RawWithoutLibraryTests(unittest.TestCase):
    """rnd-data's CI installs rnd and runs `rnd raw verify --public-only` in an rnd-data checkout, with no library."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        src = make_receipts(self.base)
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            rawdata.ingest_tree(src, self.public, self.private, "receipts",
                                lambda rel: "identity" if rel.endswith("launch.out")  # it holds a home path
                                else ("blind" if layout.private_name(rel) else None),
                                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)

    def main(self, *argv, env=None):
        from mcptoolshop_rnd import cli
        out, err = io.StringIO(), io.StringIO()
        clean = {k: v for k, v in os.environ.items()
                 if k not in ("RND_ROOT", "RND_DATA", "RND_DATA_PRIVATE", "RND_DATA_STORE_D")}
        with mock.patch.object(cli, "ROOT", None), mock.patch.dict(os.environ, {**clean, **(env or {})}, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_raw_runs_on_rnd_data_alone(self):
        code, out, err = self.main("raw", "verify", "--public-only", env={"RND_DATA": str(self.public)})
        self.assertEqual(code, 0, err)
        self.assertIn("public only (copies skipped: 2 in store d): 0 problems", out)
        code, out, err = self.main("raw", "verify", "--public-only", "--public", str(self.public))
        self.assertEqual(code, 0, err)
        # The full check finds the companion beside the store, and still needs the blob store's root.
        code, out, err = self.main("raw", "verify", env={"RND_DATA": str(self.public), "RND_DATA_STORE_D": str(self.blobs)})
        self.assertEqual(code, 0, err)
        self.assertIn("verified rnd-data and rnd-data-private: 0 problems", out)

    def test_the_companion_can_be_named_without_a_library(self):
        moved = self.base / "elsewhere" / "rnd-data-private"
        shutil.move(str(self.private), str(moved))                       # no longer beside the store
        env = {"RND_DATA": str(self.public), "RND_DATA_STORE_D": str(self.blobs)}
        code, out, err = self.main("raw", "verify", env={**env, "RND_DATA_PRIVATE": str(moved)})
        self.assertEqual(code, 0, err)
        self.assertIn("verified rnd-data and rnd-data-private: 0 problems", out)
        code, out, err = self.main("raw", "verify", "--private", str(moved), env=env)
        self.assertEqual(code, 0, err)
        self.assertIn("and rnd-data-private", out)
        code, out, err = self.main("raw", "verify", env=env)              # beside the store: not there now
        self.assertEqual(code, 0, err)
        self.assertIn("verified rnd-data: 0 problems", out)

    def test_explicit_or_required_private_fails_closed(self):
        moved = self.base / "elsewhere" / "rnd-data-private"
        shutil.move(str(self.private), str(moved))
        missing = self.base / "does-not-exist"
        env = {"RND_DATA": str(self.public), "RND_DATA_STORE_D": str(self.blobs)}

        # --private pointing to a missing path fails closed (text and --json)
        code, out, err = self.main("raw", "verify", "--private", str(missing), env=env)
        self.assertEqual(code, 1)
        self.assertIn("is missing", err)
        code, out, _ = self.main("raw", "verify", "--private", str(missing), "--json", env=env)
        self.assertEqual(code, 1)
        d = json.loads(out)
        self.assertEqual(d["schema"], "rnd-data-verify/v1")
        self.assertFalse(d["ok"])
        self.assertEqual(d["problems"], [{"rule": "MISSING_PRIVATE", "where": "private"}])

        # $RND_DATA_PRIVATE pointing to a missing path fails closed
        code, out, _ = self.main("raw", "verify", "--json", env={**env, "RND_DATA_PRIVATE": str(missing)})
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["problems"], [{"rule": "MISSING_PRIVATE", "where": "private"}])

        # --require-private fails when sibling rnd-data-private is absent
        code, out, _ = self.main("raw", "verify", "--require-private", "--json", env=env)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["problems"], [{"rule": "MISSING_PRIVATE", "where": "private"}])

        # --private or --require-private fails when manifest.json is missing inside an otherwise valid private dir
        no_manifest = self.base / "private-no-manifest"
        write(no_manifest, "README.md", "# private\n")
        code, out, _ = self.main("raw", "verify", "--private", str(no_manifest), "--json", env=env)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["problems"], [{"rule": "MISSING_PRIVATE_MANIFEST", "where": "private"}])
        code, out, _ = self.main("raw", "verify", "--require-private", "--private", str(no_manifest), "--json", env=env)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["problems"], [{"rule": "MISSING_PRIVATE_MANIFEST", "where": "private"}])

        # --require-private succeeds when companion and manifest.json exist
        code, out, err = self.main("raw", "verify", "--require-private", "--private", str(moved), env=env)
        self.assertEqual(code, 0, err)
        self.assertIn("verified rnd-data and rnd-data-private: 0 problems", out)

        # Corrupt private manifest.json fails closed with BAD_MANIFEST
        (moved / "manifest.json").write_text("{broken", encoding="utf-8")
        code, out, _ = self.main("raw", "verify", "--require-private", "--private", str(moved), "--json", env=env)
        self.assertEqual(code, 1)
        self.assertIn("BAD_MANIFEST", {p["rule"] for p in json.loads(out)["problems"]})

        # --public-only + --require-private exits with usage code 2
        code, _, err = self.main("raw", "verify", "--public-only", "--require-private", env=env)
        self.assertEqual(code, 2)
        self.assertIn("RAW_USAGE", err)

    def test_without_a_named_store_it_still_needs_a_library(self):
        code, _, err = self.main("raw", "verify", "--public-only")
        self.assertEqual(code, 2)
        self.assertIn("NO_LIBRARY", err)
        self.assertEqual(self.main("stats", env={"RND_DATA": str(self.public)})[0], 2)  # only raw is exempt


class ProtectionRoundOneTests(unittest.TestCase):
    """Argon's rnd-data protection audit, round 1 (F1-F4): each rule fails on its planted defect, and only there."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        src = make_receipts(self.base)
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            rawdata.ingest_tree(src, self.public, self.private, "receipts",
                                lambda rel: "identity" if rel.endswith("launch.out")  # it holds a home path
                                else ("blind" if layout.private_name(rel) else None),
                                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.run_dir = self.public / "runs/receipts--colab--window1-20261016"

    def problems(self):
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            return " | ".join(rawdata.verify(self.public, self.private, public_only=True))

    def plant_named(self, inner, body):
        """A file under runs/ that its manifest names, so only the planted rule can fire."""
        data = body if isinstance(body, bytes) else body.encode()
        p = self.run_dir / "files" / inner
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        mp = self.run_dir / "manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        sha = rawdata.sha256_file(p)
        m["files"].append({"path": inner, "sha256": sha, "bytes": len(data), "tier": "T4", "licence": "CC-BY-4.0",
                           "visibility": "public"})
        m["copies"].append({"sha256": sha, "store": "rnd-data", "location": f"runs/{m['id']}/files/{inner}"})
        mp.write_text(json.dumps(m), encoding="utf-8")
        return f"runs/{m['id']}/files/{inner}"

    def test_clean_store_passes(self):
        self.assertEqual(self.problems(), "")

    def test_home_path_patterns(self):
        u = "Users"  # built in parts, so the studio's identity scan doesn't take these probes for a leak
        hit = ["C:\\" + u + "\\bob\\x", "C:/" + u + "/bob/x", "c:\\\\" + u.lower() + "\\\\bob", "/c/" + u + "/bob/x",
               "/mnt/c/" + u + "/bob/x", "/" + u + "/bob/x", "/home/bob/x", "cd /home/bob && ls"]
        miss = ["/root/x", "/content/x", "/workspace/x", "E:/AI/x", "/mnt/e/AI/Publisher/x",
                "https://github.com/users/bob", "https://site.org/home/page", "a home/bob note", "see /home/ alone"]
        for t in hit:
            self.assertTrue(layout.HOME_PATH_RE.search(t), t)
        for t in miss:
            self.assertFalse(layout.HOME_PATH_RE.search(t), t)

    def test_f1_a_content_marker_under_runs(self):
        rel = self.plant_named("job2.log", "step\nCALL_CHECKPOINT H4sIAAAA...\n")
        self.assertIn(f"{rel}: carries a content marker (CALL_CHECKPOINT)", self.problems())

    def test_f1_the_rules_files_markers_are_all_in_the_package(self):
        rules = rawdata.load_rules(RULES)
        self.assertTrue({m["marker"] for m in rules.get("content_markers", [])} <= set(layout.CONTENT_MARKERS))

    def test_f2_copies_may_not_carry_a_private_hash_or_place(self):
        mp = self.run_dir / "manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["copies"].append({"sha256": "b" * 64, "store": "rnd-data-private", "location": "runs/x/launch.out"})
        m["copies"].append({"sha256": "c" * 64, "store": "d", "location": "blobs/cc/" + "c" * 64})
        m["copies"].append({"sha256": m["copies"][0]["sha256"], "store": "d",
                            "location": f"runs/{m['id']}/files/launch.out"})  # the identity entry's path
        mp.write_text(json.dumps(m), encoding="utf-8")
        got = self.problems()
        self.assertIn("names the private companion", got)
        self.assertIn("carries a hash that isn't a public file's", got)
        self.assertIn("points at a private entry's path", got)
        self.assertNotIn("b" * 64, got)  # never print a hash

    def test_f3_an_oversized_git_file_and_the_tag_anywhere(self):
        rel = self.plant_named("big.json", b"x" * (rawdata.SMALL_LIMIT + 1))
        write(self.public, "notes.json", '{"tier": "' + TAG + '"}')           # outside runs/, innocent name
        write(self.public, "README.md", "Files carrying " + TAG + " are refused.\n")  # an explaining page
        got = self.problems()
        self.assertIn(f"{rel}: over 256 KB in git", got)
        self.assertIn("notes.json: carries the private tag", got)
        self.assertNotIn("README.md", got)

    def test_f4_home_paths_everywhere_drive_paths_outside_raw_files(self):
        home = self.plant_named("smoke.log", "ok\ncd /home/someone/run\n")
        drive_raw = self.plant_named("launch2.out", "copied to /mnt/e/AI/receipts/x\n")
        write(self.public, "site/src/content/docs/handbook/x.md", "see E:/AI/rnd-data\n")
        sp = self.public / "store.json"
        sp.write_text(json.dumps({"schema": "rnd-data-store/v1", "root": "D:/rnd-data"}), encoding="utf-8")
        got = self.problems()
        self.assertIn(f"{home}:2: a home-directory path", got)
        self.assertNotIn("someone", got)                                    # never print the match
        self.assertNotIn(drive_raw, got)                                     # a raw log may show a drive path
        self.assertIn("site/src/content/docs/handbook/x.md:1: a drive or machine path", got)
        self.assertIn("store.json:1: a drive or machine path", got)

    def test_share_paths_and_escaped_backslashes(self):
        bs = "\\"
        share = " " + bs * 2 + "fs01.corp" + bs + "data$" + bs + "x"
        jq = '"' + bs * 2 + "(.sha256)  " + bs * 2 + '(.location)"'
        self.assertTrue(layout.MACHINE_PATH_RE.search(share))
        self.assertFalse(layout.MACHINE_PATH_RE.search(jq))  # rnd-data's site-config jq example, a false positive before

    def test_an_unreadable_file_has_no_lines(self):
        self.assertEqual(rawdata._lines_matching(self.base / "gone.log", layout.HOME_PATH_RE), [])

    def test_all_seven_public_tree_rules_fail_in_both_public_only_and_full_verify(self):
        self.plant_named("home.log", "cd /home/alice/project\n")
        self.plant_named("tagged.txt", "<!-- " + TAG + " -->\n")
        self.plant_named("marker.log", "CALL_CHECKPOINT H4sIAAAA\n")
        self.plant_named("oversize.bin", b"x" * (rawdata.SMALL_LIMIT + 1))
        write(self.public, "runs/receipts/files/stray.txt", "unnamed\n")
        write(self.public, "site/sealed_answers.json", "{}")
        write(self.public, "site/src/content/docs/handbook/path.md", "see E:/AI/rnd-data\n")

        expected = {"HOME_PATH", "PRIVATE_TAG", "CONTENT_MARKER", "PRIVATE_NAME",
                    "MACHINE_PATH", "OVERSIZE_GIT_FILE", "UNNAMED_FILE"}

        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            pub_probs = rawdata.verify(self.public, self.private, public_only=True)
        pub_rules = {getattr(p, "rule", "") for p in pub_probs}
        self.assertTrue(expected <= pub_rules, pub_rules)
        self.assertNotIn("alice", " | ".join(pub_probs))

        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            full_probs = rawdata.verify(self.public, self.private, public_only=False)
        full_rules = {getattr(p, "rule", "") for p in full_probs}
        self.assertTrue(expected <= full_rules, full_rules)
        self.assertNotIn("alice", " | ".join(full_probs))


class VerifyJsonTests(CliBase):
    """`rnd raw verify --json`: the shape rnd-data's verifier shares (counts, the checked list, {rule, where})."""

    def setUp(self):
        super().setUp()
        self.public, self.private, self.blobs = make_stores(self.root / "stores")
        src = make_receipts(self.root / "in")
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            rawdata.ingest_tree(src, self.public, self.private, "receipts",
                                lambda rel: "identity" if rel.endswith("launch.out")
                                else ("blind" if layout.private_name(rel) else None),
                                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        env = mock.patch.dict(os.environ, {"RND_DATA": str(self.public), "RND_DATA_PRIVATE": str(self.private)})
        env.start()
        self.addCleanup(env.stop)

    def json_run(self, *extra):
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            code, out, err = self.run_cli("raw", "verify", "--public-only", "--json", *extra)
        return code, json.loads(out)

    def test_a_clean_store(self):
        code, d = self.json_run()
        self.assertEqual(code, 0)
        self.assertEqual((d["schema"], d["ok"], d["public_only"]), ("rnd-data-verify/v1", True, True))
        self.assertEqual(d["counts"]["manifests"], 6)
        self.assertEqual(d["counts"]["public_git_files"], len(d["checked"]))
        self.assertEqual(d["checked"], sorted(d["checked"]))
        self.assertEqual(d["counts"]["declared_blobs_checked"], 0)
        self.assertEqual(d["skipped"], {"d": 2})
        self.assertEqual(d["problems"], [])

    def test_problems_carry_rule_and_redacted_place(self):
        (self.public / "runs/receipts--colab--window1-20261016/files/job.log").write_text("tampered")
        write(self.public, "runs/receipts/files/stray.txt", "x\n")
        mp = self.public / "runs/receipts/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["files"].append({"path": "secret-name.json", "sha256": "e" * 64, "bytes": 1, "visibility": "private"})
        mp.write_text(json.dumps(m), encoding="utf-8")
        code, d = self.json_run()
        self.assertEqual(code, 1)
        got = {(p["rule"], p["where"]) for p in d["problems"]}
        self.assertIn(("HASH_DIFFERS", "runs/receipts--colab--window1-20261016/files/job.log"), got)
        self.assertIn(("UNNAMED_FILE", "runs/receipts/files/stray.txt"), got)
        self.assertIn(("PRIVATE_HASH", f"receipts/files[{len(m['files']) - 1}]"), got)
        text = json.dumps(d["problems"])
        self.assertNotIn("e" * 64, text)            # never a hash
        self.assertNotIn("secret-name", text)       # never a private entry's name

    def test_the_full_check_counts_blobs(self):
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            code, out, err = self.run_cli("raw", "verify", "--json")
        d = json.loads(out)
        self.assertEqual(code, 0, err)
        self.assertEqual(d["counts"]["declared_blobs_checked"], 2)
        self.assertFalse(d["public_only"])

    def test_a_missing_store_root_is_a_coded_problem(self):
        with mock.patch.dict(os.environ, {}):
            os.environ.pop("RND_DATA_STORE_D", None)
            code, out, _ = self.run_cli("raw", "verify", "--json")
        d = json.loads(out)
        self.assertEqual(code, 1)
        self.assertIn("NO_STORE_ROOT", {p["rule"] for p in d["problems"]})
        self.assertIn("counts", d)

    def test_one_missing_run(self):
        code, d = self.json_run("--run", "nope")
        self.assertEqual((code, d["problems"]), (1, [{"rule": "NO_RUN", "where": "nope"}]))
        # F-e2d4a8d1: NO_RUN JSON output includes counts and checked keys
        self.assertEqual(d["counts"], {"manifests": 0, "public_git_files": 0, "declared_blobs_checked": 0})
        self.assertEqual(d["checked"], [])

    def test_every_damage_class_has_its_rule(self):
        blobs = sorted(self.blobs.glob("blobs/*/*"))
        os.chmod(blobs[0], stat.S_IREAD | stat.S_IWRITE)  # Linux: write-only would make --deep unable to read it
        blobs[0].write_bytes(b"y" * blobs[0].stat().st_size)          # same size, wrong bytes: only --deep sees it
        mp = self.public / "runs/receipts--colab--window2-20261017/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["copies"].append({"sha256": m["copies"][0]["sha256"], "store": "d", "location": "blobs/00/" + "0" * 64})
        mp.write_text(json.dumps(m), encoding="utf-8")
        (self.public / "runs/receipts--colab--window1-20261016/files/job.log").unlink()
        (self.public / "runs/receipts--commandui/manifest.json").write_text("{broken")
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)}):
            code, out, _ = self.run_cli("raw", "verify", "--json", "--deep")
        rules = {p["rule"] for p in json.loads(out)["problems"]}
        self.assertEqual(code, 1)
        self.assertTrue({"BAD_MANIFEST", "MISSING", "BLOB_MISSING", "HASH_DIFFERS"} <= rules, rules)


class HardeningTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        env = mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)})
        env.start()
        self.addCleanup(env.stop)

    def test_update_drops_orphan_private_blob_copies_and_stages_atomically(self):
        src = self.base / "src"
        write(src, "run1/outcome.json", '{"w": 1}\n')
        big_priv = src / "run1" / "big_blind.bin"
        big_priv.write_bytes(b"p" * (rawdata.SMALL_LIMIT + 10))
        write(src, "run2/outcome.json", '{"w": 2}\n')

        def classify(rel):
            return "blind" if rel.endswith("big_blind.bin") else None

        rawdata.ingest_tree(src, self.public, self.private, "rec", classify, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm1 = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pm1["copies"]), 1)

        # Drop big_blind.bin and update: orphan copy in store 'd' must be removed
        big_priv.unlink()
        write(src, "run1/outcome.json", '{"w": 1, "v": 2}\n')
        rawdata.ingest_tree(src, self.public, self.private, "rec", classify, update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm2 = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(pm2["files"], [])
        self.assertEqual(pm2["copies"], [])
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

        # Atomic staging: if run2 fails RUN_CHANGED (or COPY_HASH), run1 is not partially committed
        src2 = self.base / "src2"
        write(src2, "g1/a.txt", "a\n")
        write(src2, "g2/b.txt", "b\n")
        rawdata.ingest_tree(src2, self.public, self.private, "stage", lambda r: None, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        write(src2, "g1/a.txt", "a2\n")
        write(src2, "g2/b.txt", "b2\n")
        m1_before = (self.public / "runs/stage--g1/manifest.json").read_bytes()
        with mock.patch.object(rawdata, "_stage_copy", side_effect=[
            self.public / "runs/stage--g1/files/a.txt.tmp",
            rawdata.RawError("COPY_HASH", "simulated hash mismatch"),
        ]):
            # Ensure clean temp file for first call before second raises
            (self.public / "runs/stage--g1/files/a.txt.tmp").write_text("a2\n", encoding="utf-8")
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_tree(src2, self.public, self.private, "stage", lambda r: None, update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
            self.assertEqual(ctx.exception.code, "COPY_HASH")
        self.assertEqual((self.public / "runs/stage--g1/manifest.json").read_bytes(), m1_before)
        self.assertFalse((self.public / "runs/stage--g1/files/a.txt.tmp").exists())

    def test_readonly_windows_files_do_not_break_tmp_copy_or_update(self):
        src = self.base / "ro_src"
        write(src, "r1/outcome.json", '{"ok": 1}\n')
        write(src, "r1/blind_ro.txt", "secret\n")
        big = src / "r1" / "big.bin"
        big.write_bytes(b"z" * (rawdata.SMALL_LIMIT + 5))
        for p in (src / "r1/outcome.json", src / "r1/blind_ro.txt", big):
            os.chmod(p, stat.S_IREAD)

        # Pre-plant a read-only .tmp blob file
        sha = rawdata.sha256_file(big)
        blob_tmp = (self.blobs / rawdata.blob_rel(sha)).with_name(sha + ".tmp")
        blob_tmp.parent.mkdir(parents=True, exist_ok=True)
        blob_tmp.write_bytes(b"stale")
        os.chmod(blob_tmp, stat.S_IREAD)

        rawdata.ingest_tree(src, self.public, self.private, "ro", lambda r: "blind" if "blind" in r else None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        # Git copies must be writable even when source was read-only
        copied_pub = self.public / "runs/ro--r1/files/outcome.json"
        self.assertTrue(copied_pub.stat().st_mode & stat.S_IWRITE)

        # _copy_checked on hash mismatch leaves no corrupt dst
        dst = self.base / "dst.txt"
        with self.assertRaises(rawdata.RawError):
            rawdata._copy_checked(src / "r1/outcome.json", dst, "0" * 64)
        self.assertFalse(dst.exists())

        # Read-only existing files in public/private unlink cleanly on update=True
        os.chmod(copied_pub, stat.S_IREAD)
        priv_copy = self.private / "runs/ro--r1/blind_ro.txt"
        os.chmod(priv_copy, stat.S_IREAD)
        os.chmod(src / "r1/outcome.json", stat.S_IREAD | stat.S_IWRITE)
        (src / "r1/outcome.json").write_text('{"ok": 2}\n', encoding="utf-8")
        os.chmod(src / "r1/blind_ro.txt", stat.S_IREAD | stat.S_IWRITE)
        (src / "r1/blind_ro.txt").unlink()
        rawdata.ingest_tree(src, self.public, self.private, "ro", lambda r: "blind" if "blind" in r else None,
                            update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertFalse(priv_copy.exists())

    def test_path_traversal_and_bad_prefixes_are_refused(self):
        src = self.base / "in"
        write(src, "a.txt", "ok\n")
        for bad in ("../evil", "a/b", "C:evil", ".."):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_tree(src, self.public, self.private, bad, lambda r: None)
            self.assertEqual(ctx.exception.code, "BAD_NAME")
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_private(src, self.private, bad, lambda r: "item-text")
            self.assertEqual(ctx.exception.code, "BAD_NAME")

        outside = self.base / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        sha = rawdata.sha256_file(outside)
        m_dir = self.public / "runs" / "bad-run"
        m_dir.mkdir(parents=True)
        (m_dir / "manifest.json").write_text(json.dumps({
            "schema": rawdata.RUN_SCHEMA, "id": "bad-run", "files": [{"path": "x", "sha256": sha, "bytes": 6, "visibility": "public"}],
            "copies": [{"sha256": sha, "store": "rnd-data", "location": "../../outside.txt"}],
        }), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertIn("BAD_PATH", {getattr(p, "rule", "") for p in probs})

    def test_rules_and_verify_handle_malformed_inputs(self):
        for bad in ([], {"schema": rawdata.RULES_SCHEMA, "default": "unapproved", "content_markers": [{"marker": "", "reason": "item-text"}]},
                    {"schema": rawdata.RULES_SCHEMA, "default": "unapproved", "licences": [{"name": "*.py"}]}):
            p = write(self.base, "bad_rules.json", json.dumps(bad))
            with self.assertRaises(rawdata.RawError):
                rawdata.load_rules(p)
        self.assertFalse(rawdata._has_marker(self.base / "missing.bin", b"X"))
        self.assertFalse(rawdata._has_marker(self.base / "missing.bin", b""))

        m_dir = self.public / "runs" / "malformed"
        m_dir.mkdir(parents=True)
        (m_dir / "manifest.json").write_text(json.dumps({"id": "malformed", "files": ["bad"], "copies": [{}]}),
                                             encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertIn("BAD_MANIFEST", {getattr(p, "rule", "") for p in probs})
        self.assertTrue(all(getattr(p, "rule", "") == "BAD_MANIFEST" for p in probs))

    def test_update_rejects_escaping_private_manifest_paths_and_symlinks(self):
        src = self.base / "src_priv"
        write(src, "run1/outcome.json", '{"v": 1}\n')
        write(src, "run1/blind_a.txt", "secret1\n")
        rawdata.ingest_tree(src, self.public, self.private, "rec", lambda r: "blind" if "blind" in r else None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)

        outside = self.base / "victim.txt"
        outside.write_text("do not delete", encoding="utf-8")

        # 1. Crafted traversal path in private/manifest.json must fail before touching outside file
        pm_path = self.private / "manifest.json"
        pm = json.loads(pm_path.read_text(encoding="utf-8"))
        pm["files"].append({"path": "runs/rec--run1/../../victim.txt", "sha256": "0" * 64, "bytes": 1, "reason": "blind"})
        pm_path.write_text(json.dumps(pm), encoding="utf-8")
        write(src, "run1/outcome.json", '{"v": 2}\n')
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(src, self.public, self.private, "rec", lambda r: "blind" if "blind" in r else None,
                                update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertIn(ctx.exception.code, ("BAD_PATH", "BAD_MANIFEST"))
        self.assertTrue(outside.exists())

        # 2. Directory symlink inside private/runs/<rid>/ escaping private store must abort before public mutation
        pm["files"] = [f for f in pm["files"] if ".." not in f["path"]]
        pm["files"].append({"path": "runs/rec--run1/sub/victim.txt", "sha256": "0" * 64, "bytes": 1, "reason": "blind"})
        pm_path.write_text(json.dumps(pm), encoding="utf-8")
        outside_dir = self.base / "outside_dir"
        outside_dir.mkdir()
        (outside_dir / "victim.txt").write_text("keep", encoding="utf-8")
        pub_before = (self.public / "runs/rec--run1/manifest.json").read_bytes()
        try:
            os.symlink(outside_dir, self.private / "runs/rec--run1/sub", target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks require privileges on this Windows host")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(src, self.public, self.private, "rec", lambda r: "blind" if "blind" in r else None,
                                update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        self.assertTrue((outside_dir / "victim.txt").exists())
        self.assertEqual((self.public / "runs/rec--run1/manifest.json").read_bytes(), pub_before)

    def test_load_private_relicense_and_streaming_lines_matching(self):
        # _load_private validates entry dict shapes before any mutation
        pm_path = self.private / "manifest.json"
        for bad_pm in (
            {"files": ["bad-entry"], "copies": []},
            {"files": [{}], "copies": []},
            {"files": [], "copies": ["bad-copy"]},
            {"files": [], "copies": [{"store": "d"}]},
        ):
            pm_path.write_text(json.dumps(bad_pm), encoding="utf-8")
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata._load_private(self.private)
            self.assertEqual(ctx.exception.code, "BAD_MANIFEST")

        # relicense validates prefix and handles corrupt/malformed manifests cleanly
        rules = rawdata.load_rules(RULES)
        for bad_prefix in ("", "../bad", "a/b"):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.relicense(self.public, rules, bad_prefix)
            self.assertEqual(ctx.exception.code, "BAD_NAME")

        m_dir = self.public / "runs" / "bad-relicense"
        m_dir.mkdir(parents=True)
        for bad_manifest in ("{broken", "[]", '{"source": 123}', '{"source": "rec", "files": "nope"}',
                             '{"source": "rec", "files": ["bad"]}', '{"source": "rec", "files": [{"visibility": "public"}]}'):
            (m_dir / "manifest.json").write_text(bad_manifest, encoding="utf-8")
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.relicense(self.public, rules, "rec")
            self.assertEqual(ctx.exception.code, "BAD_MANIFEST")

        # _lines_matching streams lines accurately including CRLF and invalid UTF-8 bytes
        p = self.base / "stream.log"
        p.write_bytes(b"clean\r\n\xff/home/alice/x\r\nok\nC:/" + b"Users/bob/y\n")
        self.assertEqual(rawdata._lines_matching(p, layout.HOME_PATH_RE), [2, 4])

    def test_store_root_validation_hint_preservation_and_unreadable_hash(self):
        # F-1a0faf6c: missing/blank/non-string store roots fail clearly and verify() keeps exc.hint
        src = self.base / "src_store"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        (src / "r1" / "big.bin").write_bytes(b"b" * (rawdata.SMALL_LIMIT + 1))
        rawdata.ingest_tree(src, self.public, self.private, "st", lambda r: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)

        missing_root = self.base / "unmounted_drive"
        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(missing_root)}):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.store_root(self.public)
            self.assertEqual(ctx.exception.code, "NO_STORE_ROOT")
            self.assertIn("RND_DATA_STORE_D", ctx.exception.hint)
            probs = rawdata.verify(self.public, self.private)
            self.assertEqual(len(probs), 1)
            self.assertEqual(getattr(probs[0], "rule", ""), "NO_STORE_ROOT")
            self.assertIn("hint:", probs[0])
            self.assertIn("RND_DATA_STORE_D", probs[0])

        with mock.patch.dict(os.environ, {"RND_DATA_STORE_D": "   "}):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.store_root(self.public)
            self.assertEqual(ctx.exception.code, "NO_STORE_ROOT")

        with mock.patch.dict(os.environ, {}, clear=True):
            write(self.public, "store.local.json", json.dumps({"d": ["bad"]}))
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.store_root(self.public)
            self.assertEqual(ctx.exception.code, "STORE_LOCAL")
            self.assertTrue(ctx.exception.hint)
            write(self.public, "store.local.json", json.dumps({"d": str(missing_root)}))
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.store_root(self.public)
            self.assertEqual(ctx.exception.code, "NO_STORE_ROOT")
            self.assertIn("store.local.json", ctx.exception.hint)

        # F-41aae430: non-string unhashable location in copies must report BAD_MANIFEST, not TypeError
        mp = self.public / "runs" / "st--r1" / "manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["copies"].append({"sha256": m["files"][0]["sha256"], "store": "rnd-data", "location": ["bad"]})
        mp.write_text(json.dumps(m), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertIn("BAD_MANIFEST", {getattr(p, "rule", "") for p in probs})

        # F-1b9274a5: OSError from sha256_file records UNREADABLE_FILE on both git copies and --deep blobs
        m["copies"].pop()
        mp.write_text(json.dumps(m), encoding="utf-8")
        with mock.patch.object(rawdata, "sha256_file", side_effect=PermissionError("denied")):
            probs = rawdata.verify(self.public, self.private, deep=True)
        unreadable = [p for p in probs if getattr(p, "rule", "") == "UNREADABLE_FILE"]
        self.assertEqual(len(unreadable), 2)
        self.assertTrue(all("cannot read" in p for p in unreadable))

        # F-79b8f962: missing source dir and non-store verify targets fail clearly
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(self.base / "missing-src", self.public, self.private, "x", lambda r: None)
        self.assertEqual(ctx.exception.code, "NO_SOURCE")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_private(self.base / "missing-src", self.private, "x", lambda r: "blind")
        self.assertEqual(ctx.exception.code, "NO_SOURCE")
        empty_dir = self.base / "empty_dir"
        empty_dir.mkdir()
        probs_pub = rawdata.verify(empty_dir)
        self.assertEqual([getattr(p, "rule", "") for p in probs_pub], ["NOT_A_STORE"])
        probs_priv = rawdata.verify(self.public, empty_dir)
        self.assertEqual([getattr(p, "rule", "") for p in probs_priv], ["NOT_A_STORE"])

        # F-c0242fcf: public docstrings on rawdata API
        for obj in (rawdata.RawError, rawdata.sha256_file, rawdata.store_root,
                    rawdata.blob_rel, rawdata.run_id, rawdata.plan_runs):
            self.assertTrue(bool(obj.__doc__), obj)

    def test_run_id_collision_removed_tmp_file_and_already_tagged_private(self):
        # F-4e7c48e4: colliding group paths 'a/b' and 'a--b' refuse before any mutation
        src_col = self.base / "src_collision"
        write(src_col, "a/b/outcome.json", '{"w": 1}\n')
        write(src_col, "a--b/outcome.json", '{"w": 2}\n')
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(src_col, self.public, self.private, "col", lambda r: None,
                                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertEqual(ctx.exception.code, "RUN_ID_COLLISION")
        self.assertFalse((self.public / "runs" / "col--a--b").exists())

        # F-60f9de37: legitimate '*.tmp' file removed on update=True is cleaned up so verify passes
        src_tmp = self.base / "src_tmp"
        write(src_tmp, "r1/outcome.json", '{"v": 1}\n')
        write(src_tmp, "r1/scratch.tmp", "temp data\n")
        rawdata.ingest_tree(src_tmp, self.public, self.private, "tmp", lambda r: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertTrue((self.public / "runs/tmp--r1/files/scratch.tmp").is_file())
        (src_tmp / "r1" / "scratch.tmp").unlink()
        write(src_tmp, "r1/outcome.json", '{"v": 2}\n')
        rawdata.ingest_tree(src_tmp, self.public, self.private, "tmp", lambda r: None,
                            update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertFalse((self.public / "runs/tmp--r1/files/scratch.tmp").exists())
        self.assertEqual(rawdata.verify(self.public, self.private, public_only=True), [])

        # F-976dca77: already-tagged note file stays intact, marked tagged=True, no untagged_why
        src_tag = self.base / "src_already_tagged"
        raw_tagged = f"<!-- {TAG} -->\n# already tagged\n"
        write(src_tag, "notes.md", raw_tagged)
        st = rawdata.ingest_private(src_tag, self.private, "pretagged", lambda r: "item-text")
        self.assertEqual((st["tagged"], st["pinned_untagged"], st["data_untagged"]), (1, 0, 0))
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        entry = next(e for e in pm["files"] if e["path"] == "private/pretagged/notes.md")
        self.assertTrue(entry["tagged"])
        self.assertNotIn("untagged_why", entry)
        self.assertEqual((self.private / entry["path"]).read_text(encoding="utf-8"), raw_tagged)

    def test_source_symlinks_refused_in_plan_runs_and_ingest_private(self):
        # F-6905f4af: symlinks inside source directory are refused with BAD_PATH
        outside = self.base / "outside_secret.txt"
        outside.write_text("top secret\n", encoding="utf-8")
        src_sym = self.base / "src_sym"
        write(src_sym, "r1/outcome.json", '{"ok": 1}\n')
        link = src_sym / "r1" / "leak.txt"
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("file symlinks require privileges on this Windows host")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.plan_runs(src_sym)
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(src_sym, self.public, self.private, "sym", lambda r: None,
                                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_private(src_sym, self.private, "sympriv", lambda r: "item-text")
        self.assertEqual(ctx.exception.code, "BAD_PATH")

    def test_unreadable_files_fail_closed_in_classifier_and_public_tree_scan(self):
        # F-a3151709: unreadable file during content_markers check raises RawError('UNREADABLE_FILE')
        rules = rawdata.load_rules(RULES)
        src = self.base / "src_unreadable"
        write(src, "colab/w1/job.log", "plain\n")
        classify, _ = rawdata.rules_classifier(rules, src, {})
        with mock.patch("builtins.open", side_effect=PermissionError("locked")):
            with self.assertRaises(rawdata.RawError) as ctx:
                classify("colab/w1/job.log")
        self.assertEqual(ctx.exception.code, "UNREADABLE_FILE")

        # F-a3151709: unreadable file in public tree emits UNREADABLE_FILE instead of silently passing
        write(self.public, "notes.txt", "hello\n")
        real_open = open

        def deny_notes(file, *args, **kwargs):
            if Path(file).name == "notes.txt":
                raise PermissionError("locked")
            return real_open(file, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=deny_notes):
            probs = rawdata._public_tree_problems(self.public, [])
        self.assertTrue(any(getattr(p, "rule", "") == "UNREADABLE_FILE" and getattr(p, "where", "") == "notes.txt" for p in probs))

    def test_verify_public_only_blob_validation_missing_store_continuation_and_relicense_atomicity(self):
        src = self.base / "src_v"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        (src / "r1" / "big.bin").write_bytes(b"b" * (rawdata.SMALL_LIMIT + 1))
        write(src, "r2/outcome.json", '{"v": 2}\n')
        write(src, "r2/job.log", "ok\n")
        rawdata.ingest_tree(src, self.public, self.private, "ver", lambda r: None,
                            commit=TEST_COMMIT, licence_for=lambda _rel: "MIT")

        # F-218e91e1 (2): missing store_root records once and still checks later manifests' tampered git files
        (self.public / "runs/ver--r2/files/job.log").write_text("tampered\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {}, clear=True):
            probs = rawdata.verify(self.public, self.private)
        rules_seen = [getattr(p, "rule", "") for p in probs]
        self.assertEqual(rules_seen.count("NO_STORE_ROOT"), 1)
        self.assertIn("HASH_DIFFERS", rules_seen)

        # Restore job.log
        (self.public / "runs/ver--r2/files/job.log").write_text("ok\n", encoding="utf-8")

        # F-218e91e1 (3): blob copy with no declared byte size in files[] emits BAD_MANIFEST
        mp1 = self.public / "runs/ver--r1/manifest.json"
        m1_orig = mp1.read_text(encoding="utf-8")
        m1 = json.loads(m1_orig)
        for f in m1["files"]:
            if f["path"] == "big.bin":
                f["bytes"] = "not-an-int"
        mp1.write_text(json.dumps(m1), encoding="utf-8")
        probs_nosize = rawdata.verify(self.public, self.private)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "no declared byte size" in p for p in probs_nosize))

        # F-218e91e1 (1): public_only validates blob location and sha256 before skipping non-'rnd-data' stores
        m1_bad = json.loads(m1_orig)
        m1_bad["copies"].append({"sha256": m1_bad["files"][0]["sha256"], "store": "d", "location": "../../escape"})
        m1_bad["copies"].append({"sha256": "", "store": "d", "location": "blobs/00/" + "0" * 64})
        mp1.write_text(json.dumps(m1_bad), encoding="utf-8")
        probs_pub = rawdata.verify(self.public, public_only=True)
        pub_rules = {getattr(p, "rule", "") for p in probs_pub}
        self.assertIn("BAD_PATH", pub_rules)
        self.assertIn("BAD_MANIFEST", pub_rules)
        mp1.write_text(m1_orig, encoding="utf-8")

        # F-5e53d844: relicense does not write earlier manifests if a later manifest is corrupt
        before_r1 = mp1.read_bytes()
        mp2 = self.public / "runs/ver--r2/manifest.json"
        mp2.write_text("{corrupt", encoding="utf-8")
        rules = rawdata.load_rules(RULES)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.relicense(self.public, rules, "ver")
        self.assertEqual(ctx.exception.code, "BAD_MANIFEST")
        self.assertEqual(mp1.read_bytes(), before_r1)

    def test_actionable_hints_and_unreadable_source_oserror_wrapping(self):
        # F-39951b2b: load_rules reports offending section[index] and points to docs/raw-data-rules/
        rule_cases = [
            ({"schema": "wrong"}, "RULES_SCHEMA", "docs/raw-data-rules/"),
            ({"schema": rawdata.RULES_SCHEMA, "default": "bad"}, "RULES_REASON", "docs/raw-data-rules/"),
            ({"schema": rawdata.RULES_SCHEMA, "default": "unapproved",
              "private": [{"name": "a.txt", "reason": "blind"}, {"name": "b.txt", "reason": "bogus"}]},
             "RULES_REASON", "private[1]"),
            ({"schema": rawdata.RULES_SCHEMA, "default": "unapproved",
              "content_markers": [{"marker": "", "reason": "item-text"}]},
             "RULES_PATTERN", "content_markers[0]"),
            ({"schema": rawdata.RULES_SCHEMA, "default": "unapproved",
              "public": [{"why": "no pattern"}]},
             "RULES_PATTERN", "public[0]"),
            ({"schema": rawdata.RULES_SCHEMA, "default": "unapproved",
              "licences": [{"name": "*.py", "licence": ""}]},
             "RULES_PATTERN", "licences[0]"),
        ]
        for doc, code, needle in rule_cases:
            p = write(self.base, "rules_case.json", json.dumps(doc))
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.load_rules(p)
            self.assertEqual(ctx.exception.code, code)
            self.assertIn("docs/raw-data-rules/", ctx.exception.hint)
            self.assertIn(needle, f"{ctx.exception} {ctx.exception.hint}")

        # NOT_A_STORE hints point to --public/$RND_DATA and --private/$RND_DATA_PRIVATE
        src = self.base / "src_hints"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(src, self.base / "not_pub", self.private, "h", lambda r: None)
        self.assertEqual(ctx.exception.code, "NOT_A_STORE")
        self.assertIn("--public", ctx.exception.hint)
        self.assertIn("$RND_DATA", ctx.exception.hint)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_private(src, self.base / "not_priv", "h", lambda r: "blind")
        self.assertEqual(ctx.exception.code, "NOT_A_STORE")
        self.assertIn("--private", ctx.exception.hint)
        self.assertIn("$RND_DATA_PRIVATE", ctx.exception.hint)

        # COPY_HASH, BAD_MANIFEST, and PRIVATE_EXISTS carry actionable hints
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata._copy_checked(src / "r1/outcome.json", self.base / "out.json", "0" * 64)
        self.assertEqual(ctx.exception.code, "COPY_HASH")
        self.assertTrue(ctx.exception.hint)

        rawdata.ingest_private(src, self.private, "dup", lambda r: "item-text")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_private(src, self.private, "dup", lambda r: "item-text")
        self.assertEqual(ctx.exception.code, "PRIVATE_EXISTS")
        self.assertIn("--as", ctx.exception.hint)
        self.assertIn("--exclude", ctx.exception.hint)

        (self.private / "manifest.json").write_text("{broken", encoding="utf-8")
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata._load_private(self.private)
        self.assertEqual(ctx.exception.code, "BAD_MANIFEST")
        self.assertTrue(ctx.exception.hint)
        (self.private / "manifest.json").unlink()

        # Unreadable source files during ingest_tree and ingest_private raise UNREADABLE_FILE with hint
        with mock.patch.object(rawdata, "sha256_file", side_effect=PermissionError("locked")):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_tree(src, self.public, self.private, "unr", lambda r: None,
                                    commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
            self.assertEqual(ctx.exception.code, "UNREADABLE_FILE")
            self.assertIn("permissions", ctx.exception.hint)

        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_private(src, self.private, "unr_priv", lambda r: "item-text")
            self.assertEqual(ctx.exception.code, "UNREADABLE_FILE")
            self.assertIn("permissions", ctx.exception.hint)

    def test_ingest_private_routes_oversize_files_to_blob_store_d(self):
        # Data file > SMALL_LIMIT and a .md file that crosses SMALL_LIMIT only after tagging both route to store 'd'.
        src = self.base / "priv_big"
        big_data = b"d" * (rawdata.SMALL_LIMIT + 50)
        (src / "sub").mkdir(parents=True)
        (src / "sub/big.jsonl").write_bytes(big_data)
        tag_prefix = f"<!-- {TAG} -->\n".encode()
        borderline_md = b"m" * (rawdata.SMALL_LIMIT - len(tag_prefix) + 1)
        self.assertLessEqual(len(borderline_md), rawdata.SMALL_LIMIT)
        self.assertGreater(len(tag_prefix) + len(borderline_md), rawdata.SMALL_LIMIT)
        (src / "sub/borderline.md").write_bytes(borderline_md)
        write(src, "sub/small.txt", "tiny\n")

        # Dry-run succeeds even without store 'd' configured
        with mock.patch.dict(os.environ, {}, clear=True):
            st_dry = rawdata.ingest_private(src, self.private, "bigsrc", lambda r: "item-text", dry_run=True)
        self.assertEqual(st_dry["private"], 3)
        self.assertFalse((self.private / "manifest.json").exists())

        # Without store 'd' configured and public=None, fails atomically before writing small.txt
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_private(src, self.private, "bigsrc", lambda r: "item-text")
            self.assertEqual(ctx.exception.code, "NO_STORE_ROOT")
        self.assertFalse((self.private / "private/bigsrc/sub/small.txt").exists())

        # Using store.local.json via public=self.public works even when RND_DATA_STORE_D is unset
        write(self.public, "store.local.json", json.dumps({"d": str(self.blobs)}))
        with mock.patch.dict(os.environ, {}, clear=True):
            st = rawdata.ingest_private(src, self.private, "bigsrc", lambda r: "item-text", public=self.public)
        self.assertEqual(st["private"], 3)

        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        files_by_path = {f["path"]: f for f in pm["files"]}
        copies_by_sha = {c["sha256"]: c for c in pm["copies"]}

        # big.jsonl routed to store 'd', not written into git tree
        big_entry = files_by_path["private/bigsrc/sub/big.jsonl"]
        self.assertEqual(copies_by_sha[big_entry["sha256"]], {
            "sha256": big_entry["sha256"],
            "store": "d",
            "location": rawdata.blob_rel(big_entry["sha256"]),
        })
        self.assertFalse((self.private / "private/bigsrc/sub/big.jsonl").exists())
        big_blob = self.blobs / rawdata.blob_rel(big_entry["sha256"])
        self.assertTrue(big_blob.is_file())
        self.assertEqual(big_blob.read_bytes(), big_data)

        # borderline.md crossed SMALL_LIMIT after tagging -> routed to store 'd' with tagged bytes
        md_entry = files_by_path["private/bigsrc/sub/borderline.md"]
        self.assertTrue(md_entry["tagged"])
        self.assertEqual(copies_by_sha[md_entry["sha256"]]["store"], "d")
        self.assertFalse((self.private / "private/bigsrc/sub/borderline.md").exists())
        md_blob = self.blobs / rawdata.blob_rel(md_entry["sha256"])
        self.assertEqual(md_blob.read_bytes(), tag_prefix + borderline_md)

        # small.txt stayed in rnd-data-private git tree
        small_entry = files_by_path["private/bigsrc/sub/small.txt"]
        self.assertEqual(copies_by_sha[small_entry["sha256"]]["store"], "rnd-data-private")
        self.assertTrue((self.private / "private/bigsrc/sub/small.txt").is_file())

        # Full deep verify passes
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

        # Small-only ingest without public or RND_DATA_STORE_D still succeeds
        src_small = self.base / "priv_small_only"
        write(src_small, "note.txt", "ok\n")
        with mock.patch.dict(os.environ, {}, clear=True):
            st_small = rawdata.ingest_private(src_small, self.private, "smallonly", lambda r: "item-text")
        self.assertEqual(st_small["private"], 1)

    def test_private_copies_deduplicated_across_ingests_and_update_pruning(self):
        # Two runs share the exact same oversize private blob -> only one copy row in pm["copies"]
        payload = b"q" * (rawdata.SMALL_LIMIT + 100)
        src = self.base / "dedup_runs"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        (src / "r1/shared_blind.bin").write_bytes(payload)
        write(src, "r2/outcome.json", '{"v": 1}\n')
        (src / "r2/shared_blind.bin").write_bytes(payload)

        def classify(rel):
            return "blind" if rel.endswith("shared_blind.bin") else None

        rawdata.ingest_tree(src, self.public, self.private, "dd", classify,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pm["files"]), 2)
        self.assertEqual(len(pm["copies"]), 1)
        self.assertEqual(pm["copies"][0]["store"], "d")
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

        # Also ingest the same payload via ingest_private -> still one copy row
        src_priv = self.base / "dedup_priv"
        src_priv.mkdir()
        (src_priv / "copy1.bin").write_bytes(payload)
        (src_priv / "copy2.bin").write_bytes(payload)
        rawdata.ingest_private(src_priv, self.private, "ddpriv", lambda r: "item-text", public=self.public)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pm["files"]), 4)
        self.assertEqual(len(pm["copies"]), 1)
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

        # Remove shared_blind.bin from r1 with update=True -> remaining_refs > 0, so copy stays
        (src / "r1/shared_blind.bin").unlink()
        write(src, "r1/outcome.json", '{"v": 2}\n')
        rawdata.ingest_tree(src, self.public, self.private, "dd", classify, update=True,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(len(pm["files"]), 3)
        self.assertEqual(len(pm["copies"]), 1)
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

        # Now test remaining_refs == 0 removes the deduplicated copy
        src_one = self.base / "dedup_single"
        write(src_one, "s1/outcome.json", '{"v": 1}\n')
        unique_payload = b"u" * (rawdata.SMALL_LIMIT + 7)
        (src_one / "s1/a_blind.bin").write_bytes(unique_payload)
        (src_one / "s1/b_blind.bin").write_bytes(unique_payload)
        rawdata.ingest_tree(src_one, self.public, self.private, "u1", lambda r: "blind" if "blind" in r else None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        u_sha = rawdata.sha256_file(src_one / "s1/a_blind.bin")
        self.assertEqual(sum(1 for c in pm["copies"] if c["sha256"] == u_sha), 1)
        (src_one / "s1/a_blind.bin").unlink()
        (src_one / "s1/b_blind.bin").unlink()
        write(src_one, "s1/outcome.json", '{"v": 2}\n')
        rawdata.ingest_tree(src_one, self.public, self.private, "u1", lambda r: "blind" if "blind" in r else None,
                            update=True, commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sum(1 for c in pm["copies"] if c["sha256"] == u_sha), 0)
        self.assertEqual(rawdata.verify(self.public, self.private, deep=True), [])

    def test_verify_reports_orphan_duplicate_and_oversize_private_copies(self):
        src = self.base / "priv_verify"
        write(src, "ok.txt", "hello\n")
        rawdata.ingest_private(src, self.private, "pv", lambda r: "item-text", public=self.public)

        pm_path = self.private / "manifest.json"
        pm = json.loads(pm_path.read_text(encoding="utf-8"))

        # 1. Duplicate copy tuple
        pm["copies"].append(dict(pm["copies"][0]))
        # 2. Orphan copy whose sha256 is absent from files[]
        orphan_sha = "a" * 64
        pm["copies"].append({"sha256": orphan_sha, "store": "d", "location": rawdata.blob_rel(orphan_sha)})
        # 3. Oversize file tracked directly in rnd-data-private git
        oversize_rel = "private/pv/oversize.bin"
        oversize_path = self.private / oversize_rel
        oversize_bytes = b"z" * (rawdata.SMALL_LIMIT + 1)
        oversize_path.write_bytes(oversize_bytes)
        oversize_sha = rawdata.sha256_file(oversize_path)
        pm["files"].append({"path": oversize_rel, "sha256": oversize_sha, "bytes": len(oversize_bytes),
                            "reason": "item-text", "tagged": False})
        pm["copies"].append({"sha256": oversize_sha, "store": "rnd-data-private", "location": oversize_rel})
        pm_path.write_text(json.dumps(pm), encoding="utf-8")

        probs = rawdata.verify(self.public, self.private)
        rules = {getattr(p, "rule", "") for p in probs}
        self.assertIn("DUPLICATE_COPY", rules)
        self.assertIn("ORPHAN_COPY", rules)
        self.assertIn("OVERSIZE_GIT_FILE", rules)
        joined = " | ".join(probs)
        self.assertIn("over 256 KB in git", joined)
        self.assertNotIn(orphan_sha, joined)

    def test_copy_checked_readonly_replace_and_tmp_cleanup(self):
        src = write(self.base, "copy_src.txt", "fresh payload\n")
        dst = write(self.base, "copy_dst.txt", "old payload\n")
        sha = rawdata.sha256_file(src)

        # Replacing an existing read-only target succeeds and leaves no .tmp artifact.
        os.chmod(dst, stat.S_IREAD)
        rawdata._copy_checked(src, dst, sha)
        self.assertEqual(dst.read_text(encoding="utf-8"), "fresh payload\n")
        self.assertFalse(dst.with_name(dst.name + ".tmp").exists())

        # If os.replace fails, the staged .tmp file is cleaned up in finally.
        dst2 = self.base / "copy_dst2.txt"
        with mock.patch.object(rawdata.os, "replace", side_effect=OSError("replace failed")):
            with self.assertRaises(OSError):
                rawdata._copy_checked(src, dst2, sha)
        self.assertFalse(dst2.with_name(dst2.name + ".tmp").exists())

    def test_safe_private_run_path_guards(self):
        private_res = self.private.resolve()
        private_runs_res = (self.private / "runs").resolve()
        run_priv_res = (self.private / "runs" / "r1").resolve()

        # Unsafe relative paths are rejected immediately.
        for bad_rel in ("../escape.txt", "/abs/path.txt", "runs/../escape.txt"):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata._safe_private_run_path(self.private, private_res, private_runs_res, run_priv_res, bad_rel)
            self.assertEqual(ctx.exception.code, "BAD_PATH")

        # Valid path within run_priv_res succeeds.
        ok = rawdata._safe_private_run_path(
            self.private, private_res, private_runs_res, run_priv_res, "runs/r1/file.txt"
        )
        self.assertEqual(ok, self.private / "runs/r1/file.txt")

        # Path resolving outside run_priv_res (another run directory) is rejected.
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata._safe_private_run_path(
                self.private, private_res, private_runs_res, run_priv_res, "runs/other/file.txt"
            )
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        self.assertIn("escapes private runs directory", str(ctx.exception))

        # Intermediate symlink raising OSError on resolve() raises BAD_PATH.
        orig_is_symlink = Path.is_symlink
        orig_resolve = Path.resolve
        target_dir = self.private / "runs" / "r1"

        def fake_is_symlink(p):
            if p == target_dir:
                return True
            return orig_is_symlink(p)

        def fail_dir_resolve(p, *args, **kwargs):
            if p == target_dir:
                raise OSError("symlink loop")
            return orig_resolve(p, *args, **kwargs)

        with mock.patch.object(Path, "is_symlink", fake_is_symlink), \
                mock.patch.object(Path, "resolve", fail_dir_resolve):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata._safe_private_run_path(
                    self.private, private_res, private_runs_res, run_priv_res, "runs/r1/file.txt"
                )
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        self.assertIn("unresolvable private path", str(ctx.exception))

        # Intermediate symlink resolving outside private_runs_res raises BAD_PATH.
        outside_dir = (self.base / "outside_dir").resolve()

        def escape_dir_resolve(p, *args, **kwargs):
            if p == target_dir:
                return outside_dir
            return orig_resolve(p, *args, **kwargs)

        with mock.patch.object(Path, "is_symlink", fake_is_symlink), \
                mock.patch.object(Path, "resolve", escape_dir_resolve):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata._safe_private_run_path(
                    self.private, private_res, private_runs_res, run_priv_res, "runs/r1/file.txt"
                )
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        self.assertIn("traverses symlink outside private store", str(ctx.exception))

        # Final file path raising OSError on resolve() raises BAD_PATH.
        target_file = self.private / "runs/r1/file.txt"

        def fail_file_resolve(p, *args, **kwargs):
            if p == target_file:
                raise OSError("broken final symlink")
            return orig_resolve(p, *args, **kwargs)

        with mock.patch.object(Path, "resolve", fail_file_resolve):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata._safe_private_run_path(
                    self.private, private_res, private_runs_res, run_priv_res, "runs/r1/file.txt"
                )
        self.assertEqual(ctx.exception.code, "BAD_PATH")
        self.assertIn("unresolvable private path", str(ctx.exception))

    def test_verify_malformed_manifests_escape_and_stat_errors(self):
        # 1. Invalid JSON manifest under public_only=True hits the manifest-load skip and reports BAD_MANIFEST.
        bad_json_mp = write(self.public, "runs/bad-json/manifest.json", "{corrupt")
        probs = rawdata.verify(self.public, public_only=True)
        self.assertIn("BAD_MANIFEST", {getattr(p, "rule", "") for p in probs})
        bad_json_mp.unlink()
        bad_json_mp.parent.rmdir()

        # 2. Non-dict manifest, non-list/non-dict files, non-list/non-dict copies, and invalid store name.
        mp = write(self.public, "runs/shape/manifest.json", "[]")
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "JSON object" in p for p in probs))

        mp.write_text(json.dumps({"id": "shape", "files": "nope", "copies": "nope"}), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "files: expected array" in p for p in probs), probs)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "copies: expected array" in p for p in probs), probs)

        mp.write_text(
            json.dumps({
                "id": "shape",
                "files": ["not-a-dict"],
                "copies": [
                    "not-a-dict",
                    {"store": "..", "location": "runs/shape/files/a.txt", "sha256": "a" * 64},
                ],
            }),
            encoding="utf-8",
        )
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "files[0]: expected object" in p for p in probs), probs)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_MANIFEST" and "copies[0]" in p for p in probs), probs)
        self.assertTrue(any(getattr(p, "rule", "") == "BAD_PATH" and "invalid store" in p for p in probs), probs)
        mp.unlink()
        mp.parent.rmdir()

        # 3. Git copy and blob copy path resolution OSError, PATH_ESCAPE, and blob stat OSError.
        src = self.base / "src_ver_err"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        (src / "r1" / "big.bin").write_bytes(b"z" * (rawdata.SMALL_LIMIT + 1))
        rawdata.ingest_tree(
            src,
            self.public,
            self.private,
            "verr",
            lambda r: None,
            commit=TEST_COMMIT,
            licence_for=DEFAULT_LICENCE,
        )

        git_file = self.public / "runs/verr--r1/files/outcome.json"
        blob_sha = rawdata.sha256_file(src / "r1/big.bin")
        blob_file = self.blobs / rawdata.blob_rel(blob_sha)
        outside = (self.base / "outside.bin").resolve()

        orig_resolve = Path.resolve
        orig_stat = Path.stat

        # Path resolution OSError on both git copy and blob copy -> BAD_PATH.
        def fail_resolve(p, *args, **kwargs):
            if p in (git_file, blob_file):
                raise OSError("resolve failed")
            return orig_resolve(p, *args, **kwargs)

        with mock.patch.object(Path, "resolve", fail_resolve):
            probs = rawdata.verify(self.public, self.private)
        bad_paths = [p for p in probs if getattr(p, "rule", "") == "BAD_PATH"]
        self.assertEqual(len(bad_paths), 2)

        # Resolved path outside store root on both git copy and blob copy -> PATH_ESCAPE.
        def escape_resolve(p, *args, **kwargs):
            if p in (git_file, blob_file):
                return outside
            return orig_resolve(p, *args, **kwargs)

        with mock.patch.object(Path, "resolve", escape_resolve):
            probs = rawdata.verify(self.public, self.private)
        escapes = [p for p in probs if getattr(p, "rule", "") == "PATH_ESCAPE"]
        self.assertEqual(len(escapes), 2)

        # Blob stat() raising OSError after is_file() succeeds -> BLOB_MISSING.
        blob_res = blob_file.resolve()
        orig_is_file = Path.is_file

        def fake_is_file(p, *args, **kwargs):
            if p == blob_res:
                return True
            return orig_is_file(p, *args, **kwargs)

        def fail_blob_stat(p, *args, **kwargs):
            if p == blob_res:
                raise OSError("stat failed")
            return orig_stat(p, *args, **kwargs)

        with mock.patch.object(Path, "is_file", fake_is_file), \
                mock.patch.object(Path, "stat", fail_blob_stat):
            probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any(getattr(p, "rule", "") == "BLOB_MISSING" and "stat failed" in p for p in probs))

        # Missing git copy and missing blob copy -> MISSING and BLOB_MISSING.
        git_file.unlink()
        os.chmod(blob_file, stat.S_IWRITE)
        blob_file.unlink()
        probs = rawdata.verify(self.public, self.private)
        rules_seen = {getattr(p, "rule", "") for p in probs}
        self.assertIn("MISSING", rules_seen)
        self.assertIn("BLOB_MISSING", rules_seen)

    def test_single_pass_public_tree_scan_preserves_order_lines_and_single_open(self):
        # Built in parts so this file carries no home path or private tag for the identity scan to flag.
        u = "Users"
        src = self.base / "src_single_pass"
        write(src, "r1/outcome.json", '{"v": 1}\n')
        rawdata.ingest_tree(src, self.public, self.private, "sp", lambda r: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)

        # Plant a raw run file carrying private tag, content marker, mixed-case home paths, and non-UTF-8 bytes.
        raw_rel = "runs/sp--r1/files/mixed.log"
        raw_path = self.public / raw_rel
        raw_bytes = (
            b"ok\r\n"
            + b"\xffC:\\" + u.encode() + b"\\Alice\\x\r\n"
            + b"prefix " + TAG.encode() + b" suffix\n"
            + b"mid CALL_CHECKPOINT H4sI\r"
            + b"/" + b"HOME/bob/run\n"
            + b"/mnt/c/" + u.encode() + b"/carol/z"
        )
        raw_path.write_bytes(raw_bytes)
        mp = self.public / "runs/sp--r1/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        sha = rawdata.sha256_file(raw_path)
        m["files"].append({"path": "mixed.log", "sha256": sha, "bytes": len(raw_bytes), "tier": "T4",
                           "licence": "CC-BY-4.0", "visibility": "public"})
        m["copies"].append({"sha256": sha, "store": "rnd-data", "location": raw_rel})
        mp.write_text(json.dumps(m), encoding="utf-8")

        # Plant a doc file carrying private tag, home path, and machine path on distinct lines.
        doc_rel = "site/src/content/docs/handbook/mixed.md"
        doc_path = write(self.public, doc_rel, "")
        doc_path.write_bytes(
            b"# doc\r\n"
            + b"see E:/AI/rnd-data\n"
            + b"tag " + TAG.encode() + b"\r\n"
            + b"cd /" + b"home/alice/x\n"
        )

        # Force tiny chunks so markers and CRLF straddle chunk boundaries, and count opens per file.
        real_open = open
        open_counts: dict[Path, int] = {}

        def counting_open(file, *args, **kwargs):
            p = Path(file)
            open_counts[p] = open_counts.get(p, 0) + 1
            return real_open(file, *args, **kwargs)

        with mock.patch.object(layout, "SCAN_CHUNK_BYTES", 11), mock.patch("builtins.open", side_effect=counting_open):
            probs = rawdata._public_tree_problems(self.public, [m])

        self.assertEqual(open_counts.get(raw_path), 1)
        self.assertEqual(open_counts.get(doc_path), 1)

        raw_probs = [(p.rule, p.where) for p in probs if p.where == raw_rel or p.where.startswith(raw_rel + ":")]
        self.assertEqual(raw_probs, [
            ("PRIVATE_TAG", raw_rel),
            ("CONTENT_MARKER", raw_rel),
            ("HOME_PATH", f"{raw_rel}:2"),
            ("HOME_PATH", f"{raw_rel}:5"),
            ("HOME_PATH", f"{raw_rel}:6"),
        ])

        doc_probs = [(p.rule, p.where) for p in probs if p.where == doc_rel or p.where.startswith(doc_rel + ":")]
        self.assertEqual(doc_probs, [
            ("PRIVATE_TAG", doc_rel),
            ("HOME_PATH", f"{doc_rel}:4"),
            ("MACHINE_PATH", f"{doc_rel}:2"),
            ("MACHINE_PATH", f"{doc_rel}:4"),
        ])

        # Exercise 1-byte chunk boundaries: split UTF-8 multibyte, split CRLF, and truncated UTF-8 at EOF.
        edge_path = self.base / "edge_utf8_crlf.txt"
        edge_path.write_bytes("café\r\nE:/AI/rnd\r\n".encode("utf-8") + b"\xc3")
        with mock.patch.object(layout, "SCAN_CHUNK_BYTES", 1):
            found_tag, found_markers, home_hits, machine_hits = rawdata._scan_public_file(
                edge_path, tag=None, markers=[], check_machine=True,
            )
        self.assertFalse(found_tag)
        self.assertEqual(found_markers, [])
        self.assertEqual(home_hits, [])
        self.assertEqual(machine_hits, [2])

        # Exercise _lines_matching dispatch for HOME_PATH_RE, MACHINE_PATH_RE, and a custom regex.
        self.assertEqual(rawdata._lines_matching(doc_path, layout.HOME_PATH_RE), [4])
        self.assertEqual(rawdata._lines_matching(doc_path, layout.MACHINE_PATH_RE), [2, 4])
        self.assertEqual(rawdata._lines_matching(doc_path, re.compile(r"^# doc$")), [1])

    def test_verify_hoists_invariant_base_path_resolves(self):
        src = self.base / "src_hoist"
        for i in range(4):
            write(src, f"r1/small_{i}.txt", f"small {i}\n")
        for i in range(2):
            write(src, f"r1/secret_{i}.txt", f"secret {i}\n")
        for i in range(3):
            (src / "r1" / f"big_{i}.bin").write_bytes(bytes([i + 1]) * (rawdata.SMALL_LIMIT + 1))
        rawdata.ingest_tree(
            src,
            self.public,
            self.private,
            "hoist",
            lambda r: "blind" if Path(r).name.startswith("secret_") else None,
            commit=TEST_COMMIT,
            licence_for=DEFAULT_LICENCE,
        )

        real_resolve = Path.resolve
        base_resolve_counts: dict[Path, int] = {}
        tracked = {self.public, self.private, self.blobs}

        def counting_resolve(path_self, *args, **kwargs):
            if path_self in tracked:
                base_resolve_counts[path_self] = base_resolve_counts.get(path_self, 0) + 1
            return real_resolve(path_self, *args, **kwargs)

        with mock.patch.object(Path, "resolve", autospec=True, side_effect=counting_resolve):
            probs = rawdata.verify(self.public, self.private)
        self.assertEqual(probs, [])
        self.assertEqual(base_resolve_counts.get(self.public), 1)
        self.assertEqual(base_resolve_counts.get(self.private), 1)
        self.assertEqual(base_resolve_counts.get(self.blobs), 1)


class CrossRepoHashGateTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        env = mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)})
        env.start()
        self.addCleanup(env.stop)

    def _seed_private(self):
        priv_src = self.base / "priv_src"
        priv_src.mkdir(parents=True, exist_ok=True)
        sealed_bytes = b'{"item": "sealed evaluation item text payload"}\n'
        note_bytes = b"# private researcher note long enough\n"
        tiny_bytes = b"{}"
        (priv_src / "sealed.jsonl").write_bytes(sealed_bytes)
        (priv_src / "note.md").write_bytes(note_bytes)
        (priv_src / "tiny.json").write_bytes(tiny_bytes)
        rawdata.ingest_private(priv_src, self.private, "seed", lambda _r: "item-text")
        pm = json.loads((self.private / "manifest.json").read_text(encoding="utf-8"))
        by_path = {f["path"]: f for f in pm["files"]}
        return (
            sealed_bytes,
            note_bytes,
            tiny_bytes,
            by_path["private/seed/sealed.jsonl"]["sha256"],
            by_path["private/seed/note.md"]["source_sha256"],
            by_path["private/seed/tiny.json"]["sha256"],
        )

    def test_verify_detects_cross_repo_manifest_copy_whole_file_and_text_collisions(self):
        sealed_bytes, _note_bytes, tiny_bytes, sealed_sha, source_sha, tiny_sha = self._seed_private()
        pub_src = self.base / "pub_src"
        write(pub_src, "run1/outcome.json", '{"ok": true, "note": "clean public outcome"}\n')
        rawdata.ingest_tree(
            pub_src, self.public, self.private, "p", lambda _r: None,
            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
        )

        # 1. Inject whole-file overlap + manifest files[] and copies[] collision
        (self.public / "runs/p--run1/files/leaked.jsonl").write_bytes(sealed_bytes)
        mp = self.public / "runs/p--run1/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["files"].append({
            "path": "leaked.jsonl",
            "sha256": sealed_sha,
            "bytes": len(sealed_bytes),
            "tier": "T4",
            "licence": "CC-BY-4.0",
            "visibility": "public",
        })
        m["copies"].append({
            "sha256": sealed_sha,
            "store": "rnd-data",
            "location": "runs/p--run1/files/leaked.jsonl",
        })
        mp.write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")

        # 2. Inject embedded 64-hex text leak (both sha256 and source_sha256), plus trivial hash and binary file
        write(self.public, "docs/report.txt", f"ok\nref={sealed_sha}\nok\norig={source_sha}\ntiny={tiny_sha}\n")
        (self.public / "docs/blob.bin").write_bytes(b"\xff\xfe\x00" + sealed_sha.encode("ascii"))
        write(self.public, "docs/empty-obj.json", tiny_bytes.decode("utf-8"))

        report, skipped = {}, {}
        problems = rawdata.verify(self.public, self.private, skipped=skipped, report=report)
        rules = {(p.rule, p.where) for p in problems}
        self.assertIn(("PRIVATE_HASH_IN_MANIFEST", "p--run1/files[1]"), rules)
        self.assertIn(("PRIVATE_HASH_IN_COPY", "p--run1/copies[1]"), rules)
        self.assertIn(("PRIVATE_FILE_IN_PUBLIC", "runs/p--run1/files/leaked.jsonl"), rules)
        self.assertIn(("PRIVATE_HASH_IN_TEXT", "docs/report.txt:2"), rules)
        self.assertIn(("PRIVATE_HASH_IN_TEXT", "docs/report.txt:4"), rules)
        # Trivial hash line 5, trivial whole file, and binary file must not be flagged
        self.assertNotIn(("PRIVATE_HASH_IN_TEXT", "docs/report.txt:5"), rules)
        self.assertNotIn(("PRIVATE_FILE_IN_PUBLIC", "docs/empty-obj.json"), rules)
        self.assertFalse(any(p.where.startswith("docs/blob.bin") for p in problems))

        # Raw private hashes must never appear in problem text, where, or --json output
        payload = rawdata.as_json(problems, report, skipped, public_only=False)
        serialized = json.dumps(payload) + "\n" + "\n".join(str(p) for p in problems)
        self.assertNotIn(sealed_sha, serialized)
        self.assertNotIn(source_sha, serialized)

        # --public-only skips cross-repo checks so public CI passes without rnd-data-private
        pub_only_problems = rawdata.verify(self.public, self.private, public_only=True)
        cross_rules = {"PRIVATE_HASH_IN_MANIFEST", "PRIVATE_HASH_IN_COPY", "PRIVATE_FILE_IN_PUBLIC", "PRIVATE_HASH_IN_TEXT"}
        self.assertFalse(any(p.rule in cross_rules for p in pub_only_problems))

    def test_ingest_tree_rejects_public_file_matching_private_manifest(self):
        sealed_bytes, note_bytes, tiny_bytes, sealed_sha, source_sha, _tiny_sha = self._seed_private()

        # 1. Public file matching private sha256 is rejected before writing anything
        src1 = self.base / "src_collide_sha"
        (src1 / "r1").mkdir(parents=True, exist_ok=True)
        (src1 / "r1/outcome.json").write_bytes(sealed_bytes)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(
                src1, self.public, self.private, "c1", lambda _r: None,
                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
            )
        self.assertEqual(ctx.exception.code, "PRIVATE_HASH_COLLISION")
        self.assertNotIn(sealed_sha, f"{ctx.exception} {ctx.exception.hint}")
        self.assertFalse((self.public / "runs").exists())

        # 2. Public file matching private source_sha256 (untagged original) is rejected
        src2 = self.base / "src_collide_src"
        (src2 / "r1").mkdir(parents=True, exist_ok=True)
        (src2 / "r1/note.md").write_bytes(note_bytes)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(
                src2, self.public, self.private, "c2", lambda _r: None,
                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
            )
        self.assertEqual(ctx.exception.code, "PRIVATE_HASH_COLLISION")
        self.assertNotIn(source_sha, f"{ctx.exception} {ctx.exception.hint}")

        # 3. Same-batch public/private collision is rejected
        src3 = self.base / "src_same_batch"
        shared = '{"shared": "non-trivial payload in same ingest"}\n'
        write(src3, "r1/public.json", shared)
        write(src3, "r1/blind_copy.json", shared)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.ingest_tree(
                src3, self.public, self.private, "c3",
                lambda r: "blind" if "blind" in r else None,
                commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
            )
        self.assertEqual(ctx.exception.code, "PRIVATE_HASH_COLLISION")

        # 4. Trivial (< 16 bytes) public file matching a trivial private entry is allowed
        src4 = self.base / "src_trivial"
        (src4 / "r1").mkdir(parents=True, exist_ok=True)
        (src4 / "r1/empty.json").write_bytes(tiny_bytes)
        st = rawdata.ingest_tree(
            src4, self.public, self.private, "c4", lambda _r: None,
            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
        )
        self.assertEqual(st["public"], 1)

    def test_cross_repo_helpers_and_verify_edge_cases(self):
        _sealed_bytes, _note_bytes, _tiny_bytes, sealed_sha, _source_sha, _tiny_sha = self._seed_private()

        # _private_hashes_from_data skips non-list files and non-dict entries
        self.assertEqual(rawdata._private_hashes_from_data({"files": "bad"}), set())
        self.assertEqual(
            rawdata._private_hashes_from_data({
                "files": ["not-a-dict", {"sha256": sealed_sha, "bytes": 64}],
            }),
            {sealed_sha},
        )

        # _text_hash_lines handles empty hash set and OSError (both suppressed and re-raised)
        missing = self.base / "does-not-exist.txt"
        self.assertEqual(rawdata._text_hash_lines(missing, set()), [])
        self.assertEqual(rawdata._text_hash_lines(missing, {sealed_sha}, raise_on_error=False), [])
        with self.assertRaises(OSError):
            rawdata._text_hash_lines(missing, {sealed_sha}, raise_on_error=True)

        # verify(..., run=...) scopes public tree scan to runs/<run>/ and reports UNREADABLE_FILE on OSError
        pub_src = self.base / "pub_scoped"
        write(pub_src, "run1/outcome.json", '{"ok": true, "note": "clean public outcome"}\n')
        rawdata.ingest_tree(
            pub_src, self.public, self.private, "p", lambda _r: None,
            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE,
        )
        write(self.public, "docs/outside.txt", f"ref={sealed_sha}\n")

        scoped = rawdata.verify(self.public, self.private, run="p--run1")
        self.assertFalse(any(p.where.startswith("docs/outside.txt") for p in scoped))

        with mock.patch.object(rawdata, "_text_hash_lines", side_effect=OSError("locked")):
            unreadable = rawdata.verify(self.public, self.private, run="p--run1")
        self.assertTrue(any(p.rule == "UNREADABLE_FILE" for p in unreadable))

        # Malformed private/manifest.json with run=... reports BAD_MANIFEST for private
        (self.private / "manifest.json").write_text("{not-json", encoding="utf-8")
        bad_priv = rawdata.verify(self.public, self.private, run="p--run1")
        self.assertTrue(any(p.rule == "BAD_MANIFEST" and p.where == "private" for p in bad_priv))

    def test_uppercase_hex_non_utf8_nul_binary_and_private_run_parity(self):
        _sealed_bytes, _note_bytes, _tiny_bytes, sealed_sha, _source_sha, _tiny_sha = self._seed_private()

        # 1. Uppercase 64-hex and non-UTF-8 (0xff) text leaks are caught, while NUL-byte (0x00) binary is skipped
        upper_file = write(self.public, "docs/upper.txt", f"ok\nUPPER={sealed_sha.upper()}\n")
        non_utf8_file = self.public / "docs/non_utf8.log"
        non_utf8_file.write_bytes(b"prefix \xff line\nleak=" + sealed_sha.upper().encode("ascii") + b"\n")
        nul_bin_file = self.public / "docs/binary.dat"
        nul_bin_file.write_bytes(b"bin\x00header\n" + sealed_sha.encode("ascii") + b"\n")

        self.assertEqual(rawdata._text_hash_lines(upper_file, {sealed_sha}), [2])
        self.assertEqual(rawdata._text_hash_lines(non_utf8_file, {sealed_sha}), [2])
        self.assertEqual(rawdata._text_hash_lines(nul_bin_file, {sealed_sha}), [])
        upper_file.unlink()
        non_utf8_file.unlink()
        nul_bin_file.unlink()

        # 2. Run-level parity: PRIVATE_LIST_MISMATCH, PRIVATE_COUNT_MISMATCH, and PRIVATE_ORPHAN_RUN
        src = self.base / "src_parity"
        write(src, "r1/outcome.json", '{"run": 1}\n')
        write(src, "r1/launch.out", "C:/" + "Users/someone/launch\n")
        write(src, "r1/secret_items.jsonl", '{"prompt": "synthetic private payload"}\n')
        rawdata.ingest_tree(
            src,
            self.public,
            self.private,
            "par",
            lambda rel: "identity" if rel.endswith("launch.out") else ("item-text" if rel.endswith(".jsonl") else None),
            commit=TEST_COMMIT,
            licence_for=DEFAULT_LICENCE,
        )
        self.assertEqual(rawdata.verify(self.public, self.private), [])

        mp = self.public / "runs/par--r1/manifest.json"
        m = json.loads(mp.read_text(encoding="utf-8"))
        m["private_files"]["item-text"] = 99
        m["files"] = [f for f in m["files"] if f.get("visibility") != "private"]
        mp.write_text(json.dumps(m, indent=1) + "\n", encoding="utf-8")

        pm_path = self.private / "manifest.json"
        pm = json.loads(pm_path.read_text(encoding="utf-8"))
        ghost_file = write(self.private, "runs/par--ghost/secret.txt", "synthetic ghost private data\n")
        g_sha = rawdata.sha256_file(ghost_file)
        pm["files"].append({
            "path": "runs/par--ghost/secret.txt",
            "sha256": g_sha,
            "bytes": ghost_file.stat().st_size,
            "reason": "item-text",
            "tagged": False,
        })
        pm["copies"].append({
            "sha256": g_sha,
            "store": "rnd-data-private",
            "location": "runs/par--ghost/secret.txt",
        })
        pm_path.write_text(json.dumps(pm, indent=1) + "\n", encoding="utf-8")

        probs = rawdata.verify(self.public, self.private)
        rules = {p.rule for p in probs}
        self.assertIn("PRIVATE_LIST_MISMATCH", rules)
        self.assertIn("PRIVATE_COUNT_MISMATCH", rules)
        self.assertIn("PRIVATE_ORPHAN_RUN", rules)
        rendered = "\n".join(str(p) for p in probs) + json.dumps(rawdata.as_json(probs, {}, {}, public_only=False))
        self.assertNotIn(g_sha, rendered.lower())
        self.assertNotIn("secret.txt", rendered)


class ContractParityTests(unittest.TestCase):
    """Contract parity: licence/commit enforcement, vendored schema validation, blob_rel, and path safety."""

    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.addCleanup(rmtree_force, self.base)
        self.public, self.private, self.blobs = make_stores(self.base)
        self.src = self.base / "src"
        write(self.src, "r1/outcome.json", '{"ok": 1}\n')
        env = mock.patch.dict(os.environ, {"RND_DATA_STORE_D": str(self.blobs)})
        env.start()
        self.addCleanup(env.stop)

    def test_ingest_rejects_missing_or_empty_licence_without_writing_manifest(self):
        for bad_lic in (None, lambda _rel: None, lambda _rel: "", lambda _rel: "   "):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_tree(self.src, self.public, self.private, "lic", lambda _rel: None,
                                    commit=TEST_COMMIT, licence_for=bad_lic)
            self.assertEqual(ctx.exception.code, "MISSING_LICENCE")
            self.assertFalse((self.public / "runs").exists())

    def test_ingest_rejects_missing_or_invalid_rnd_commit_without_writing_manifest(self):
        for bad_commit in (None, "", "abc", "123456", "ABCDEF1", "g" * 7, "a" * 41, "abcdef1\n"):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.ingest_tree(self.src, self.public, self.private, "com", lambda _rel: None,
                                    commit=bad_commit, licence_for=DEFAULT_LICENCE)
            self.assertEqual(ctx.exception.code, "BAD_COMMIT")
            self.assertFalse((self.public / "runs").exists())

    def test_blob_rel_validates_64_hex_sha256(self):
        valid = "0123456789abcdef" * 4
        self.assertEqual(rawdata.blob_rel(valid), f"blobs/01/{valid}")
        for bad in ("", "abc", "a" * 63, "a" * 65, "A" * 64, "g" * 64, valid + "\n", None, 123):
            with self.assertRaises(rawdata.RawError) as ctx:
                rawdata.blob_rel(bad)
            self.assertEqual(ctx.exception.code, "BAD_SHA256")

    def test_is_safe_relpath_rules(self):
        for ok in ("outcome.json", "sub/dir/file.txt", "a-b_c.1/x.y", "..file", "file..txt", ".hidden", "sub/.hidden"):
            self.assertTrue(rawdata._is_safe_relpath(ok), f"expected safe: {ok!r}")
        for bad in (
            "", None, 123,
            "/etc/passwd", "/",
            "a/", "a//b",
            "sub\\file.txt", "\\\\server\\share",
            "C:/file.txt", "C:file.txt", "a:b", "sub/file:1.txt",
            ".", "./a", "a/./b", "a/.",
            "..", "../a", "a/../b", "a/..",
            "outcome.json\n", "foo\nbar", "foo\rbar", "foo\x00bar",
        ):
            self.assertFalse(rawdata._is_safe_relpath(bad), f"expected unsafe: {bad!r}")

    def test_verify_catches_schema_violations_and_allows_legacy_rnd_watch(self):
        rawdata.ingest_tree(self.src, self.public, self.private, "chk", lambda _rel: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        mp = self.public / "runs/chk--r1/manifest.json"
        orig = json.loads(mp.read_text(encoding="utf-8"))
        self.assertEqual(rawdata.verify(self.public, self.private), [])

        # 1. Invalid schema value
        m = json.loads(json.dumps(orig))
        m["schema"] = "rnd-data-run/v99"
        mp.write_text(json.dumps(m), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any("schema" in p for p in probs), probs)

        # 2. Mismatched id directory name
        m = json.loads(json.dumps(orig))
        m["id"] = "other-run-id"
        mp.write_text(json.dumps(m), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any("does not match directory" in p for p in probs), probs)

        # 3. Null or empty public licence
        for bad_lic in (None, ""):
            m = json.loads(json.dumps(orig))
            m["files"][0]["licence"] = bad_lic
            mp.write_text(json.dumps(m), encoding="utf-8")
            probs = rawdata.verify(self.public, self.private)
            self.assertTrue(any("licence" in p for p in probs), probs)

        # 4. Invalid private_why
        m = json.loads(json.dumps(orig))
        m["files"].append({
            "path": "secret.log", "sha256": None, "bytes": 10, "tier": "T4",
            "licence": None, "visibility": "private", "private_why": "unapproved",
        })
        mp.write_text(json.dumps(m), encoding="utf-8")
        probs = rawdata.verify(self.public, self.private)
        self.assertTrue(any("private_why" in p for p in probs), probs)

        # Restore original valid manifest
        mp.write_text(json.dumps(orig), encoding="utf-8")

        # 5. Legacy rnd-watch manifest without `kind` remains valid
        rw_dir = self.public / "runs" / "rnd-watch"
        rw_dir.mkdir(parents=True)
        write(rw_dir, "files/summary.json", "{}\n")
        rw_sha = rawdata.sha256_file(rw_dir / "files/summary.json")
        rw_manifest = {
            "schema": rawdata.RUN_SCHEMA,
            "id": "rnd-watch",
            "source": "rnd-watch",
            "models": [],
            "licence_note": "legacy",
            "files": [{
                "path": "summary.json",
                "sha256": rw_sha,
                "bytes": (rw_dir / "files/summary.json").stat().st_size,
                "tier": "T4",
                "licence": "CC-BY-4.0",
                "visibility": "public",
            }],
            "copies": [{
                "sha256": rw_sha,
                "store": "rnd-data",
                "location": "runs/rnd-watch/files/summary.json",
            }],
            "private_files": {},
            "ingested": "2026-10-19",
            "rnd_commit": TEST_COMMIT,
        }
        (rw_dir / "manifest.json").write_text(json.dumps(rw_manifest), encoding="utf-8")
        self.assertEqual(rawdata.verify(self.public, self.private), [])

    def test_schema_validator_branches_and_redaction(self):
        rawdata.ingest_tree(self.src, self.public, self.private, "sv", lambda _rel: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        mp = self.public / "runs/sv--r1/manifest.json"
        orig = json.loads(mp.read_text(encoding="utf-8"))

        # Direct helper edge cases: unknown schema type, non-local $ref, non-dict manifest,
        # minItems, minProperties, non-kind if/then required key, and _validate_run_manifest_or_raise
        self.assertFalse(rawdata._matches_schema_type(True, "boolean"))
        with self.assertRaises(ValueError):
            rawdata._resolve_schema_ref("https://example.invalid/schema.json", {})
        non_dict_probs = rawdata._validate_run_manifest(["not-an-object"])
        self.assertEqual([getattr(p, "rule", "") for p in non_dict_probs], ["BAD_MANIFEST"])
        self.assertTrue(rawdata._validate_schema_node([], {"type": "array", "minItems": 1}, {}, "arr", "m"))
        self.assertTrue(rawdata._validate_schema_node({}, {"type": "object", "minProperties": 1}, {}, "obj", "m"))
        cond_probs = rawdata._validate_schema_node(
            {"x": 1},
            {"type": "object", "if": {"properties": {"x": {"const": 1}}}, "then": {"required": ["y"]}},
            {},
            "<root>",
            "m",
        )
        self.assertTrue(any("missing required key 'y'" in p for p in cond_probs), cond_probs)
        oneof_probs = rawdata._validate_schema_node(
            {"a": 1},
            {"type": "object", "oneOf": [{"required": ["b"]}, {"required": ["c"]}]},
            {},
            "item",
            "m",
        )
        self.assertTrue(any("does not match any allowed file entry variant" in p for p in oneof_probs), oneof_probs)
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata._validate_run_manifest_or_raise({"schema": "wrong"})
        self.assertEqual(ctx.exception.code, "BAD_MANIFEST")

        # Private entry carrying a published sha256 (redacted) and non-null licence
        leaked_sha = "a" * 64
        m = json.loads(json.dumps(orig))
        m["files"].append({
            "path": "secret.log", "sha256": leaked_sha, "bytes": 10, "tier": "T4",
            "licence": "MIT", "visibility": "private", "private_why": "identity",
        })
        probs = rawdata._validate_run_manifest(m, expected_id="sv--r1")
        rules_seen = {getattr(p, "rule", "") for p in probs}
        self.assertIn("PRIVATE_HASH", rules_seen)
        self.assertTrue(any("private entry must have null licence" in p for p in probs), probs)
        self.assertFalse(any(leaked_sha in p or "secret.log" in p for p in probs), probs)

        # Enum violation, minimum violation, unknown top-level key,
        # unsafe dot-segment path caught by _is_safe_relpath, and non-dict copy entry
        m = json.loads(json.dumps(orig))
        m["kind"] = "bogus-kind"
        m["unexpected_extra_key"] = True
        m["files"][0]["bytes"] = -1
        m["files"][0]["path"] = "sub/./outcome.json"
        m["copies"].append("not-a-copy-dict")
        probs = rawdata._validate_run_manifest(m, expected_id="sv--r1")
        joined = "\n".join(probs)
        self.assertIn("must be one of", joined)
        self.assertIn("unknown key 'unexpected_extra_key'", joined)
        self.assertIn("must be >= 0", joined)
        self.assertIn("BAD_PATH", {getattr(p, "rule", "") for p in probs})

    def test_verify_private_manifest_malformed_shapes_and_relicense_missing_licence(self):
        # Private manifest with non-list files, non-dict file entry, and non-list copies
        pm_path = self.private / "manifest.json"
        for bad_pm, needle in (
            ({"files": "not-a-list", "copies": []}, "files must be a list"),
            ({"files": ["not-a-dict"], "copies": "not-a-list"}, "files[0] must be an object"),
        ):
            pm_path.write_text(json.dumps(bad_pm), encoding="utf-8")
            probs = rawdata.verify(self.public, self.private)
            self.assertTrue(any(needle in p for p in probs), probs)
            if bad_pm["copies"] == "not-a-list":
                self.assertTrue(any("copies must be a list" in p for p in probs), probs)
        pm_path.unlink()

        # relicense() rejects empty/None licence rule result with MISSING_LICENCE
        rawdata.ingest_tree(self.src, self.public, self.private, "rel", lambda _rel: None,
                            commit=TEST_COMMIT, licence_for=DEFAULT_LICENCE)
        empty_rules = {
            "schema": rawdata.RULES_SCHEMA,
            "default": "unapproved",
            "public": [],
            "private": [],
            "content_markers": [],
            "licences": [],
        }
        with self.assertRaises(rawdata.RawError) as ctx:
            rawdata.relicense(self.public, empty_rules, "rel")
        self.assertEqual(ctx.exception.code, "MISSING_LICENCE")
