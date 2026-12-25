"""rnd collect: trimmed records copied from a tool repository at pinned commits, checked byte for byte."""

import hashlib
import json
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

from mcptoolshop_rnd import collect

RECEIPT = b'{"kind": "header", "run_id": "demo-1"}\n{"kind": "row", "value": 42.5}\n'

MODULE = textwrap.dedent('''
    import hashlib, json

    def keep(raw, ctx):
        rows = [json.loads(line) for line in raw.decode("utf-8").splitlines() if line.strip()]
        return {
            "provenance": {"repo": ctx.repo, "source": ctx.source, "commit": ctx.commit,
                           "sha256": hashlib.sha256(raw).hexdigest()},
            "values": [r["value"] for r in rows if r["kind"] == "row"],
        }

    def leaky(raw, ctx):
        record = keep(raw, ctx)
        record["note"] = "ran from D:/scratch/work"
        return record

    def anonymous(raw, ctx):
        return {"values": [1]}
''')


def git(cwd, *args):
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class CollectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.lib = base / "library"
        self.src = base / "toolrepo"
        (self.src / "receipts").mkdir(parents=True)
        git(self.src, "init", "-q")
        git(self.src, "config", "user.email", "test@example.invalid")
        git(self.src, "config", "user.name", "test")
        (self.src / "receipts" / "demo-1.jsonl").write_bytes(RECEIPT)
        git(self.src, "add", ".")
        git(self.src, "commit", "-q", "-m", "receipt")
        self.commit = git(self.src, "rev-parse", "HEAD")
        self.exp = self.lib / "experiments" / "demo"
        self.exp.mkdir(parents=True)
        (self.exp / "extract.py").write_text(MODULE, encoding="utf-8")
        self.write_spec(fn="keep")

    def tearDown(self):
        self.tmp.cleanup()

    def write_spec(self, fn="keep", sha=None, commit=None, **extra):
        spec = {
            "repo": "example-org/toolrepo",
            "sibling": "toolrepo",
            "sources": [{
                "path": "receipts/demo-1.jsonl",
                "commit": commit or self.commit,
                "sha256": sha or hashlib.sha256(RECEIPT).hexdigest(),
                "out": "results/demo-1.json",
                "fn": fn,
            }],
            **extra,
        }
        (self.exp / "collect.json").write_text(json.dumps(spec), encoding="utf-8")

    def test_collect_writes_the_trimmed_record_with_provenance_and_lf(self):
        rep = collect.run(self.lib, "demo")
        self.assertTrue(rep["ok"])
        raw = (self.exp / "results" / "demo-1.json").read_bytes()
        self.assertNotIn(b"\r\n", raw)
        doc = json.loads(raw)
        self.assertEqual(doc["values"], [42.5])
        self.assertEqual(doc["provenance"]["sha256"], hashlib.sha256(RECEIPT).hexdigest())
        self.assertEqual(doc["provenance"]["source"], "receipts/demo-1.jsonl")

    def test_check_passes_when_committed_and_finds_drift_after_an_edit(self):
        collect.run(self.lib, "demo")
        self.assertTrue(collect.run(self.lib, "demo", check=True)["ok"])
        out = self.exp / "results" / "demo-1.json"
        out.write_text(out.read_text(encoding="utf-8").replace("42.5", "43.0"), encoding="utf-8")
        rep = collect.run(self.lib, "demo", check=True)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["drift"], ["results/demo-1.json"])
        self.assertIn("43.0", out.read_text(encoding="utf-8"), "check never writes")

    def test_a_source_that_no_longer_matches_its_pin_is_refused(self):
        self.write_spec(sha="0" * 64)
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_SOURCE_CHANGED")
        self.assertFalse((self.exp / "results").exists(), "nothing is written on a refusal")

    def test_a_commit_the_clone_lacks_is_refused(self):
        self.write_spec(commit="1" * 40)
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_SOURCE_UNREADABLE")

    def test_a_record_with_a_machine_path_is_refused(self):
        self.write_spec(fn="leaky")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NOT_PUBLIC")
        self.assertFalse((self.exp / "results").exists())

    def test_a_record_without_provenance_is_refused(self):
        self.write_spec(fn="anonymous")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_PROVENANCE")

    def test_a_missing_clone_names_the_sibling(self):
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo", clone=Path(self.tmp.name) / "nowhere")
        self.assertEqual(caught.exception.code, "COLLECT_NO_CLONE")

    def test_spec_problems_are_named(self):
        problems = collect.spec_problems({"repo": "nope", "sibling": "Bad Name", "sources": [
            {"path": "../x", "commit": "abc", "sha256": "z", "out": "x.txt", "fn": "1x"}]})
        joined = " | ".join(problems)
        for needle in ("repo", "sibling", "path", "commit", "sha256", "out", "fn"):
            self.assertIn(needle, joined)

    def test_the_cli_lists_collects_and_checks(self):
        import contextlib
        import io

        from mcptoolshop_rnd import cli

        (self.lib / "entries").mkdir()
        (self.lib / "instruments").mkdir()
        # --library sets the module's ROOT; put it back so later tests see the real library.
        self.addCleanup(setattr, cli, "ROOT", cli.ROOT)
        base = ["--library", str(self.lib)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(base + ["collect"]), 0)
            self.assertEqual(cli.main(base + ["collect", "demo"]), 0)
            self.assertEqual(cli.main(base + ["collect", "demo", "--check", "--json"]), 0)
        text = out.getvalue()
        self.assertIn("example-org/toolrepo", text)
        self.assertIn("wrote experiments/demo/results/demo-1.json", text)
        (self.exp / "results" / "demo-1.json").write_text("{}\n", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(base + ["collect", "demo", "--check"]), 1)
            self.assertEqual(cli.main(base + ["collect", "missing-exp"]), 2)
        self.assertIn("COLLECT_NO_SPEC", err.getvalue())

    def test_refusals_for_a_broken_experiment(self):
        (self.exp / "collect.json").write_text("{not json", encoding="utf-8")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_SPEC")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "Bad Name")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_NAME")
        self.write_spec(fn="nothing_here")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_FUNCTION")
        (self.exp / "extract.py").unlink()
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_MODULE")

    def test_a_module_can_refuse_and_add_its_own_guard(self):
        (self.exp / "extract.py").write_text(MODULE + textwrap.dedent('''
            def refuses(raw, ctx):
                raise SystemExit("no header")

            def assert_public(text, name):
                if "42.5" in text:
                    raise SystemExit(name + " carries a forbidden number")
        '''), encoding="utf-8")
        self.write_spec(fn="refuses")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_TRIM_REFUSED")
        self.write_spec(fn="keep")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NOT_PUBLIC")
        self.assertIn("forbidden number", str(caught.exception))

    def test_the_guard_catches_home_and_environment_fields(self):
        u_seg = "Users"
        nix_u = "/home/" + "someone/x"
        win_u = f"C:/{u_seg}/alice/x"
        for text in (f'{{"p": "{nix_u}"}}', '{"environment": {}}', '{"p": "E:\\\\AI\\\\x"}',
                     f'{{"p": "{win_u}"}}', f'{{"p": "file:///{win_u}"}}',
                     '{"p": "/mnt/e/AI/toolrepo/run1"}', '{"p": "file:///mnt/c/work/out.json"}'):
            with self.assertRaises(collect.CollectError, msg=text):
                collect.guard_public(text, "x.json")
        collect.guard_public('{"ok": "results/block-2.json", "rate": 218.5}', "x.json")
        collect.guard_public(
            '{"url": "https://github.com/users/alice", "doc": "http://example.com/home/page", "uri": "file:///workspace/out.json"}',
            "x.json",
        )

    def test_drive_relative_paths_and_git_flag_injection_are_refused(self):
        problems = collect.spec_problems({
            "repo": "../evil",
            "sibling": "toolrepo",
            "module": "C:evil.py",
            "sources": [{
                "path": "C:secret.jsonl",
                "commit": self.commit,
                "sha256": hashlib.sha256(RECEIPT).hexdigest(),
                "out": "C:out.json",
                "fn": "keep",
            }],
        })
        joined = " | ".join(problems)
        for needle in ("repo", "module", "path", "out"):
            self.assertIn(needle, joined)

        with self.assertRaises(collect.CollectError) as caught:
            collect.git_show(self.src, "--help", "receipts/demo-1.jsonl")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_SPEC")

    def test_nothing_is_written_when_a_later_output_escapes_experiment_dir(self):
        import os

        (self.lib / "instruments").mkdir(parents=True)
        link_dir = self.exp / "escape"
        target_inst = self.lib / "instruments"
        try:
            os.symlink(target_inst, link_dir, target_is_directory=True)
        except OSError:
            import _winapi
            _winapi.CreateJunction(str(target_inst), str(link_dir))
        sha = hashlib.sha256(RECEIPT).hexdigest()
        spec = {
            "repo": "example-org/toolrepo",
            "sibling": "toolrepo",
            "sources": [
                {"path": "receipts/demo-1.jsonl", "commit": self.commit, "sha256": sha, "out": "results/first.json", "fn": "keep"},
                {"path": "receipts/demo-1.jsonl", "commit": self.commit, "sha256": sha, "out": "escape/second.json", "fn": "keep"},
            ],
        }
        (self.exp / "collect.json").write_text(json.dumps(spec), encoding="utf-8")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_SPEC")
        self.assertFalse((self.exp / "results" / "first.json").exists())
        self.assertFalse((target_inst / "second.json").exists())

    def test_load_spec_and_extract_module_error_context(self):
        from unittest import mock

        # F-a652d000: OSError/UnicodeDecodeError in load_spec get COLLECT_SPEC_UNREADABLE with exp name and hint
        (self.exp / "collect.json").write_bytes(b"\xff\xfe")
        with self.assertRaises(collect.CollectError) as caught:
            collect.load_spec(self.exp)
        self.assertEqual(caught.exception.code, "COLLECT_SPEC_UNREADABLE")
        self.assertIn("demo", str(caught.exception))
        self.assertTrue(caught.exception.hint)

        with mock.patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            with self.assertRaises(collect.CollectError) as caught:
                collect.load_spec(self.exp)
            self.assertEqual(caught.exception.code, "COLLECT_SPEC_UNREADABLE")
            self.assertIn("demo", str(caught.exception))

        # F-a652d000: SyntaxError in extract module wraps in COLLECT_MODULE_FAILED
        self.write_spec(fn="keep")
        (self.exp / "extract.py").write_text("def broken(:\n", encoding="utf-8")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_MODULE_FAILED")
        self.assertIn("demo", str(caught.exception))
        self.assertIn("extract.py", str(caught.exception))

        # F-a652d000: unexpected KeyError inside trim function wraps in COLLECT_TRIM_FAILED with context
        (self.exp / "extract.py").write_text(textwrap.dedent('''
            def bad_trim(raw, ctx):
                return {"missing": {}["nope"]}
        '''), encoding="utf-8")
        self.write_spec(fn="bad_trim")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_TRIM_FAILED")
        self.assertIn("demo", str(caught.exception))
        self.assertIn("bad_trim", str(caught.exception))
        self.assertIn("receipts/demo-1.jsonl", str(caught.exception))

        # F-a652d000: unexpected exception in assert_public wraps in COLLECT_NOT_PUBLIC
        (self.exp / "extract.py").write_text(MODULE + textwrap.dedent('''
            def assert_public(text, name):
                raise RuntimeError("guard bug")
        '''), encoding="utf-8")
        self.write_spec(fn="keep")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NOT_PUBLIC")
        self.assertIn("assert_public", str(caught.exception))

    def test_git_show_uses_devnull_and_render_rejects_nan_and_symlinked_exp_dir(self):
        import os
        from unittest import mock

        # F-5df0c817: git_show detaches stdin with DEVNULL
        done = subprocess.CompletedProcess([], 0, stdout=RECEIPT, stderr=b"")
        with mock.patch.object(collect.subprocess, "run", return_value=done) as run_mock:
            collect.git_show(self.src, self.commit, "receipts/demo-1.jsonl")
        self.assertEqual(run_mock.call_args.kwargs.get("stdin"), subprocess.DEVNULL)

        # F-dc95e94a: render refuses NaN/Infinity and collect_one wraps serialization errors as COLLECT_TRIM_FAILED
        with self.assertRaises(ValueError):
            collect.render({"val": float("nan")})
        (self.exp / "extract.py").write_text(MODULE + textwrap.dedent('''
            def nan_trim(raw, ctx):
                rec = keep(raw, ctx)
                rec["bad"] = float("nan")
                return rec

            def unserializable_trim(raw, ctx):
                rec = keep(raw, ctx)
                rec["bad"] = {1, 2, 3}
                return rec
        '''), encoding="utf-8")
        for fn_name in ("nan_trim", "unserializable_trim"):
            self.write_spec(fn=fn_name)
            with self.assertRaises(collect.CollectError) as caught:
                collect.run(self.lib, "demo")
            self.assertEqual(caught.exception.code, "COLLECT_TRIM_FAILED")

        # F-dc95e94a: symlinked experiments/<name> pointing outside experiments/ is refused before loading extract.py
        outside_exp = Path(self.tmp.name) / "outside-exp"
        outside_exp.mkdir()
        marker = outside_exp / "executed.txt"
        (outside_exp / "extract.py").write_text(
            f"from pathlib import Path\nPath({str(marker)!r}).write_text('pwned', encoding='utf-8')\n",
            encoding="utf-8",
        )
        (outside_exp / "collect.json").write_text(json.dumps({
            "repo": "example-org/toolrepo",
            "sibling": "toolrepo",
            "sources": [{
                "path": "receipts/demo-1.jsonl",
                "commit": self.commit,
                "sha256": hashlib.sha256(RECEIPT).hexdigest(),
                "out": "results/demo-1.json",
                "fn": "keep",
            }],
        }), encoding="utf-8")
        link_exp = self.lib / "experiments" / "escaped"
        try:
            os.symlink(outside_exp, link_exp, target_is_directory=True)
        except OSError:
            import _winapi
            _winapi.CreateJunction(str(outside_exp), str(link_exp))
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "escaped")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_SPEC")
        self.assertFalse(marker.exists())

    def test_error_hints_provenance_diagnostics_and_io_wrapping(self):
        from unittest import mock

        # F-be2db249: git_show distinguishes FileNotFoundError and TimeoutExpired with tailored hints
        with mock.patch.object(collect.subprocess, "run", side_effect=FileNotFoundError("no git")):
            with self.assertRaises(collect.CollectError) as caught:
                collect.git_show(self.src, self.commit, "receipts/demo-1.jsonl")
            self.assertEqual(caught.exception.code, "COLLECT_SOURCE_UNREADABLE")
            self.assertIn("PATH", caught.exception.hint)

        with mock.patch.object(collect.subprocess, "run", side_effect=subprocess.TimeoutExpired(["git"], 60)):
            with self.assertRaises(collect.CollectError) as caught:
                collect.git_show(self.src, self.commit, "receipts/demo-1.jsonl")
            self.assertEqual(caught.exception.code, "COLLECT_SOURCE_UNREADABLE")
            self.assertIn("timed out", str(caught.exception))
            self.assertTrue(caught.exception.hint)

        # F-be2db249: COLLECT_NO_PROVENANCE names exact missing/mismatched fields and required keys in hint
        (self.exp / "extract.py").write_text(MODULE + textwrap.dedent('''
            def bad_prov(raw, ctx):
                return {"provenance": {"repo": "wrong/repo", "source": "wrong.jsonl", "sha256": "0" * 64}}

            def non_dict(raw, ctx):
                return [1, 2, 3]
        '''), encoding="utf-8")
        self.write_spec(fn="anonymous")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_PROVENANCE")
        self.assertIn("missing 'provenance'", str(caught.exception))
        self.assertIn("repo", caught.exception.hint)
        self.assertIn("sha256", caught.exception.hint)

        self.write_spec(fn="bad_prov")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_PROVENANCE")
        for field in ("repo", "source", "sha256"):
            self.assertIn(field, str(caught.exception))
        self.assertTrue(caught.exception.hint)

        # Actionable hints on COLLECT_TRIM_REFUSED, COLLECT_BAD_NAME, COLLECT_NO_FUNCTION, COLLECT_NO_MODULE, single-problem BAD_SPEC
        self.write_spec(fn="non_dict")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_TRIM_REFUSED")
        self.assertTrue(caught.exception.hint)

        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "Bad Name")
        self.assertEqual(caught.exception.code, "COLLECT_BAD_NAME")
        self.assertTrue(caught.exception.hint)

        self.write_spec(fn="missing_fn")
        with self.assertRaises(collect.CollectError) as caught:
            collect.run(self.lib, "demo")
        self.assertEqual(caught.exception.code, "COLLECT_NO_FUNCTION")
        self.assertTrue(caught.exception.hint)

        # Single-problem COLLECT_BAD_SPEC has non-empty hint
        (self.exp / "collect.json").write_text(json.dumps({
            "repo": "not-valid-repo",
            "sibling": "toolrepo",
            "sources": [{
                "path": "receipts/demo-1.jsonl",
                "commit": self.commit,
                "sha256": hashlib.sha256(RECEIPT).hexdigest(),
                "out": "results/demo-1.json",
                "fn": "keep",
            }],
        }), encoding="utf-8")
        with self.assertRaises(collect.CollectError) as caught:
            collect.load_spec(self.exp)
        self.assertEqual(caught.exception.code, "COLLECT_BAD_SPEC")
        self.assertTrue(caught.exception.hint)

        # F-be2db249: OSError on target read/write wraps in COLLECT_IO_ERROR and guards tmp.unlink
        self.write_spec(fn="keep")
        collect.run(self.lib, "demo")
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            with self.assertRaises(collect.CollectError) as caught:
                collect.run(self.lib, "demo", check=True)
            self.assertEqual(caught.exception.code, "COLLECT_IO_ERROR")
            self.assertTrue(caught.exception.hint)

        with mock.patch.object(Path, "replace", side_effect=OSError("disk full")), \
                mock.patch.object(Path, "unlink", side_effect=OSError("unlink locked")):
            with self.assertRaises(collect.CollectError) as caught:
                collect.run(self.lib, "demo")
            self.assertEqual(caught.exception.code, "COLLECT_IO_ERROR")
            self.assertTrue(caught.exception.hint)


if __name__ == "__main__":
    unittest.main()
