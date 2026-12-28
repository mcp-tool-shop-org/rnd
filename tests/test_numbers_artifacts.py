"""Tests for generalized experiment JSON artifact number bindings and path safety."""

import json
import os

from mcptoolshop_rnd import numbers

from .test_cli import CliBase
from .test_rnd import ENTRY, write


class ExperimentJsonBindingTests(CliBase):
    def test_parse_spec_accepts_results_and_data_json_artifacts(self):
        valid = [
            ("experiments/demo/results.json#accuracy:.1%", "experiments/demo/results.json", "accuracy", ".1%"),
            (
                "experiments/openjev-vs-jev/results/compare.json#models.kev4b.auc:.2f",
                "experiments/openjev-vs-jev/results/compare.json",
                "models.kev4b.auc",
                ".2f",
            ),
            (
                "experiments/etv-narrator/results/s2-recheck/SUMMARY-all-rules.json#score:.3f",
                "experiments/etv-narrator/results/s2-recheck/SUMMARY-all-rules.json",
                "score",
                ".3f",
            ),
            (
                "experiments/natural-errors/data/gold.json#agreement.item_kappa_error_vs_not:.2f",
                "experiments/natural-errors/data/gold.json",
                "agreement.item_kappa_error_vs_not",
                ".2f",
            ),
            (
                "experiments/colab-golden-path/data/windows/window2-20261017/outcome.json#spent:.2f",
                "experiments/colab-golden-path/data/windows/window2-20261017/outcome.json",
                "spent",
                ".2f",
            ),
        ]
        for spec, exp_file, exp_key, exp_fmt in valid:
            self.assertEqual(numbers.parse_spec(spec), (exp_file, exp_key, exp_fmt))

    def test_parse_spec_rejects_traversal_absolute_non_json_and_staging(self):
        invalid = [
            "experiments/demo/results/../secret.json#x:d",
            "experiments/../demo/results.json#x:d",
            "/experiments/demo/results.json#x:d",
            "experiments/demo/results/out.txt#x:d",
            "experiments/demo/data/out.yaml#x:d",
            "experiments/demo/staging/out.json#x:d",
            "experiments/demo/results/staging/out.json#x:d",
            "experiments/demo/data/staging/nested/out.json#x:d",
            "experiments/demo/other.json#x:d",
            "experiments/demo/results/.hidden.json#x:d",
            "experiments/demo/results\\out.json#x:d",
            "experiments/demo/results/out.json\n#x:d",
        ]
        for spec in invalid:
            with self.assertRaises(numbers.NumbersError, msg=spec) as ctx:
                numbers.parse_spec(spec)
            self.assertEqual(ctx.exception.code, "BAD_BINDING", spec)
            self.assertIn("experiments/<id>/results/<file>.json", ctx.exception.hint)
            self.assertIn("experiments/<id>/data/<file>.json", ctx.exception.hint)

    def test_resolve_key_supports_nested_dicts_and_list_indices(self):
        data = {
            "models": {
                "kev4b": {
                    "auc_ci": [0.4393, 0.6388],
                },
            },
            "seeds": [{"accuracy": 0.963}, {"accuracy": 0.956}],
        }
        self.assertEqual(numbers.format_bound_value(data, "experiments/demo/results/c.json", "models.kev4b.auc_ci.0", ".2f"), "0.44")
        self.assertEqual(numbers.format_bound_value(data, "experiments/demo/results/c.json", "models.kev4b.auc_ci.1", ".2f"), "0.64")
        self.assertEqual(numbers.format_bound_value(data, "experiments/demo/results/c.json", "seeds.1.accuracy", ".3f"), "0.956")

        for bad_key in ("models.kev4b.auc_ci.2", "models.kev4b.auc_ci.-1", "models.kev4b.auc_ci.foo"):
            with self.assertRaises(numbers.NumbersError) as ctx:
                numbers.format_bound_value(data, "experiments/demo/results/c.json", bad_key, ".2f")
            self.assertEqual(ctx.exception.code, "MISSING_KEY")

    def test_load_results_file_blocks_traversal_staging_machine_paths_and_non_objects(self):
        write(self.root, "experiments/demo/staging/secret.json", json.dumps({"x": 1}))
        write(self.root, "experiments/demo/results/staging/secret.json", json.dumps({"x": 1}))
        write(self.root, "experiments/demo/results/array.json", json.dumps([1, 2, 3]))
        sample_win_path = "C:/" + "Users" + "/alice/secret.txt"
        write(self.root, "experiments/demo/data/leaked.json", json.dumps({"path": sample_win_path, "x": 1}))

        for bad_rel in (
            "experiments/demo/results/../secret.json",
            "experiments/demo/staging/secret.json",
            "experiments/demo/results/staging/secret.json",
            "/etc/passwd",
            "experiments\\demo\\results.json",
        ):
            data, err = numbers.load_results_file(self.root, bad_rel)
            self.assertIsNone(data, bad_rel)
            self.assertIsNotNone(err, bad_rel)

        data, err = numbers.load_results_file(self.root, "experiments/demo/results/array.json")
        self.assertIsNone(data)
        self.assertIn("JSON object", err)

        data, err = numbers.load_results_file(self.root, "experiments/demo/data/leaked.json")
        self.assertIsNone(data)
        self.assertIn("machine path", err)

    def test_load_results_file_blocks_escaping_and_staging_symlinks(self):
        outside = self.root.parent / "outside-secret.json"
        outside.write_text(json.dumps({"x": 42}), encoding="utf-8")
        write(self.root, "experiments/demo/staging/private.json", json.dumps({"x": 7}))
        write(self.root, "experiments/other/results/other.json", json.dumps({"x": 9}))
        results_dir = self.root / "experiments" / "demo" / "results"
        results_dir.mkdir(parents=True, exist_ok=True)

        escape_link = results_dir / "escape.json"
        staging_link = results_dir / "to-staging.json"
        cross_exp_link = results_dir / "to-other.json"
        try:
            os.symlink(outside, escape_link)
            os.symlink(self.root / "experiments" / "demo" / "staging" / "private.json", staging_link)
            os.symlink(self.root / "experiments" / "other" / "results" / "other.json", cross_exp_link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this platform")

        try:
            data, err = numbers.load_results_file(self.root, "experiments/demo/results/escape.json")
            self.assertIsNone(data)
            self.assertIn("escapes", err)

            data, err = numbers.load_results_file(self.root, "experiments/demo/results/to-staging.json")
            self.assertIsNone(data)
            self.assertIn("staging/", err)

            data, err = numbers.load_results_file(self.root, "experiments/demo/results/to-other.json")
            self.assertIsNone(data)
            self.assertIn("escapes", err)
        finally:
            if outside.exists():
                outside.unlink()

    def test_sync_and_check_with_nested_results_and_data_json_and_warning_text(self):
        code, _, _ = self.run_cli("new-experiment", "demo")
        self.assertEqual(code, 0)
        write(
            self.root,
            "experiments/demo/results/compare.json",
            json.dumps({"n": 124, "models": {"m1": {"auc": 0.5406, "auc_ci": [0.4393, 0.6388]}}}),
        )
        write(
            self.root,
            "experiments/demo/data/windows/w1/outcome.json",
            json.dumps({"spent": 6.6}),
        )
        write(
            self.root,
            "entries/2026/2026-01-20-bound.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-20-bound").replace(
                "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                "- [verified] On 124<!-- rnd:experiments/demo/results/compare.json#n:d --> items, "
                "AUC was 0.50<!-- rnd:experiments/demo/results/compare.json#models.m1.auc:.2f --> "
                "[0.44<!-- rnd:experiments/demo/results/compare.json#models.m1.auc_ci.0:.2f -->, "
                "0.64<!-- rnd:experiments/demo/results/compare.json#models.m1.auc_ci.1:.2f -->] "
                "and cost 6.60<!-- rnd:experiments/demo/data/windows/w1/outcome.json#spent:.2f --> CU. "
                "(via: experiments/demo/results/compare.json, 2026-01-20)",
            ),
        )

        # sync --check detects the drifted AUC literal (0.50 vs 0.54)
        code, out, _ = self.run_cli("sync", "--check", "--json")
        self.assertEqual(code, 1)
        rep = json.loads(out)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["bindings"], 5)
        self.assertEqual(len(rep["changed"]), 1)
        self.assertEqual(rep["changed"][0]["was"], "0.50")
        self.assertEqual(rep["changed"][0]["now"], "0.54")

        # sync fixes the drifted literal; subsequent sync --check and check pass cleanly
        code, _, _ = self.run_cli("sync")
        self.assertEqual(code, 0)
        code, out, _ = self.run_cli("sync", "--check", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(out)["ok"])
        code, out, _ = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("0 errors, 0 warnings", out)

        # New experiment-backed claim with unbound numbers emits actionable guidance for results/ and data/
        write(
            self.root,
            "entries/2026/2026-01-21-unbound.md",
            ENTRY.replace("2026-01-02-sample", "2026-01-21-unbound").replace(
                "- [verified] Graphs replay with one call. (via: NVIDIA docs, 2026-01-02)",
                "- [verified] Model scored 0.88 on demo. (via: experiments/demo/results/compare.json, 2026-01-21)",
            ),
        )
        code, _, err = self.run_cli("check")
        self.assertEqual(code, 0)
        self.assertIn("experiments/<id>/results/<file>.json#<key>:<fmt>", err)
        self.assertIn("experiments/<id>/data/<file>.json#<key>:<fmt>", err)

    def test_sync_help_mentions_experiment_json_artifacts(self):
        code, out, _ = self.run_cli("--help")
        self.assertEqual(code, 0)
        self.assertIn("experiment JSON artifacts", " ".join(out.split()))
