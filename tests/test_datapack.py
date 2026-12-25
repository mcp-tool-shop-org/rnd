"""Data packs: manifests built, validated and verified, and `rnd check` reading them."""

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from mcptoolshop_rnd import datapack

from .test_cli import CliBase

SPEC = {
    "title": "Demo pack",
    "description": "Two files for the tests.",
    "version": "1",
    "include": ["data/*.json"],
    "exclude": ["data/skip*"],
    "licences": [
        {"applies_to": "data/answers.json", "licence": "Llama 3.1 Community License", "notice": "Built with Llama"},
        {"applies_to": "data/labels.json", "licence": "MIT"},
    ],
    "generators": [{"model": "llama3.1:8b", "pin": "46e0c10c039e", "role": "answers"}],
    "host": {"kind": "huggingface", "repo": "someone/demo", "visibility": "private"},
}


def make_source(root: Path) -> Path:
    src = root / "experiments" / "demo"
    (src / "data").mkdir(parents=True)
    (src / "data" / "answers.json").write_bytes(b'{"a": 1}\n')
    (src / "data" / "labels.json").write_bytes(b'{"b": 2}\n')
    (src / "data" / "skip-me.json").write_text("{}", encoding="utf-8")
    (src / "README.md").write_text("not in the pack", encoding="utf-8")
    # Every experiment folder carries its record (the layout rule, rnd 1.1.16).
    (src / "experiment.json").write_text(json.dumps({
        "schema": "rnd-experiment/v1", "name": "demo", "status": "running", "design": "README.md",
        "template": None, "budgets": [], "licences": [], "runs": []}), encoding="utf-8")
    return src


class DatapackUnitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.src = make_source(self.tmp)

    def build(self, **over):
        kw = dict(name="demo", title=SPEC["title"], description=SPEC["description"], include=SPEC["include"],
                  exclude=SPEC["exclude"], licences=SPEC["licences"], generators=SPEC["generators"],
                  host=SPEC["host"], origin={"source": "experiments/demo"}, today="2026-10-08")
        kw.update(over)
        return datapack.build(self.src, **kw)

    def test_build_hashes_the_matching_files_only(self):
        m = self.build()
        self.assertEqual([f["path"] for f in m["files"]], ["data/answers.json", "data/labels.json"])
        self.assertEqual(m["totals"], {"files": 2, "bytes": 18})
        self.assertEqual(datapack.validate(m), [])
        self.assertEqual(m["manifest_sha256"], datapack.manifest_hash(m))

    def test_the_manifest_hash_is_deterministic(self):
        self.assertEqual(self.build()["manifest_sha256"], self.build()["manifest_sha256"])

    def test_verify_passes_on_a_true_copy_and_names_every_difference(self):
        m = self.build()
        self.assertTrue(datapack.verify(m, self.src)["ok"])
        (self.src / "data" / "labels.json").write_text('{"b": 3}\n', encoding="utf-8")
        (self.src / "data" / "answers.json").unlink()
        rep = datapack.verify(m, self.src)
        self.assertFalse(rep["ok"])
        self.assertEqual((rep["missing"], rep["changed"]), (["data/answers.json"], ["data/labels.json"]))

    def test_an_edited_manifest_fails_its_own_hash(self):
        m = self.build()
        m["title"] = "changed"
        self.assertIn("manifest_sha256 does not match", " ".join(datapack.validate(m)))
        self.assertFalse(datapack.verify(m, self.src)["ok"])

    def test_every_file_needs_a_licence(self):
        with self.assertRaises(datapack.DatapackError) as cm:
            self.build(licences=[{"applies_to": "data/labels.json", "licence": "MIT"}])
        self.assertIn("no licence covers: data/answers.json", str(cm.exception))

    def test_a_licence_glob_must_match_something(self):
        with self.assertRaises(datapack.DatapackError) as cm:
            self.build(licences=SPEC["licences"] + [{"applies_to": "nothing/*", "licence": "MIT"}])
        self.assertIn("matches no file", str(cm.exception))

    def test_bad_inputs_are_refused(self):
        for over, code in ((dict(name="Bad Name"), "BAD_NAME"), (dict(include=["*.csv"]), "NO_FILES")):
            with self.assertRaises(datapack.DatapackError) as cm:
                self.build(**over)
            self.assertEqual(cm.exception.code, code)
        with self.assertRaises(datapack.DatapackError) as cm:
            datapack.build(self.tmp / "missing", name="demo", title="t", description="d", include=["*"],
                           licences=[], generators=[], host={}, origin={})
        self.assertEqual(cm.exception.code, "NO_SOURCE")

    def test_generators_and_host_are_checked(self):
        with self.assertRaises(datapack.DatapackError) as cm:
            self.build(generators=[{"model": "x"}], host={"kind": "ftp"})
        msg = str(cm.exception)
        self.assertIn("generators[0] needs model, pin and role", msg)
        self.assertIn("host.kind must be one of", msg)
        with self.assertRaises(datapack.DatapackError) as cm:
            self.build(host={"kind": "huggingface"})
        self.assertIn("host.repo is required", str(cm.exception))
        self.assertTrue(self.build(host={"kind": "none"})["files"])

    def test_paths_must_stay_inside_and_be_unique(self):
        m = self.build()
        m["files"].append(dict(m["files"][0]))
        m["files"].append({"path": "../escape", "bytes": 0, "sha256": "0" * 64})
        m["totals"] = {"files": 4, "bytes": sum(f["bytes"] for f in m["files"])}
        problems = " ".join(datapack.validate(m, hashed=False))
        self.assertIn("repeats data/answers.json", problems)
        self.assertIn("must stay inside the pack", problems)

    def test_validate_rejects_a_non_object_and_wrong_totals(self):
        self.assertEqual(datapack.validate([]), ["manifest must be a JSON object"])
        m = self.build()
        m["totals"]["bytes"] += 1
        self.assertIn("totals do not match", " ".join(datapack.validate(m, hashed=False)))

    def test_validate_rejects_booleans_traversal_and_malformed_totals(self):
        m = self.build()
        m["files"][0]["bytes"] = True
        problems = " | ".join(datapack.validate(m, hashed=False))
        self.assertIn("files[0] needs path, bytes and a sha256", problems)

        m2 = self.build()
        m2["totals"] = None
        self.assertIn("totals must be an object", " | ".join(datapack.validate(m2, hashed=False)))

        for bad_path in ("..", ".", "a/..", "a\\b", "\\abs", "C:/x", "C:x"):
            m3 = self.build()
            m3["files"][0]["path"] = bad_path
            self.assertIn("must stay inside the pack", " | ".join(datapack.validate(m3, hashed=False)), bad_path)

    def test_verify_stops_on_invalid_manifest_and_symlink_escape(self):
        import os

        m = self.build()
        outside = self.tmp / "outside.txt"
        outside.write_text("secret", encoding="utf-8")
        # Tampered path inside manifest must fail before touching disk
        m_bad = json.loads(json.dumps(m))
        m_bad["files"][0]["path"] = "C:outside.txt"
        rep = datapack.verify(m_bad, self.src)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["files_ok"], 0)
        self.assertTrue(rep["manifest_problems"])

        # Valid manifest hash, but symlink inside copy escapes copy directory
        link = self.src / "data" / "answers.json"
        link.unlink()
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("file symlinks require privileges on this Windows host")
        rep2 = datapack.verify(m, self.src)
        self.assertFalse(rep2["ok"])
        self.assertTrue(any("escapes copy directory" in p for p in rep2["manifest_problems"]))

    def test_check_all_rejects_non_object_hosted_json(self):
        pack_dir = self.tmp / "datapacks" / "demo"
        pack_dir.mkdir(parents=True)
        m = self.build()
        datapack.write(m, pack_dir)
        (pack_dir / "hosted.json").write_text("[]", encoding="utf-8")
        problems = datapack.check_all(self.tmp)
        self.assertTrue(any("hosted.json must be a JSON object" in msg for _, msg in problems))

    def test_validate_rejects_integer_sha256_and_check_all_validates_hosted_fields(self):
        # F-eee6a4b1: 64-digit int sha256 must not pass validate() via str() coercion
        m = self.build()
        m["files"][0]["sha256"] = int("1" * 64)
        problems = " | ".join(datapack.validate(m, hashed=False))
        self.assertIn("files[0] needs path, bytes and a sha256", problems)

        # F-eee6a4b1: check_all rejects missing/non-string hosted.json revision and manifest_sha256 (even if both omit it)
        pack_dir = self.tmp / "datapacks" / "demo"
        pack_dir.mkdir(parents=True)
        m_valid = self.build()
        datapack.write(m_valid, pack_dir)

        (pack_dir / "hosted.json").write_text(json.dumps({"manifest_sha256": m_valid["manifest_sha256"]}), encoding="utf-8")
        probs_no_rev = [msg for _, msg in datapack.check_all(self.tmp)]
        self.assertTrue(any("revision" in msg for msg in probs_no_rev))

        (pack_dir / "hosted.json").write_text(json.dumps({"revision": "   ", "manifest_sha256": m_valid["manifest_sha256"]}), encoding="utf-8")
        probs_blank_rev = [msg for _, msg in datapack.check_all(self.tmp)]
        self.assertTrue(any("revision" in msg for msg in probs_blank_rev))

        # Both manifest and hosted.json omitting manifest_sha256 must still flag hosted.json
        m_no_hash = dict(m_valid)
        m_no_hash.pop("manifest_sha256")
        datapack.write(m_no_hash, pack_dir)
        (pack_dir / "hosted.json").write_text(json.dumps({"revision": "abc123"}), encoding="utf-8")
        probs_no_sha = [msg for _, msg in datapack.check_all(self.tmp)]
        self.assertTrue(any("hosted.json needs a non-empty string manifest_sha256" in msg for msg in probs_no_sha))

    def test_case_sensitive_globs_non_string_name_and_symlinks(self):
        import os

        # Case-sensitive include/exclude and licence globs on all platforms (including Windows)
        self.assertEqual(datapack.collect(self.src, ["DATA/*.json"]), [])
        with self.assertRaises(datapack.DatapackError) as cm:
            self.build(licences=[
                {"applies_to": "data/Answers.json", "licence": "MIT"},
                {"applies_to": "data/labels.json", "licence": "MIT"},
            ])
        self.assertEqual(cm.exception.code, "INVALID")

        # Non-string name fails cleanly with DatapackError instead of TypeError
        for bad_name in (None, 123, ["demo"]):
            with self.assertRaises(datapack.DatapackError) as cm:
                self.build(name=bad_name)
            self.assertEqual(cm.exception.code, "BAD_NAME")

        # Symlink inside source resolving outside source is skipped by collect()
        outside = self.tmp / "outside.json"
        outside.write_text('{"leak": true}\n', encoding="utf-8")
        link = self.src / "data" / "escape.json"
        try:
            os.symlink(outside, link)
        except OSError:
            self.skipTest("file symlinks require privileges on this Windows host")
        collected = [p.relative_to(self.src).as_posix() for p in datapack.collect(self.src, ["data/*.json"], ["data/skip*"])]
        self.assertNotIn("data/escape.json", collected)
        self.assertEqual(collected, ["data/answers.json", "data/labels.json"])

    def test_verify_missing_copy_unreadable_file_and_string_globs(self):
        from unittest import mock

        m = self.build()
        # F-05bb3e79: missing copy directory returns immediate manifest problem instead of flooding missing[]
        rep = datapack.verify(m, self.tmp / "nonexistent-copy")
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["missing"], [])
        self.assertTrue(any("does not exist" in p for p in rep["manifest_problems"]))

        # F-05bb3e79: OSError from sha256_file records problem instead of crashing
        with mock.patch.object(datapack, "sha256_file", side_effect=PermissionError("locked")):
            rep_err = datapack.verify(m, self.src)
        self.assertFalse(rep_err["ok"])
        self.assertTrue(any("cannot read" in p for p in rep_err["manifest_problems"]))

        # F-05bb3e79: bare string include/exclude arguments are rejected cleanly
        for bad_kw in (dict(include="data/*.json"), dict(exclude="data/skip*"), dict(include=[123])):
            with self.assertRaises(datapack.DatapackError) as ctx:
                self.build(**bad_kw)
            self.assertEqual(ctx.exception.code, "BAD_GLOBS")
            self.assertTrue(ctx.exception.hint)
        with self.assertRaises(datapack.DatapackError) as ctx:
            datapack.collect(self.src, "*.json")
        self.assertEqual(ctx.exception.code, "BAD_GLOBS")

    def test_unlicensed_remaining_count_error_hints_and_docstrings(self):
        # F-8938f695: >5 uncovered files show (+N more); <=5 omit (+N more)
        many_src = self.tmp / "many"
        (many_src / "data").mkdir(parents=True)
        for i in range(7):
            (many_src / "data" / f"f{i}.json").write_bytes(b"{}\n")
        with self.assertRaises(datapack.DatapackError) as ctx:
            datapack.build(
                many_src,
                name="many-demo",
                title="Many",
                description="Seven files",
                include=["data/*.json"],
                licences=[{"applies_to": "data/f0.json", "licence": "MIT"}],
                generators=[],
                host={"kind": "none"},
                origin={"source": "experiments/many"},
                today="2026-10-08",
            )
        self.assertEqual(ctx.exception.code, "INVALID")
        self.assertTrue(ctx.exception.hint)
        self.assertIn("no licence covers: data/f1.json, data/f2.json, data/f3.json, data/f4.json, data/f5.json (+1 more)",
                      str(ctx.exception))

        # F-c0242fcf: DatapackError hints on NO_SOURCE / UNREADABLE and public docstrings
        with self.assertRaises(datapack.DatapackError) as ctx:
            datapack.build(self.tmp / "absent", name="demo", title="t", description="d", include=["*"],
                           licences=[], generators=[], host={"kind": "none"}, origin={})
        self.assertEqual(ctx.exception.code, "NO_SOURCE")
        self.assertTrue(ctx.exception.hint)
        with self.assertRaises(datapack.DatapackError) as ctx:
            datapack.load(self.tmp / "absent.json")
        self.assertEqual(ctx.exception.code, "UNREADABLE")
        self.assertTrue(ctx.exception.hint)
        for obj in (datapack.DatapackError, datapack.canonical, datapack.sha256_file,
                    datapack.manifest_hash, datapack.load, datapack.write, datapack.manifests):
            self.assertTrue(bool(obj.__doc__), obj)

    def test_stage_c_name_constraint_exclude_hint_and_write_error_wrapping(self):
        from unittest import mock

        # F-dff71098: BAD_NAME and validate() state NAME_RE's full constraint (2-63 chars, leading alnum)
        want_rule = "2-63 lowercase ASCII letters, digits, or hyphens, starting with a letter or digit"
        for bad_name in ("a", "-demo", "a" * 64):
            with self.assertRaises(datapack.DatapackError) as ctx:
                self.build(name=bad_name)
            self.assertEqual(ctx.exception.code, "BAD_NAME")
            self.assertIn(want_rule, str(ctx.exception))
        m = self.build()
        m["name"] = "-demo"
        self.assertIn(f"name must be {want_rule}", datapack.validate(m, hashed=False))

        # F-dff71098: NO_FILES includes exclude globs in message and hint when exclude is non-empty
        with self.assertRaises(datapack.DatapackError) as ctx:
            self.build(include=["data/*.json"], exclude=["data/*.json"])
        self.assertEqual(ctx.exception.code, "NO_FILES")
        self.assertIn("exclude=['data/*.json']", str(ctx.exception))
        self.assertIn("--exclude", ctx.exception.hint)

        with self.assertRaises(datapack.DatapackError) as ctx:
            self.build(include=["*.csv"], exclude=None)
        self.assertEqual(ctx.exception.code, "NO_FILES")
        self.assertNotIn("exclude", str(ctx.exception))
        self.assertNotIn("--exclude", ctx.exception.hint)

        # F-dff71098: write() wraps OSError as WRITE_FAILED and suppresses cleanup OSError
        out_dir = self.tmp / "out"
        with mock.patch.object(Path, "mkdir", side_effect=PermissionError("denied")):
            with self.assertRaises(datapack.DatapackError) as ctx:
                datapack.write(self.build(), out_dir)
            self.assertEqual(ctx.exception.code, "WRITE_FAILED")
            self.assertIn("permissions", ctx.exception.hint)

        with mock.patch.object(Path, "replace", side_effect=OSError("disk full")), \
                mock.patch.object(Path, "unlink", side_effect=OSError("busy")):
            with self.assertRaises(datapack.DatapackError) as ctx:
                datapack.write(self.build(), out_dir)
            self.assertEqual(ctx.exception.code, "WRITE_FAILED")
            self.assertIn("disk full", str(ctx.exception))
            self.assertIn("free disk space", ctx.exception.hint)

    def test_unpaired_utf16_surrogates_are_rejected_in_validate_and_build(self):
        # F-44118963 / F-d7a4e109: surrogate check must run unconditionally in validate()
        want_msg = "manifest contains unpaired UTF-16 surrogates (invalid UTF-8)"
        m = self.build()
        m["title"] = "bad\ud800title"

        self.assertEqual(datapack.validate(m, hashed=True), [want_msg])
        self.assertEqual(datapack.validate(m, hashed=False), [want_msg])

        with self.assertRaises(datapack.DatapackError) as ctx:
            self.build(title="bad\ud800title")
        self.assertEqual(ctx.exception.code, "INVALID")
        self.assertIn(want_msg, str(ctx.exception))


class DatapackCliTests(CliBase):
    def setUp(self):
        super().setUp()
        make_source(self.root)
        d = self.root / "datapacks" / "demo"
        d.mkdir(parents=True)
        (d / "spec.json").write_text(json.dumps(SPEC), encoding="utf-8")

    def test_build_list_verify_and_check(self):
        code, out, _ = self.run_cli("datapack", "build", "demo", "--source", "experiments/demo")
        self.assertEqual(code, 0, out)
        self.assertIn("2 files, 18 bytes", out)
        m = json.loads((self.root / "datapacks" / "demo" / "datapack.json").read_text(encoding="utf-8"))
        self.assertEqual(m["origin"]["source"], "experiments/demo")

        code, out, _ = self.run_cli("datapack", "list")
        self.assertIn("demo", out)
        self.assertIn("huggingface:someone/demo@unpinned", out)

        code, out, _ = self.run_cli("datapack", "verify", "demo", "--copy", str(self.root / "experiments" / "demo"))
        self.assertEqual((code, out.startswith("PASS")), (0, True))

        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("and 1 data packs", out)

        path = self.root / "datapacks" / "demo" / "datapack.json"
        m["description"] = "edited by hand"
        path.write_text(json.dumps(m), encoding="utf-8")
        code, out, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("manifest_sha256 does not match", out + err)

    def test_hosted_json_pins_the_upload_and_must_match_the_manifest(self):
        self.run_cli("datapack", "build", "demo", "--source", "experiments/demo")
        d = self.root / "datapacks" / "demo"
        m = json.loads((d / "datapack.json").read_text(encoding="utf-8"))
        (d / "hosted.json").write_text(json.dumps({"revision": "abc123def4567890", "manifest_sha256": m["manifest_sha256"]}),
                                       encoding="utf-8")
        code, out, _ = self.run_cli("datapack", "list")
        self.assertIn("@abc123def456", out)
        self.assertEqual(self.run_cli("check")[0], 0)
        (d / "hosted.json").write_text(json.dumps({"revision": "x", "manifest_sha256": "0" * 64}), encoding="utf-8")
        code, out, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("hosted.json records a different manifest", out + err)
        (d / "hosted.json").write_text("{not json", encoding="utf-8")
        self.assertEqual(self.run_cli("check")[0], 1)

    def test_verify_reports_a_damaged_copy(self):
        self.run_cli("datapack", "build", "demo", "--source", "experiments/demo")
        (self.root / "experiments" / "demo" / "data" / "labels.json").write_text("{}", encoding="utf-8")
        code, out, _ = self.run_cli("datapack", "verify", "demo", "--copy", str(self.root / "experiments" / "demo"))
        self.assertEqual(code, 1)
        self.assertIn("changed: data/labels.json", out)

    def test_usage_errors_and_a_missing_spec(self):
        code, _, err = self.run_cli("datapack", "build", "demo")
        self.assertEqual(code, 2)
        self.assertIn("USAGE", err)
        code, _, err = self.run_cli("datapack", "verify", "demo")
        self.assertEqual(code, 2)
        code, _, err = self.run_cli("datapack", "build", "nope", "--source", "experiments/demo")
        self.assertEqual(code, 2)
        self.assertIn("UNREADABLE", err)

    def test_list_when_empty_and_json(self):
        shutil.rmtree(self.root / "datapacks")
        code, out, _ = self.run_cli("datapack", "list")
        self.assertIn("no data packs", out)
        self.run_cli("datapack", "list", "--json")


if __name__ == "__main__":
    unittest.main()
