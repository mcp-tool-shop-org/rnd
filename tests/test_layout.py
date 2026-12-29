"""Layout rules: the size limits and baseline, private files, experiment records, and `rnd new-experiment`."""

import json
import os
import subprocess
from pathlib import Path
from unittest import mock

from mcptoolshop_rnd import layout

from .test_cli import CliBase
from .test_rnd import write

TAG = "T5-PRIVATE-" + "DO-NOT-PUBLISH"  # built in parts so this file does not carry the tag


def record(name, **over):
    r = {"schema": "rnd-experiment/v1", "name": name, "status": "running", "design": "README.md",
         "template": None, "budgets": [], "licences": [], "runs": []}
    r.update(over)
    return r


RUN = {"id": "14b", "venue": "colab", "hardware": "A100", "date": "2026-10-19", "cost": 6.4,
       "cost_unit": "colab_units", "cost_basis": "rate_x_runtime", "cap": 15.2, "projected_cost": 4.0,
       "outcome": "results", "raw_manifest_id": None, "pins": {"role-set": "47a5882"}}


class LayoutBase(CliBase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"RND_DATA": str(self.root / "no-rnd-data"),
                                           "RND_DATA_PRIVATE": str(self.root / "no-rnd-data-private")})
        env.start()
        self.addCleanup(env.stop)

    def experiment(self, name, rec=None, files=None):
        write(self.root, f"experiments/{name}/README.md", "# x\n")
        if rec is not False:
            write(self.root, f"experiments/{name}/experiment.json", json.dumps(rec or record(name)))
        for rel, text in (files or {}).items():
            write(self.root, f"experiments/{name}/{rel}", text)

    def problems(self, registry=None):
        return [(lvl, where, msg) for lvl, where, msg in
                layout.check(self.root, layout.library_files(self.root), registry)]

    def errors(self, registry=None):
        return [(w, m) for lvl, w, m in self.problems(registry) if lvl == "error"]


class SizeTests(LayoutBase):
    def test_small_files_pass_and_big_ones_fail(self):
        self.experiment("demo", files={"data/a.csv": "x" * 1000})
        self.assertEqual(self.errors(), [])
        write(self.root, "experiments/demo/data/big.jsonl", "x" * (layout.FILE_LIMIT + 1))
        errs = self.errors()
        self.assertEqual(len(errs), 1)
        self.assertIn("256 KB", errs[0][1])

    def test_an_experiment_over_two_megabytes_fails(self):
        files = {f"data/part{i}.txt": "x" * (200 * 1024) for i in range(11)}
        self.experiment("demo", files=files)
        errs = self.errors()
        self.assertTrue(any(w == "experiments/demo" and "2 MB" in m for w, m in errs))

    def test_the_baseline_grandfathers_but_forbids_growth(self):
        big = "x" * (layout.FILE_LIMIT + 10)
        self.experiment("demo", files={"data/big.jsonl": big})
        write(self.root, layout.BASELINE, json.dumps(layout.baseline(self.root)))
        self.assertEqual(self.errors(), [])
        write(self.root, "experiments/demo/data/big.jsonl", big + "more")
        self.assertTrue(any("may not grow" in m for _, m in self.errors()))

    def test_a_grandfathered_folder_may_not_grow_and_gone_files_warn(self):
        files = {f"data/part{i}.txt": "x" * (200 * 1024) for i in range(11)}
        self.experiment("demo", files=files)
        base = layout.baseline(self.root)
        base["files"]["experiments/demo/data/gone.jsonl"] = 999999
        write(self.root, layout.BASELINE, json.dumps(base))
        self.assertEqual(self.errors(), [])
        self.assertTrue(any(l == "warning" and "is gone" in m for l, _, m in self.problems()))
        write(self.root, "experiments/demo/data/more.txt", "x" * 100)
        self.assertTrue(any(w == "experiments/demo" and "may not grow" in m for w, m in self.errors()))

    def test_crlf_counts_as_one_byte_so_both_platforms_agree(self):
        path = write(self.root, "experiments/demo/data/x.txt", "")
        path.write_bytes(b"a\r\nb\r\n")
        self.assertEqual(layout.size_of(path), 4)
        big = write(self.root, "experiments/demo/data/big.bin", "")
        big.write_bytes(b"\r\n" * (layout.TAG_SCAN_LIMIT // 2 + 1))
        self.assertEqual(layout.size_of(big), big.stat().st_size)

    def test_staging_is_skipped_without_git(self):
        self.experiment("demo", files={"staging/huge.jsonl": "x" * (layout.FILE_LIMIT * 2)})
        with mock.patch.object(layout.subprocess, "run", side_effect=OSError("no git")):
            self.assertEqual(self.errors(), [])

    def test_git_failure_or_timeout_inside_git_repo_does_not_bypass_gitignore(self):
        self.experiment("demo", files={"staging/huge.jsonl": "x" * (layout.FILE_LIMIT * 2)})
        write(self.root, ".gitignore", ".venv/\n")
        write(self.root, ".venv/ignored.txt", "x")
        # Directory .git and worktree-style file .git both refuse silent os.walk fallback on git errors/timeouts.
        git_dir = self.root / ".git"
        git_dir.mkdir()
        with mock.patch.object(
            layout.subprocess,
            "run",
            side_effect=subprocess.CalledProcessError(128, ["git"], stderr=b"corrupt index"),
        ):
            with self.assertRaises(layout.LayoutError) as ctx:
                layout.library_files(self.root)
            self.assertIn("corrupt index", str(ctx.exception))
            probs = layout.check(self.root)
            self.assertTrue(any(lvl == "error" and where == "git" and "corrupt index" in msg for lvl, where, msg in probs))

        with mock.patch.object(
            layout.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["git", "ls-files"], 60),
        ):
            with self.assertRaises(layout.LayoutError) as ctx:
                layout.library_files(self.root)
            self.assertIn("timed out", str(ctx.exception))

        # FileNotFoundError (git binary absent) still falls back safely to _walk_library_files.
        with mock.patch.object(layout.subprocess, "run", side_effect=FileNotFoundError("no git")):
            files = layout.library_files(self.root)
        self.assertIn("experiments/demo/README.md", files)
        git_dir.rmdir()

        # Worktree `.git` file marker also rejects git errors.
        git_dir.write_text("gitdir: /some/worktree\n", encoding="utf-8")
        with mock.patch.object(
            layout.subprocess,
            "run",
            side_effect=subprocess.CalledProcessError(1, ["git"], stderr=b"bad index"),
        ):
            with self.assertRaises(layout.LayoutError):
                layout.library_files(self.root)

    def test_single_pass_chunk_scan_boundaries_and_missing_file_oserror(self):
        # Force small chunks so both \r\n and PRIVATE_TAG straddle chunk boundaries.
        p_crlf = write(self.root, "experiments/demo/data/split.txt", "")
        p_crlf.write_bytes((b"a" * 15) + b"\r\n" + (b"b" * 15))
        p_tag = write(self.root, "entries/split-tag.md", "")
        p_tag.write_bytes((b"x" * 10) + TAG.encode() + (b"y" * 10))
        with mock.patch.object(layout, "SCAN_CHUNK_BYTES", 16):
            self.assertEqual(layout.size_of(p_crlf), 31)
            errs = self.errors()
        self.assertIn(("entries/split-tag.md", "carries the private tag; private files live in rnd-data-private"), errs)

        # File vanishing mid-check produces a clean file error instead of crashing.
        ghost_files = layout.library_files(self.root) + ["entries/vanished.md"]
        probs = layout.check(self.root, files=ghost_files)
        self.assertTrue(any(lvl == "error" and where == "entries/vanished.md" and "could not read file" in msg for lvl, where, msg in probs))

    def test_a_bad_baseline_is_an_error(self):
        write(self.root, layout.BASELINE, "{not json")
        self.assertTrue(any(w == layout.BASELINE and "not valid JSON" in m for w, m in self.errors()))
        write(self.root, layout.BASELINE, json.dumps({"schema": "other"}))
        self.assertTrue(any("schema must be" in m for _, m in self.errors()))
        write(self.root, layout.BASELINE, json.dumps({"schema": layout.BASELINE_SCHEMA, "files": [],
                                                      "experiments": {}, "no_record": [], "private_allow": {}}))
        self.assertTrue(any("'files' must be a dict" in m for _, m in self.errors()))


class PrivateTests(LayoutBase):
    def test_private_names_fail_unless_allowed_with_a_reason(self):
        self.experiment("demo", files={"data/blind_key.json": "{}", "data/Gold_Key.csv": "a",
                                       "data/review-items.json": "[]"})
        self.assertEqual(sum("looks private" in m for _, m in self.errors()), 3)
        base = layout.baseline(self.root)
        self.assertEqual(len(base["private_allow"]), 3)
        write(self.root, layout.BASELINE, json.dumps(base))
        self.assertTrue(any("needs a reason" in m for _, m in self.errors()))
        base["private_allow"] = {p: "published blind pass" for p in base["private_allow"]}
        write(self.root, layout.BASELINE, json.dumps(base))
        self.assertEqual(self.errors(), [])

    def test_the_private_tag_fails_anywhere(self):
        write(self.root, "entries/notes.md", f"# notes\n<!-- {TAG} -->\n")
        errs = self.errors()
        self.assertEqual([w for w, m in errs if "private tag" in m], ["entries/notes.md"])

    def test_a_file_in_the_private_manifest_fails_where_the_companion_is_present(self):
        path = write(self.root, "entries/copied.json", '{"label": "a sealed answer key, long enough to mean it"}')
        companion = self.root / "rnd-data-private"
        write(companion, "manifest.json", json.dumps({"files": [{"path": "x", "sha256": layout.sha256(path)}]}))
        empty = write(self.root, "entries/empty.json", "")
        write(companion, "manifest.json", json.dumps({"files": [{"path": "x", "sha256": layout.sha256(path)},
                                                               {"path": "y", "sha256": layout.sha256(empty)}]}))
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}):
            self.assertIn(("entries/copied.json", "matches a file in rnd-data-private's manifest"), self.errors())
            self.assertNotIn("entries/empty.json", [w for w, _ in self.errors()])  # too short to mean anything
            write(companion, "manifest.json", "{broken")
            self.assertTrue(any(l == "error" and "did not run" in m for l, _, m in self.problems()))

    def test_require_private_fails_when_private_manifest_is_missing(self):
        missing = self.root / "no-such-private"
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(missing)}):
            # Without require_private, absent companion is silently skipped
            hashes, msg = layout.private_manifest(self.root)
            self.assertEqual((hashes, msg), (set(), None))
            self.assertEqual(self.errors(), [])

            # With require_private=True, absent companion is reported as an error
            hashes_req, msg_req = layout.private_manifest(self.root, require_private=True)
            self.assertEqual(hashes_req, set())
            self.assertIsNotNone(msg_req)
            self.assertIn("missing", msg_req)
            probs = layout.check(self.root, require_private=True)
            self.assertTrue(any(l == "error" and "missing" in m for l, _, m in probs))

    def test_private_manifest_filters_trivial_entries(self):
        companion = self.root / "rnd-data-private"
        trivial_sha = "1" * 64
        trivial_src = "2" * 64
        real_sha = "a" * 64
        real_src = "b" * 64
        write(
            companion,
            "manifest.json",
            json.dumps({
                "files": [
                    {"path": "tiny.json", "sha256": trivial_sha, "source_sha256": trivial_src, "bytes": 2},
                    {"path": "border.json", "sha256": real_sha, "source_sha256": real_src, "bytes": layout.MIN_PRIVATE_MATCH_BYTES},
                ]
            }),
        )
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}):
            hashes, problem = layout.private_manifest(self.root)
        self.assertIsNone(problem)
        self.assertEqual(hashes, {real_sha, real_src})

    def test_embedded_private_hashes_in_utf8_text_fail_without_exposing_hash(self):
        companion = self.root / "rnd-data-private"
        sealed_sha = "a1b2c3d4" * 8
        source_sha = "e5f60718" * 8
        trivial_sha = "090a0b0c" * 8
        write(
            companion,
            "manifest.json",
            json.dumps({
                "files": [
                    {"path": "private/sealed.jsonl", "sha256": sealed_sha, "source_sha256": source_sha, "bytes": 128},
                    {"path": "private/tiny.json", "sha256": trivial_sha, "bytes": 2},
                ]
            }),
        )
        write(
            self.root,
            "entries/leaked.txt",
            f"header line\nsha256={sealed_sha}\nok line\norig={source_sha}\n",
        )
        write(self.root, "entries/trivial-ref.txt", f"tiny={trivial_sha}\n")
        (self.root / "entries" / "binary.bin").write_bytes(b"\xff\xfe\x00" + sealed_sha.encode("ascii") + b"\n")
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}), \
                mock.patch.object(layout, "SCAN_CHUNK_BYTES", 32):
            errs = self.errors()
        self.assertIn(("entries/leaked.txt:2", "contains a SHA-256 hash from rnd-data-private's manifest"), errs)
        self.assertIn(("entries/leaked.txt:4", "contains a SHA-256 hash from rnd-data-private's manifest"), errs)
        self.assertFalse(any(w.startswith("entries/trivial-ref.txt") for w, _ in errs))
        self.assertFalse(any(w.startswith("entries/binary.bin") for w, _ in errs))
        combined = "\n".join(f"{w} {m}" for w, m in errs)
        self.assertNotIn(sealed_sha, combined)
        self.assertNotIn(source_sha, combined)

    def test_private_hashes_from_manifest_rejects_malformed_and_scan_handles_truncated_utf8(self):
        with self.assertRaises(TypeError):
            layout.private_hashes_from_manifest({"files": "not-a-list"})
        with self.assertRaises(TypeError):
            layout.private_hashes_from_manifest([])  # type: ignore[arg-type]

        sealed_sha = "a1b2c3d4" * 8
        trunc = self.root / "entries" / "truncated.bin"
        trunc.parent.mkdir(parents=True, exist_ok=True)
        trunc.write_bytes(b"ref=" + sealed_sha.encode("ascii") + b"\n\xc3")
        _, _, _, hash_lines = layout._scan_file(trunc, private_hashes={sealed_sha})
        self.assertEqual(hash_lines, [1])


class RecordTests(LayoutBase):
    def test_a_good_record_with_runs_and_budgets_passes(self):
        rec = record("demo", budgets=[{"cost_unit": "colab_units", "cap": 300, "set_by": "the Director"}],
                     licences=["apache-2.0"], runs=[RUN, {**RUN, "id": "14c", "outcome": "lost-vm",
                                                          "why": "VM reclaimed", "cap": None}])
        self.experiment("demo", rec)
        self.assertEqual(self.errors({"apache-2.0"}), [])

    def test_a_missing_record_fails_unless_in_no_record(self):
        self.experiment("old", rec=False)
        self.assertTrue(any("no experiment.json" in m for _, m in self.errors()))
        write(self.root, layout.BASELINE, json.dumps(layout.baseline(self.root)))
        self.assertEqual(self.errors(), [])
        write(self.root, "experiments/old/experiment.json", json.dumps(record("old")))
        self.assertTrue(any(l == "warning" and "drop it from no_record" in m for l, _, m in self.problems()))

    def test_every_field_is_checked(self):
        bad = {"schema": "x", "name": "other", "status": "done", "design": "missing.md", "template": "nope",
               "extra": 1, "budgets": [{"cost_unit": "eur", "cap": 0, "spent": 3},
                                        {"cost_unit": "usd", "cap": 5, "set_by": "R&D"},
                                        {"cost_unit": "usd", "cap": 5, "set_by": "R&D"}, "x"],
               "licences": ["not-registered"],
               "runs": [{**RUN, "venue": "cloud", "date": "19/10", "cost": -1, "cost_unit": "gbp",
                         "cost_basis": "guess", "cap": 0, "projected_cost": "a", "outcome": "partial",
                         "raw_manifest_id": 3, "pins": [], "hardware": 5, "other": 1},
                        {**RUN, "id": ""}, {**RUN}, {**RUN}, {**RUN, "outcome": "bad"}, "x"]}
        write(self.root, "site/src/content/docs/handbook/model-comparisons.md", "x")
        self.experiment("demo", bad)
        msgs = " | ".join(m for _, m in self.errors({"apache-2.0"}))
        for needle in ("unknown keys: extra", "schema must be", "name must be the folder", "status must be",
                       "design must name", "template must name", "budgets[0].cost_unit", "budgets[0].cap",
                       "budgets[0].set_by", "spending is computed", "a second budget in usd", "budgets[3] must be",
                       "licences not in", "runs[0].venue", "runs[0].date", "runs[0].cost must", "runs[0].cost_unit",
                       "runs[0].cost_basis", "runs[0].cap", "runs[0].projected_cost", "a partial run needs a why",
                       "runs[0].raw_manifest_id", "runs[0].pins", "runs[0].hardware", "runs[0]: unknown keys other",
                       "runs[1].id", "appears twice", "runs[4].outcome", "runs[5] must be"):
            self.assertIn(needle, msgs)

    def test_lists_and_json_must_be_well_formed(self):
        self.experiment("demo", record("demo", budgets={}, runs={}, licences="x"))
        msgs = " | ".join(m for _, m in self.errors())
        for needle in ("budgets must be a list", "runs must be a list", "licences must be a list"):
            self.assertIn(needle, msgs)
        write(self.root, "experiments/demo/experiment.json", "[1]")
        self.assertTrue(any("must be a JSON object" in m for _, m in self.errors()))
        write(self.root, "experiments/demo/experiment.json", "{oops")
        self.assertTrue(any("not valid JSON" in m for _, m in self.errors()))

    def test_non_finite_numbers_are_rejected_and_big_ints_accepted(self):
        self.assertTrue(layout._number(10**400))
        for bad_num in (float("nan"), float("inf"), float("-inf")):
            self.assertFalse(layout._number(bad_num))
            rec = record(
                "demo",
                budgets=[{
                    "cost_unit": "colab_units",
                    "cap": bad_num,
                    "set_by": "the Director",
                    "reconciled": [{"runs": ["r1", "r2"], "measured": bad_num, "why": "shared"}],
                    "phases": [{"name": "p1", "cap": bad_num, "set_by": "the Director", "from": "2026-10-19"}],
                }],
                runs=[{**RUN, "id": "r1", "cost": bad_num, "cap": bad_num, "projected_cost": bad_num}, {**RUN, "id": "r2"}],
            )
            msgs = " | ".join(layout.validate_data(self.root, "demo", rec))
            self.assertIn("budgets[0].cap must be a positive number", msgs)
            self.assertIn("reconciled[0].measured must be a number", msgs)
            self.assertIn("phases[0].cap must be a positive number", msgs)
            self.assertIn("runs[0].cost must be a number", msgs)
            self.assertIn("runs[0].cap must be a positive number", msgs)
            self.assertIn("runs[0].projected_cost must be a number", msgs)

    def test_machine_paths_are_refused(self):
        for value in ("E:/AI/rnd-local/x", "D:\\backup\\y", "see /home/me/z", "~/notes", "\\\\server\\share\\f",
                      # Built in parts so this file carries no home path for the identity scan to flag.
                      "/c/" + "Users/someone/run.sh", "/mnt/c/" + "Users/someone/x", "see /c/" + "Users/someone",
                      "/e/AI/Publisher/receipts"):
            rec = record("demo", runs=[{**RUN, "pins": {"where": value}}])
            self.experiment("demo", rec)
            self.assertTrue(any("machine path" in m for _, m in self.errors()), value)
        # Pod and VM paths carry no identity, and URLs and relative paths aren't machine paths.
        for ok in ("scripts/run.py", "/root/llama.cpp/build", "/content/drive", "/workspace/out",
                   "https://github.com/a/b/c"):
            self.experiment("demo", record("demo", runs=[{**RUN, "pins": {"where": ok}}]))
            self.assertEqual(self.errors(), [], ok)

    def test_path_prefilters_match_regex_exactness_and_mixed_case(self):
        # Built in parts so this file carries no home path for the identity scan to flag.
        u = "Users"
        home_samples = [
            "C:\\" + u + "\\Alice\\x",
            "c:/" + u.lower() + "/bob/y",
            "/mnt/c/" + u + "/carol/z",
            "/" + "HOME/bob/run",
            "/" + "home/alice/x",
            "/" + u.upper() + "/dave/x",
            "/u\u017fers/longs",
            "plain line without keywords",
            "https://github.com/" + "users/bob",
            "see /" + "home/ alone",
            "/root/workspace/out",
        ]
        for s in home_samples:
            self.assertEqual(layout.has_home_path(s), bool(layout.HOME_PATH_RE.search(s)), s)

        machine_samples = [
            "E:/AI/rnd-local/x",
            "D:\\backup\\y",
            "see /" + "home/me/z",
            "~/notes",
            "\\\\server\\share\\f",
            "/c/" + u + "/someone/run.sh",
            "/mnt/c/" + u + "/someone/x",
            "plain text without path delimiters",
            "just words 12345",
            "https://github.com/a/b/c",
            "/root/llama.cpp/build",
        ]
        for s in machine_samples:
            self.assertEqual(layout.has_machine_path(s), bool(layout.MACHINE_PATH_RE.search(s)), s)

    def test_registry_ids_are_read_from_the_library(self):
        self.assertIsNone(layout.registry_ids(self.root))
        write(self.root, "licences/registry.json", json.dumps({"entries": [{"id": "a"}, {"id": "b"}]}))
        self.assertEqual(layout.registry_ids(self.root), {"a", "b"})
        write(self.root, "licences/registry.json", "{bad")
        self.assertIsNone(layout.registry_ids(self.root))

    def test_design_and_template_reject_traversal_and_absolute_paths(self):
        write(self.root, "README.md", "# outside\n")
        write(self.root, "site/src/content/docs/handbook/model-comparisons.md", "x")
        self.experiment("demo")
        for bad_design in ("../../README.md", "../demo/README.md", "/etc/passwd", str(self.root / "README.md")):
            msgs = " | ".join(layout.validate_data(self.root, "demo", record("demo", design=bad_design)))
            self.assertIn("design must name a file in the experiment folder", msgs, bad_design)
        for bad_tpl in ("../../README", "../handbook/model-comparisons", "sub/page", ""):
            msgs = " | ".join(layout.validate_data(self.root, "demo", record("demo", template=bad_tpl)))
            self.assertIn("template must name a handbook page", msgs, bad_tpl)

    def test_private_root_resolves_relative_root_and_library_files_handles_non_utf8(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RND_DATA_PRIVATE", None)
            prev = Path.cwd()
            try:
                os.chdir(self.root)
                self.assertEqual(layout.private_root(Path(".")), self.root.resolve().parent / "rnd-data-private")
            finally:
                os.chdir(prev)

        fake_stdout = b"entries/2026/2026-01-02-sample.md\x00entries/2026/\xffbad.md\x00"
        with mock.patch.object(layout.subprocess, "run", return_value=mock.Mock(stdout=fake_stdout)):
            files = layout.library_files(self.root)
        self.assertEqual(files, ["entries/2026/2026-01-02-sample.md"])


class VocabularyTests(LayoutBase):
    def test_the_shared_vocabulary_covers_the_publishers_outcomes(self):
        # The Publisher's outcome.json values on 2026-10-19, plus the five agreed the same day.
        for v in ("results", "partial", "test", "tooling-fault", "lost-vm", "cap-stop",
                  "boot-fail", "gate-reject", "refused", "no-capacity", "stopped"):
            self.assertIn(v, layout.OUTCOMES)
        self.assertEqual(layout.ALIASES, {"not-assigned": "no-capacity"})  # merged with the Publisher, 2026-10-19
        self.assertNotIn("not-assigned", layout.OUTCOMES)
        self.assertEqual(layout.WHY_NOT_NEEDED, ("results",))
        self.assertEqual(layout.ZERO_COST, ("no-capacity",))

    def test_an_alias_is_refused_and_no_capacity_must_cost_nothing(self):
        self.experiment("demo", record("demo", runs=[{**RUN, "outcome": "not-assigned", "why": "no card"},
                                                     {**RUN, "id": "x2", "outcome": "no-capacity", "why": "no offer",
                                                      "cost": 1.33},
                                                     {**RUN, "id": "x3", "outcome": "no-capacity", "why": "no offer",
                                                      "cost": 0}]))
        msgs = [m for _, m in self.errors()]
        self.assertTrue(any("is an alias; record it as 'no-capacity'" in m for m in msgs))
        self.assertTrue(any("runs[1]: a no-capacity run costs nothing" in m for m in msgs))
        self.assertFalse(any(m.startswith("runs[2]") for m in msgs))
        self.assertEqual(set(layout.COST_BASES), {"rate_x_runtime", "balance", "estimate", "per_call"})
        self.assertEqual(layout.VOCABULARY["schema"], "rnd-run-vocabulary/v1")

    def test_an_api_run_is_billed_per_call_and_per_call_fits_only_api(self):
        api = {**RUN, "id": "cloud-claude", "venue": "api", "hardware": "Claude API", "cost": 66.31,
               "cost_unit": "usd", "cost_basis": "per_call", "cap": 75}
        self.experiment("demo", record("demo", runs=[api,
                                                     {**api, "id": "api-balance", "cost_basis": "balance"},
                                                     {**api, "id": "rig-per-call", "venue": "rig"},
                                                     {**api, "id": "colab-per-call", "venue": "colab"}]))
        msgs = [m for _, m in self.errors()]
        self.assertFalse(any(m.startswith(("runs[0]", "runs[1]")) for m in msgs), msgs)
        self.assertIn("runs[2]: cost_basis per_call fits only venue api, not rig", msgs)
        self.assertIn("runs[3]: cost_basis per_call fits only venue api, not colab", msgs)
        self.assertEqual(len(msgs), 2, msgs)
        self.assertIn("api", layout.VENUES)
        self.assertEqual(layout.BASIS_VENUES, {"per_call": ("api",)})

    def test_records_made_before_the_api_venue_still_validate(self):
        old = [{**RUN, "id": v, "venue": v, "cost_basis": b} for v, b in
               (("rig", "rate_x_runtime"), ("colab", "balance"), ("runpod", "estimate"))]
        self.experiment("demo", record("demo", runs=old))
        self.assertEqual(self.errors(), [])
        # an API cost on the rig venue, as rnd #287 first recorded it, is still a valid record
        self.experiment("legacy", record("legacy", runs=[{**RUN, "venue": "rig", "cost_unit": "usd",
                                                          "cost_basis": "rate_x_runtime"}]))
        self.assertEqual(self.errors(), [])

    def test_a_boot_fail_run_needs_a_why(self):
        self.experiment("demo", record("demo", runs=[{**RUN, "id": "publisher-plan3", "venue": "runpod",
                                                      "cost_unit": "usd", "cost_basis": "balance",
                                                      "outcome": "boot-fail"}]))
        self.assertTrue(any("a boot-fail run needs a why" in m for _, m in self.errors()))


class CommandTests(LayoutBase):
    def test_new_experiment_scaffolds_a_passing_folder(self):
        write(self.root, "site/src/content/docs/handbook/model-comparisons.md", "x")
        code, out, _ = self.run_cli("new-experiment", "probe-x", "--title", "Probe X", "--template", "model-comparisons")
        self.assertEqual(code, 0)
        self.assertIn("experiments/probe-x/experiment.json", out)
        folder = self.root / "experiments" / "probe-x"
        self.assertTrue((folder / "staging").is_dir())
        self.assertIn("# Probe X", (folder / "README.md").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((folder / "experiment.json").read_text())["template"], "model-comparisons")
        self.assertEqual(self.errors(), [])
        code, _, err = self.run_cli("new-experiment", "probe-x")
        self.assertEqual(code, 2)
        self.assertIn("already exists", err)
        code, _, err = self.run_cli("new-experiment", "Bad Name")
        self.assertEqual(code, 2)
        code, _, err = self.run_cli("new-experiment", "other", "--template", "nope")
        self.assertIn("no handbook page", err)
        for bad_tpl in ("../../README", "../model-comparisons", "sub/page", ""):
            code, _, err = self.run_cli("new-experiment", "other2", "--template", bad_tpl)
            self.assertEqual(code, 2, bad_tpl)
            self.assertIn("no handbook page", err, bad_tpl)

    def test_layout_baseline_keeps_reasons_and_refuses_growth(self):
        self.experiment("demo", files={"data/big.jsonl": "x" * (layout.FILE_LIMIT + 1), "data/blind_in.json": "{}"})
        code, out, _ = self.run_cli("layout", "baseline")
        self.assertEqual(code, 0)
        self.assertIn("1 still need a reason", out)
        code, out, _ = self.run_cli("layout", "baseline")  # a rerun with reasons still blank is fine
        self.assertEqual(code, 0)
        base = json.loads((self.root / layout.BASELINE).read_text())
        base["private_allow"]["experiments/demo/data/blind_in.json"] = "published"
        write(self.root, "docs/tag-page.md", f"the tag is {TAG}\n")
        base["private_allow"]["docs/tag-page.md"] = "documents the tag"
        base["private_allow"]["docs/gone.md"] = "a page since deleted"
        write(self.root, layout.BASELINE, json.dumps(base))
        write(self.root, "experiments/demo/data/big.jsonl", "x" * (layout.FILE_LIMIT + 50))
        code, _, err = self.run_cli("layout", "baseline")
        self.assertEqual(code, 1)
        self.assertIn("would grow", err)
        code, out, _ = self.run_cli("layout", "baseline", "--allow-growth")
        self.assertEqual(code, 0)
        self.assertIn("0 still need a reason", out)
        allow = json.loads((self.root / layout.BASELINE).read_text())["private_allow"]
        self.assertEqual(allow.get("docs/tag-page.md"), "documents the tag")
        self.assertNotIn("docs/gone.md", allow)
        write(self.root, layout.BASELINE, "{bad")
        code, _, err = self.run_cli("layout", "baseline")
        self.assertEqual(code, 1)

    def test_rnd_check_reports_layout_errors(self):
        self.experiment("demo", files={"data/sealed_items.json": "{}"})
        code, out, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertIn("looks private", err)

    def test_the_real_library_passes(self):
        repo = Path(__file__).resolve().parent.parent
        problems = layout.check(repo, registry_ids=layout.registry_ids(repo))
        self.assertEqual([p for p in problems if p[0] == "error"], [])

    def test_wave2_layout_regressions(self):
        # F-8e9ea0b1: private tag inside a file > TAG_SCAN_LIMIT outside experiments/ is still caught.
        big_note = write(self.root, "entries/big-leak.md", "")
        big_note.write_bytes((b"a" * 2048) + TAG.encode() + (b"b" * 100))
        with mock.patch.object(layout, "TAG_SCAN_LIMIT", 1024), mock.patch.object(layout, "SCAN_CHUNK_BYTES", 256):
            errs = self.errors()
        self.assertIn(("entries/big-leak.md", "carries the private tag; private files live in rnd-data-private"), errs)
        big_note.unlink()

        # F-b0725acd: non-UTF-8 bytes in JSON readers and non-dict files items degrade cleanly without crashing.
        (self.root / layout.BASELINE).parent.mkdir(parents=True, exist_ok=True)
        (self.root / layout.BASELINE).write_bytes(b"\xff\xfe")
        self.assertTrue(any(w == layout.BASELINE and "not valid JSON" in m for w, m in self.errors()))
        (self.root / layout.BASELINE).unlink()

        self.experiment("badutf8")
        (self.root / "experiments/badutf8/experiment.json").write_bytes(b"\xff\xfe")
        self.assertTrue(any(w == "experiments/badutf8/experiment.json" and "not valid JSON" in m for w, m in self.errors()))

        reg_path = self.root / "licences/registry.json"
        reg_path.parent.mkdir(parents=True, exist_ok=True)
        reg_path.write_bytes(b"\xff\xfe")
        self.assertIsNone(layout.registry_ids(self.root))

        companion = self.root / "rnd-data-private"
        companion.mkdir(parents=True, exist_ok=True)
        (companion / "manifest.json").write_bytes(b"\xff\xfe")
        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}):
            _, msg = layout.private_manifest(self.root)
            self.assertIsNotNone(msg)
            self.assertIn("UnicodeDecodeError", msg)
            (companion / "manifest.json").write_text(json.dumps({"files": ["not-a-dict"]}), encoding="utf-8")
            _, msg2 = layout.private_manifest(self.root)
            self.assertIsNotNone(msg2)

        # F-d7f2221e: malformed private_allow (non-string) and non-int/bool/negative files/experiments in baseline.
        write(self.root, "entries/blind_note.md", "# x\n")
        write(self.root, layout.BASELINE, json.dumps({
            "schema": layout.BASELINE_SCHEMA,
            "files": {"experiments/badutf8/README.md": "100", "experiments/badutf8/b": True, "experiments/badutf8/c": -1},
            "experiments": {"badutf8": None},
            "no_record": [123],
            "private_allow": {"entries/blind_note.md": None, "entries/2026/2026-01-02-sample.md": 42},
        }))
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 1)
        self.assertNotIn("INTERNAL", err)
        self.assertIn("must be a non-negative integer", err)
        self.assertIn("must be a string reason", err)
        code, _, err = self.run_cli("layout", "baseline")
        self.assertEqual(code, 1)
        self.assertIn("BASELINE_INVALID", err)
        self.assertNotIn("INTERNAL", err)

        # F-e0dec32a: non-string why on outcome=results, invalid calendar dates, negative projected_cost.
        bad_rec = record(
            "demo",
            budgets=[{
                "cost_unit": "colab_units",
                "cap": 100,
                "set_by": "the Director",
                "phases": [{"name": "p1", "cap": 100, "set_by": "the Director", "from": "2026-02-30"}],
            }],
            runs=[{
                **RUN,
                "date": "2026-02-30",
                "projected_cost": -5.0,
                "outcome": "results",
                "why": ["not", "a", "string"],
            }],
        )
        self.experiment("demo", bad_rec)
        msgs = " | ".join(layout.validate_data(self.root, "demo", bad_rec))
        self.assertIn("runs[0].why must be a string or null", msgs)
        self.assertIn("runs[0].date must be a valid YYYY-MM-DD calendar date", msgs)
        self.assertIn("runs[0].projected_cost must be a number, 0 or more, or null", msgs)
        self.assertIn("phases[0].from must be a valid YYYY-MM-DD calendar date", msgs)

    def test_private_hash_uppercase_non_utf8_and_nul_binary_handling(self):
        secret_sha = "abcdef0123456789" * 4
        companion = self.root / "rnd-data-private"
        companion.mkdir(parents=True, exist_ok=True)
        (companion / "manifest.json").write_text(
            json.dumps({"files": [{"path": "runs/r1/x.jsonl", "sha256": secret_sha, "bytes": 64}]}),
            encoding="utf-8",
        )
        # 1. Uppercase 64-hex token in text is caught
        write(self.root, "entries/upper.md", f"line 1\nref={secret_sha.upper()}\n")
        # 2. Invalid UTF-8 byte (0xff) without NUL byte does NOT skip hash detection
        non_utf8 = self.root / "entries/non_utf8.log"
        non_utf8.write_bytes(b"bad \xff prefix\ntoken=" + secret_sha.upper().encode("ascii") + b"\n")
        # 3. Binary file containing NUL byte (0x00) is skipped by text hash scanning
        nul_bin = self.root / "entries/binary.bin"
        nul_bin.write_bytes(b"header\x00\n" + secret_sha.encode("ascii") + b"\n")

        with mock.patch.dict(os.environ, {"RND_DATA_PRIVATE": str(companion)}):
            probs = layout.check(self.root, files=["entries/upper.md", "entries/non_utf8.log", "entries/binary.bin"])

        where_set = {w for lvl, w, _m in probs if lvl == "error"}
        self.assertIn("entries/upper.md:2", where_set)
        self.assertIn("entries/non_utf8.log:2", where_set)
        self.assertNotIn("entries/binary.bin:2", where_set)
        self.assertFalse(any(secret_sha in m.lower() for _l, _w, m in probs))
