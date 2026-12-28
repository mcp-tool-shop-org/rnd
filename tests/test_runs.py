"""Run records: outcome.json mapped onto a run, written into experiment.json, and the index's record tables
(runs, budgets, files, manifest_files, copies) with `rnd runs`, `rnd ledger` and `rnd where`."""

import json
import os
from unittest import mock

from mcptoolshop_rnd import layout, runs, store

from .test_cli import CliBase
from .test_rnd import write

OUTCOME = {"window": "14b", "card": "A100", "cap": 15.2, "spent": 6.4, "basis": "rate_x_runtime",
           "outcome": "results", "why": "80 of 80 scored", "date": "2026-10-19", "commit": "6ee4fb7"}


def record(name, **over):
    r = {"schema": "rnd-experiment/v1", "name": name, "status": "running", "design": "README.md",
         "template": None, "budgets": [{"cost_unit": "colab_units", "cap": 300, "set_by": "the Director"}],
         "licences": [], "runs": []}
    r.update(over)
    return r


class RunsBase(CliBase):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"RND_DATA": str(self.root / "rnd-data"),
                                           "RND_DATA_PRIVATE": str(self.root / "rnd-data-private")})
        env.start()
        self.addCleanup(env.stop)
        write(self.root, "experiments/demo/README.md", "# demo\n")
        write(self.root, "experiments/demo/experiment.json", json.dumps(record("demo")))

    def outcome(self, name="outcome.json", **over):
        d = dict(OUTCOME)
        d.update(over)
        return str(write(self.root, f"receipts/{name}", json.dumps({k: v for k, v in d.items() if v is not None})))

    def saved(self):
        return json.loads((self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8"))


class FromOutcomeTests(RunsBase):
    def test_the_publishers_fields_map_onto_a_run(self):
        run = runs.from_outcome(OUTCOME, venue="colab", cost_unit="colab_units")
        self.assertEqual((run["id"], run["hardware"], run["cost"], run["cost_basis"], run["cap"]),
                         ("14b", "A100", 6.4, "rate_x_runtime", 15.2))
        self.assertEqual(run["pins"], {"commit": "6ee4fb7"})
        self.assertIsNone(run["projected_cost"])
        self.assertEqual(layout.validate_data(self.root, "demo", record("demo", runs=[run])), [])

    def test_an_api_outcome_maps_onto_an_api_run(self):
        run = runs.from_outcome({**OUTCOME, "window": "cloud-claude", "card": "Claude API", "spent": 66.31,
                                 "basis": "per_call", "cap": 75}, venue="api", cost_unit="usd")
        self.assertEqual((run["venue"], run["cost_basis"], run["cost_unit"]), ("api", "per_call", "usd"))
        self.assertEqual(layout.validate_data(self.root, "demo", record("demo", runs=[run])), [])

    def test_an_alias_is_mapped_and_never_stored(self):
        run = runs.from_outcome({**OUTCOME, "outcome": "not-assigned", "spent": 0}, venue="colab",
                                cost_unit="colab_units")
        self.assertEqual(run["outcome"], "no-capacity")

    def test_given_values_fill_gaps_but_never_override(self):
        bare = {k: v for k, v in OUTCOME.items() if k != "date"}
        run = runs.from_outcome(bare, venue="colab", cost_unit="colab_units", date="2026-10-19",
                                pins={"role-set": "6ee4fb7"})
        self.assertEqual(run["date"], "2026-10-19")
        self.assertEqual(run["pins"], {"commit": "6ee4fb7", "role-set": "6ee4fb7"})
        with self.assertRaises(runs.RecordError) as ctx:
            runs.from_outcome(OUTCOME, venue="colab", cost_unit="colab_units", date="2026-10-20")
        self.assertEqual(ctx.exception.code, "OUTCOME_CONFLICT")
        self.assertEqual(ctx.exception.exit_code, 2)
        with self.assertRaises(runs.RecordError) as ctx:
            runs.from_outcome({**OUTCOME, "pins": {"seed": "0"}}, venue="colab", cost_unit="colab_units",
                              pins={"seed": "1"})
        self.assertEqual(ctx.exception.code, "OUTCOME_CONFLICT")
        self.assertEqual(ctx.exception.exit_code, 2)
        self.assertTrue(ctx.exception.hint)

    def test_missing_fields_and_bad_shapes_are_refused(self):
        with self.assertRaises(runs.RecordError) as ctx:
            runs.from_outcome(OUTCOME)
        self.assertIn("venue", str(ctx.exception))
        self.assertIn("cost_unit", str(ctx.exception))
        self.assertEqual(ctx.exception.exit_code, 2)
        for bad in (["not", "an", "object"], {"run": "bad"}, {"pins": ["bad"], "window": "w"}):
            with self.assertRaises(runs.RecordError) as ctx:
                runs.from_outcome(bad)
            self.assertEqual(ctx.exception.code, "OUTCOME_SHAPE")
            self.assertEqual(ctx.exception.exit_code, 2)
            self.assertTrue(ctx.exception.hint)


class RecordCommandTests(RunsBase):
    def test_record_adds_then_refuses_a_duplicate_then_replaces(self):
        src = self.outcome()
        code, out, _ = self.run_cli("runs", "record", "--experiment", "demo", "--from", src,
                                    "--venue", "colab", "--cost-unit", "colab_units", "--pin", "seed=0")
        self.assertEqual(code, 0, out)
        self.assertIn("added run 14b", out)
        self.assertEqual(self.saved()["runs"][0]["pins"], {"commit": "6ee4fb7", "seed": "0"})
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", src,
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 1)
        self.assertIn("already recorded", err)
        src2 = self.outcome("o2.json", spent=6.06, basis="balance")
        code, out, _ = self.run_cli("runs", "record", "--experiment", "demo", "--from", src2, "--venue", "colab",
                                    "--cost-unit", "colab_units", "--replace", "--json")
        self.assertEqual(code, 0)
        rec_json = json.loads(out)
        self.assertEqual(rec_json["action"], "replaced")
        self.assertEqual(rec_json["experiment"], "demo")
        self.assertEqual(rec_json["run"]["id"], "14b")
        self.assertEqual(len(self.saved()["runs"]), 1)
        self.assertEqual(self.saved()["runs"][0]["cost"], 6.06)

    def test_nothing_is_written_when_the_record_would_be_invalid(self):
        before = (self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8")
        bad = self.outcome(why=None, outcome="lost-vm")  # a lost-vm run needs a why
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", bad,
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 1)
        self.assertIn("needs a why", err)
        self.assertIn("nothing was written", err)
        leak = self.outcome("leak.json", why="see /mnt/c/" + "Users/someone/log")
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", leak,
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertIn("machine path", err)
        self.assertEqual((self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8"), before)

    def test_usage_errors(self):
        self.assertEqual(self.run_cli("runs", "record", "--experiment", "demo")[0], 2)
        self.assertEqual(self.run_cli("runs", "record", "--experiment", "demo", "--from", "nope.json")[0], 2)
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", self.outcome(),
                                    "--venue", "colab", "--cost-unit", "colab_units", "--pin", "bad")
        self.assertEqual(code, 2)
        code, _, err = self.run_cli("runs", "record", "--experiment", "nope", "--from", self.outcome(),
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 2)
        self.assertIn("doesn't exist", err)
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", self.outcome())
        self.assertEqual(code, 2)
        self.assertIn("OUTCOME_MISSING", err)
        write(self.root, "experiments/demo/experiment.json", "{broken")
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", self.outcome(),
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 1)
        self.assertIn("not valid JSON", err)
        self.assertIn("hint:", err)

        for bad_content in ("[]", '{"schema": "rnd-experiment/v1", "runs": null}', '{"schema": "rnd-experiment/v1", "runs": {}}'):
            write(self.root, "experiments/demo/experiment.json", bad_content)
            code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", self.outcome(),
                                        "--venue", "colab", "--cost-unit", "colab_units")
            self.assertEqual(code, 1)
            self.assertIn("RECORD_INVALID", err)

        (self.root / "experiments/demo/experiment.json").write_bytes(b"\xff\xfe")
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", self.outcome(),
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 1)
        self.assertIn("RECORD_INVALID", err)
        self.assertIn("could not be read", err)
        self.assertNotIn("not valid JSON", err)

        bad_utf8_outcome = self.root / "receipts/bad-bytes.json"
        bad_utf8_outcome.write_bytes(b"\xff\xfe")
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", str(bad_utf8_outcome),
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 2)
        self.assertIn("OUTCOME_UNREADABLE", err)

        # Re-seed clean valid experiment.json first.
        write(self.root, "experiments/demo/experiment.json", json.dumps(record("demo")))
        before_exp = (self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8")
        nan_outcome = write(self.root, "receipts/nan.json", '{"window": "w_nan", "card": "A100", "spent": NaN, "basis": "balance", "outcome": "results", "why": "x", "date": "2026-10-19"}')
        code, _, err = self.run_cli("runs", "record", "--experiment", "demo", "--from", str(nan_outcome),
                                    "--venue", "colab", "--cost-unit", "colab_units")
        self.assertEqual(code, 1)
        self.assertIn("RECORD_INVALID", err)
        self.assertEqual((self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8"), before_exp)

        with self.assertRaises(runs.RecordError) as ctx:
            runs.record(self.root, "demo", runs.from_outcome(OUTCOME, venue="colab", cost_unit="colab_units",
                                                              pins={"bad_nan": float("nan")}))
        self.assertEqual(ctx.exception.code, "RECORD_INVALID")
        self.assertEqual((self.root / "experiments/demo/experiment.json").read_text(encoding="utf-8"), before_exp)

    def test_record_is_atomic_on_replace_failure(self):
        from mcptoolshop_rnd import release
        exp_path = self.root / "experiments/demo/experiment.json"
        before = exp_path.read_bytes()
        with mock.patch.object(release.os, "replace", side_effect=PermissionError(13, "denied")):
            with self.assertRaises(PermissionError):
                runs.record(self.root, "demo", runs.from_outcome(OUTCOME, venue="colab", cost_unit="colab_units"))
        self.assertEqual(exp_path.read_bytes(), before)
        self.assertEqual(list(exp_path.parent.glob(".*.tmp")), [])


class IndexTests(RunsBase):
    def fill(self):
        for i, (spent, basis, unit, outcome) in enumerate([(6.4, "rate_x_runtime", "colab_units", "results"),
                                                            (0.24, "balance", "colab_units", "tooling-fault"),
                                                            (1.33, "balance", "usd", "boot-fail")]):
            src = self.outcome(f"o{i}.json", window=f"w{i}", spent=spent, basis=basis, outcome=outcome,
                               why="why" if outcome != "results" else "done")
            venue = "runpod" if unit == "usd" else "colab"
            self.assertEqual(self.run_cli("runs", "record", "--experiment", "demo", "--from", src, "--venue", venue,
                                          "--cost-unit", unit)[0], 0)

    def test_runs_lists_and_filters(self):
        self.fill()
        code, out, _ = self.run_cli("runs")
        self.assertEqual(code, 0)
        self.assertEqual(out.count("demo"), 3)
        code, out, _ = self.run_cli("runs", "--venue", "runpod", "--json")
        rows = json.loads(out)
        self.assertEqual([r["id"] for r in rows], ["w2"])
        self.assertEqual(rows[0]["pins"], {"commit": "6ee4fb7"})
        code, out, _ = self.run_cli("runs", "--pin", "nomatch")
        self.assertIn("no runs", out)
        self.assertEqual(len(json.loads(self.run_cli("runs", "--outcome", "results", "--cost-unit",
                                                     "colab_units", "--experiment", "demo", "--json")[1])), 1)

        # KEY=VALUE pin filtering matches parsed pins dict, alongside substring matching.
        src_p = self.outcome("o_pin.json", window="w_pin", spent=1.0, basis="balance", outcome="results")
        self.assertEqual(self.run_cli(
            "runs", "record", "--experiment", "demo", "--from", src_p,
            "--venue", "colab", "--cost-unit", "colab_units",
            "--pin", "role-set=47a5882", "--pin", "seed=0",
        )[0], 0)
        code, out, err = self.run_cli("runs", "--pin", "role-set=47a5882", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual([r["id"] for r in json.loads(out)], ["w_pin"])
        code, out, _ = self.run_cli("runs", "--pin", "role-set=47a5882", "--pin", "seed=0", "--json")
        self.assertEqual([r["id"] for r in json.loads(out)], ["w_pin"])
        code, out, _ = self.run_cli("runs", "--pin", "47a5882", "--json")
        self.assertEqual([r["id"] for r in json.loads(out)], ["w_pin"])
        code, out, _ = self.run_cli("runs", "--pin", "role-set=other")
        self.assertIn("no runs", out)
        for bad_pin in ("=47a5882", "role-set="):
            code, _, err = self.run_cli("runs", "--pin", bad_pin)
            self.assertEqual(code, 2, bad_pin)
            self.assertIn("RUNS_USAGE", err, bad_pin)

    def test_ledger_keeps_units_apart(self):
        self.fill()
        code, out, _ = self.run_cli("ledger", "demo", "--json")
        self.assertEqual(code, 0)
        units = {u["cost_unit"]: u for u in json.loads(out)["units"]}
        self.assertAlmostEqual(units["colab_units"]["spent"], 6.64)
        self.assertEqual(units["colab_units"]["cap"], 300)
        self.assertAlmostEqual(units["colab_units"]["left"], 293.36)
        self.assertEqual(units["colab_units"]["by_basis"], {"balance": 0.24, "rate_x_runtime": 6.4})
        self.assertEqual((units["usd"]["spent"], units["usd"]["cap"]), (1.33, None))
        code, out, _ = self.run_cli("ledger", "demo")
        self.assertIn("never added across units", out)
        self.assertIn("no budget", out)
        self.assertEqual(self.run_cli("ledger", "nope")[0], 2)
        write(self.root, "experiments/empty/README.md", "x")
        write(self.root, "experiments/empty/experiment.json", json.dumps(record("empty", budgets=[])))
        self.assertIn("no budgets and no runs", self.run_cli("ledger", "empty")[1])

    def test_where_finds_git_pack_and_rnd_data_copies(self):
        payload = write(self.root, "experiments/demo/data/a.json", '{"a": 1}')
        sha = layout.sha256(payload)
        write(self.root, "datapacks/demo/datapack.json", json.dumps({
            "name": "demo", "licences": [{"applies_to": "data/*.json", "licence": "MIT"}],
            "files": [{"path": "data/a.json", "bytes": payload.stat().st_size, "sha256": sha}]}))
        write(self.root, "datapacks/demo/hosted.json", json.dumps({"url": "https://hf.example/d", "revision": "abc"}))
        write(self.root, "rnd-data/runs/w0/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA, "id": "w0", "files": [{"path": "out/a.json", "sha256": sha,
                                                                      "bytes": 8, "tier": "T4"}],
            "copies": [{"sha256": sha, "store": "d", "location": "runs/w0/out/a.json"}]}))
        write(self.root, "rnd-data/runs/bad/manifest.json", "{broken")
        write(self.root, "rnd-data-private/manifest.json", json.dumps({
            "schema": runs.RNDDATA_PRIVATE_SCHEMA, "files": [{"path": "k.json", "sha256": "f" * 64, "bytes": 3}],
            "copies": [{"sha256": "f" * 64, "store": "rnd-data-private", "location": "private/k.json"}]}))
        code, out, _ = self.run_cli("where", sha[:10], "--json")
        self.assertEqual(code, 0)
        f = json.loads(out)[0]
        self.assertEqual((f["tier"], f["licence"]), ("T3", "MIT"))
        stores = {c["store"] for c in f["copies"]}
        self.assertEqual(stores, {"git", "hf", "d"})  # copies come only from each manifest's own list
        self.assertIn("https://hf.example/d@abc/data/a.json", {c["location"] for c in f["copies"]})
        self.assertIn("as datapack:demo:data/a.json", self.run_cli("where", "data/a.json")[1])
        self.assertEqual(json.loads(self.run_cli("where", "k.json", "--json")[1])[0]["tier"], "T5")
        self.assertEqual(self.run_cli("where", "nothing-here.txt")[0], 2)

        # Escaped SQL LIKE wildcards in `rnd where`: _ and % must match literally.
        p_wild = write(self.root, "experiments/demo/data/file_1.json", '{"w": 1}')
        p_other = write(self.root, "experiments/demo/data/filex1.json", '{"w": 2}')
        p_pct = write(self.root, "experiments/demo/data/rate_100%.json", '{"w": 3}')
        self.assertEqual(self.run_cli("build")[0], 0)
        got_wild = json.loads(self.run_cli("where", "file_1.json", "--json")[1])
        self.assertEqual([r["sha256"] for r in got_wild], [layout.sha256(p_wild)])
        self.assertNotEqual(layout.sha256(p_wild), layout.sha256(p_other))
        got_pct = json.loads(self.run_cli("where", "rate_100%.json", "--json")[1])
        self.assertEqual([r["sha256"] for r in got_pct], [layout.sha256(p_pct)])
        self.assertEqual(self.run_cli("where", "rate_100%.txt")[0], 2)
        counts, problems = store.build(self.root, self.root / "x.db")
        self.assertTrue(any(p.level == "warning" and "rnd-data/runs/bad" in p.path for p in problems))
        write(self.root, "rnd-data/runs/w9/manifest.json", json.dumps({"schema": "wrong", "files": []}))
        _, problems = store.build(self.root, self.root / "y.db")
        self.assertTrue(any("schema must be" in p.message for p in problems))

    def test_an_invalid_record_stops_the_build(self):
        write(self.root, "experiments/demo/experiment.json", json.dumps(record("demo", status="done")))
        counts, problems = store.build(self.root, self.root / "z.db")
        self.assertIsNone(counts)
        self.assertTrue(any("status must be" in p.message for p in problems))

    def test_a_bad_pack_manifest_or_hosted_file_is_skipped(self):
        write(self.root, "datapacks/broken/datapack.json", "{broken")
        write(self.root, "datapacks/ok/datapack.json", json.dumps({"name": "ok", "files": [
            {"path": "x.json", "bytes": 1, "sha256": "e" * 64}]}))
        write(self.root, "datapacks/ok/hosted.json", "{bad")
        write(self.root, "datapacks/ok2/datapack.json", json.dumps({"name": "ok2", "files": [
            {"path": "y.json", "bytes": 1, "sha256": "d" * 64}]}))
        write(self.root, "datapacks/ok2/hosted.json", "[]")
        write(self.root, "rnd-data/runs/list-manifest/manifest.json", "[]")
        write(self.root, "experiments/older/README.md", "no record yet")  # listed in the baseline; skipped here
        rows, probs = runs.index_rows(self.root)
        self.assertIn(("e" * 64, "unhosted", ""), rows["copies"])
        self.assertIn(("d" * 64, "unhosted", ""), rows["copies"])
        self.assertEqual([r[0] for r in rows["experiments"]], ["demo"])
        self.assertTrue(any("rnd-data/runs/list-manifest/manifest.json" in p[1] for p in probs))

    def test_rnd_data_root_resolves_relative_root(self):
        from pathlib import Path
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("RND_DATA", None)
            prev = Path.cwd()
            try:
                os.chdir(self.root)
                self.assertEqual(runs.rnd_data_root(Path(".")), self.root.resolve().parent / "rnd-data")
            finally:
                os.chdir(prev)

    def test_the_schema_is_part_of_the_fingerprint(self):
        self.assertTrue(store.fingerprint(self.root).startswith(store.SCHEMA_ID + ":"))


class RunObjectTests(RunsBase):
    RUN = {"id": "14f", "venue": "colab", "hardware": "A100", "date": "2026-10-19", "cost": 0.54,
           "cost_unit": "colab_units", "cost_basis": "estimate", "cap": None, "projected_cost": None,
           "outcome": "test", "why": "pre-step rung try 5", "raw_manifest_id": None, "pins": {"role-set": "89b5f2e"}}

    def test_a_run_object_is_read_as_written(self):
        run = runs.from_outcome({"window": "ignored", "spent": 99, "run": self.RUN})
        self.assertEqual(run, self.RUN)
        self.assertEqual(runs.from_outcome({"run": {**self.RUN, "outcome": "not-assigned", "cost": 0}})["outcome"],
                         "no-capacity")

    def test_non_mapping_pins_are_refused_not_raised(self):
        for bad in ([1], ["ab"], 1, "x", [], "", 0, False):
            with self.assertRaises(runs.RecordError):
                runs.from_outcome({"run": {**self.RUN, "pins": bad}})
            with self.assertRaises(runs.RecordError):
                runs.from_outcome({"pins": bad, "window": "w", "date": "2026-10-23"})

    def test_an_unhashable_outcome_is_reported_not_raised(self):
        for bad in ([], {}):
            run = runs.from_outcome({"run": {**self.RUN, "outcome": bad}})
            self.assertEqual(run["outcome"], bad)
            problems = layout.validate_data(self.root, "demo", record("demo", runs=[run]))
            self.assertIn("runs[0].outcome must be one of", " ".join(problems))

    def test_options_must_agree_with_a_run_object(self):
        self.assertEqual(runs.from_outcome({"run": self.RUN}, venue="colab")["venue"], "colab")
        with self.assertRaises(runs.RecordError):
            runs.from_outcome({"run": self.RUN}, venue="runpod")
        with self.assertRaises(runs.RecordError):
            runs.from_outcome({"run": ["not", "an", "object"]})

    def test_record_from_a_publisher_file(self):
        src = write(self.root, "receipts/rung/try5/outcome.json", json.dumps({"notes": "free-form", "run": self.RUN}))
        code, out, _ = self.run_cli("runs", "record", "--experiment", "demo", "--from", str(src))
        self.assertEqual(code, 0, out)
        self.assertEqual(self.saved()["runs"][0], self.RUN)


class BudgetRuleTests(RunsBase):
    def runs_(self):
        base = dict(RunObjectTests.RUN)
        return [{**base, "id": i, "cost": c} for i, c in (("1", 2.37), ("4", 1.39), ("5", 7.58), ("6", 0.5))]

    def test_excludes_and_reconciled_change_what_the_ledger_counts(self):
        rec = record("demo", runs=self.runs_(), budgets=[{
            "cost_unit": "colab_units", "cap": 300, "set_by": "the Director",
            "excludes": ["1"], "excludes_why": "before the budget began",
            "reconciled": [{"runs": ["4", "5"], "measured": 8.5, "why": "overlapped; balance read 8.5"}]}])
        write(self.root, "experiments/demo/experiment.json", json.dumps(rec))
        self.assertEqual(layout.validate_data(self.root, "demo", rec), [])
        unit = json.loads(self.run_cli("ledger", "demo", "--json")[1])["units"][0]
        self.assertAlmostEqual(unit["spent"], 9.0)  # measured 8.5 for 4+5, plus 6's own 0.5; 1 is outside
        self.assertEqual(unit["runs"], 3)
        self.assertEqual(unit["outside_cap"]["runs"], ["1"])
        self.assertEqual(unit["reconciled"][0]["runs_estimated"], 8.97)
        self.assertEqual(unit["by_basis"], {"estimate": 0.5, "reconciled": 8.5})
        out = self.run_cli("ledger", "demo")[1]
        self.assertIn("count as their measured 8.5", out)
        self.assertIn("outside the cap: 2.37 over 1", out)

    def test_the_budget_rules_are_checked(self):
        bad = record("demo", runs=self.runs_(), budgets=[{
            "cost_unit": "colab_units", "cap": 300, "set_by": "x", "excludes": ["1", "9"],
            "reconciled": [{"runs": ["1", "4"], "measured": -1, "why": ""}, {"runs": ["5"], "measured": 1, "why": "x",
                                                                              "extra": 1}, "x"]},
            {"cost_unit": "usd", "cap": 5, "set_by": "x", "excludes": "1", "excludes_why": "y", "reconciled": {}},
            {"cost_unit": "rig_hours", "cap": 5, "set_by": "x", "excludes_why": "y", "excludes": ["4"]},
            {"cost_unit": "colab_units", "cap": 1, "set_by": "x", "excludes_why": "lonely"}])
        msgs = " | ".join(layout.validate_data(self.root, "demo", bad))
        for needle in ("excludes needs an excludes_why", "names '9', which is not a recorded run",
                       "is named in both excludes and reconciled[0]", "reconciled[0].measured",
                       "reconciled[0].why", "reconciled[1] needs exactly", "reconciled[1].runs must list two",
                       "reconciled[2] must be an object", "budgets[1].excludes must be a list",
                       "budgets[1].reconciled must be a list", "a run in colab_units, not rig_hours",
                       "excludes_why without excludes"):
            self.assertIn(needle, msgs)


class PhaseBudgetTests(RunsBase):
    """A budget split into phases, each with its own cap (the Director's phase budgets, 2026-10-22)."""

    def runs_(self):
        base = dict(RunObjectTests.RUN)
        rows = (("1", 2.37, "2026-10-15"), ("4", 1.39, "2026-10-17"),
                ("5", 7.58, "2026-10-17"), ("6", 0.5, "2026-10-19"), ("15a", 3.0, "2026-10-21"), ("15b", 2.0, "2026-10-22"))
        return [{**base, "id": i, "cost": c, "date": d} for i, c, d in rows]

    def budget(self, **over):
        b = {"cost_unit": "colab_units", "cap": 400, "set_by": "the Director, 2026-10-22",
             "excludes": ["1"], "excludes_why": "before the budget began",
             "reconciled": [{"runs": ["4", "5"], "measured": 8.5, "why": "overlapped; balance read 8.5"}],
             "phases": [{"name": "0-4", "cap": 300, "set_by": "the Director, 2026-10-18", "from": "2026-10-16", "closed": True},
                        {"name": "5", "cap": 400, "set_by": "the Director, 2026-10-22", "from": "2026-10-21"}]}
        b.update(over)
        return b

    def test_the_ledger_reports_each_phase_against_its_own_cap(self):
        rec = record("demo", runs=self.runs_(), budgets=[self.budget()])
        write(self.root, "experiments/demo/experiment.json", json.dumps(rec))
        self.assertEqual(layout.validate_data(self.root, "demo", rec), [])
        unit = json.loads(self.run_cli("ledger", "demo", "--json")[1])["units"][0]
        first, current = unit["phases"]
        self.assertEqual((first["name"], first["spent"], first["runs"], first["closed"]), ("0-4", 9.0, 3, True))
        self.assertEqual(first["left"], 291.0)  # 4+5 at their measured 8.5, plus 6's 0.5; 1 is excluded
        self.assertEqual((current["spent"], current["runs"], current["left"]), (5.0, 2, 395.0))
        self.assertEqual(unit["left"], 395.0)  # the cap in force is the current phase's
        self.assertAlmostEqual(unit["spent"], 14.0)
        self.assertNotIn("before_phases", unit)
        out = self.run_cli("ledger", "demo")[1]
        self.assertIn("current phase 5: cap 400, left 395.0", out)
        self.assertIn("phase 0-4 (from 2026-10-16, closed): spent 9.0 over 3 runs; cap 300", out)

    def test_the_phase_rules_are_checked(self):
        bad_phases = [{"name": "a", "cap": 0, "set_by": "", "from": "2026-10-20", "closed": "yes", "spent": 1},
                      {"name": "a", "cap": 5, "set_by": "x", "from": "2026-10-19"},
                      {"name": [], "cap": 5, "set_by": "x", "from": "2026-10-23", "closed": True},
                      "x"]
        msgs = " | ".join(layout.validate_data(self.root, "demo", record(
            "demo", runs=self.runs_(), budgets=[self.budget(phases=bad_phases)])))
        for needle in ("phases[0] needs", "phases[0].cap must be a positive number", "phases[0].set_by must say",
                       "phases[0].closed must be true or false", "phases[1].name must be a non-empty name of its own",
                       "phases[1].from must come after", "phases[1] must be closed: only the last phase is open",
                       "phases[2].name must be a non-empty name of its own", "phases[3] must be an object"):
            self.assertIn(needle, msgs)
        cap_off = " | ".join(layout.validate_data(self.root, "demo", record(
            "demo", runs=self.runs_(), budgets=[self.budget(cap=300)])))
        self.assertIn("cap must equal its current phase's cap (400)", cap_off)
        who_off = " | ".join(layout.validate_data(self.root, "demo", record(
            "demo", runs=self.runs_(), budgets=[self.budget(set_by="someone else")])))
        self.assertIn("set_by must equal its current phase's set_by", who_off)
        # A counted run before the first phase must be excluded; once excluded, it passes.
        early = [*self.runs_(), {**self.runs_()[1], "id": "0", "cost": 1.0, "date": "2026-10-15"}]
        early_msgs = " | ".join(layout.validate_data(self.root, "demo", record("demo", runs=early, budgets=[self.budget()])))
        self.assertIn("run '0' (2026-10-15) comes before the first phase", early_msgs)
        self.assertEqual(layout.validate_data(self.root, "demo", record(
            "demo", runs=early, budgets=[self.budget(excludes=["1", "0"])])), [])
        # A malformed run id in a group is reported, never a crash.
        odd = self.budget(reconciled=[{"runs": [[], "4"], "measured": 1.0, "why": "x"}])
        self.assertTrue(layout.validate_data(self.root, "demo", record("demo", runs=self.runs_(), budgets=[odd])))
        # Malformed excludes, run ids and dates are reported, never a crash or a false "before the first phase".
        weird = [*self.runs_(), {**self.runs_()[1], "id": [], "date": "2026-10-17"},
                 {**self.runs_()[1], "id": "bad-date", "date": "10/20/2026"}]
        weird_msgs = " | ".join(layout.validate_data(self.root, "demo", record(
            "demo", runs=weird, budgets=[self.budget(excludes=[[], "1"])])))
        self.assertIn("excludes must be a list of run ids", weird_msgs)
        self.assertNotIn("'bad-date' (10/20/2026) comes before the first phase", weird_msgs)
        # A phase whose start isn't a date, and a group that isn't an object, are reported one by one.
        bad_from = self.budget(phases=[{"name": "0-4", "cap": 300, "set_by": "x", "from": "October", "closed": True},
                                       {"name": "5", "cap": 400, "set_by": "the Director, 2026-10-22", "from": "2026-10-21"}])
        self.assertIn("phases[0].from must be YYYY-MM-DD", " | ".join(
            layout.validate_data(self.root, "demo", record("demo", runs=self.runs_(), budgets=[bad_from]))))
        not_a_group = self.budget(reconciled=["x"])
        self.assertIn("reconciled[0] must be an object", " | ".join(
            layout.validate_data(self.root, "demo", record("demo", runs=self.runs_(), budgets=[not_a_group]))))
        spans = self.budget(reconciled=[{"runs": ["6", "15a"], "measured": 3.0, "why": "overlapped"}])
        span_msgs = " | ".join(layout.validate_data(self.root, "demo", record("demo", runs=self.runs_(), budgets=[spans])))
        self.assertIn("reconciled[0] spans phases 0-4, 5", span_msgs)
        empty = " | ".join(layout.validate_data(self.root, "demo", record(
            "demo", runs=self.runs_(), budgets=[self.budget(phases=[])])))
        self.assertIn("phases must be a non-empty list", empty)

    def test_runs_aligns_columns_with_long_hardware_descriptions(self):
        long_hw = "Claude API (Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2); harness on the local rig"
        src_short = self.outcome("short.json", window="s1", card="A100", spent=1.25, basis="balance", outcome="results")
        src_long = self.outcome("long.json", window="cloud-claude", card=long_hw, spent=66.31, basis="per_call", outcome="results")
        self.assertEqual(self.run_cli("runs", "record", "--experiment", "demo", "--from", src_short,
                                      "--venue", "colab", "--cost-unit", "colab_units")[0], 0)
        self.assertEqual(self.run_cli("runs", "record", "--experiment", "demo", "--from", src_long,
                                      "--venue", "api", "--cost-unit", "usd")[0], 0)
        code, out, err = self.run_cli("runs")
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        short_line = next(ln for ln in lines if "s1" in ln)
        long_line = next(ln for ln in lines if "cloud-claude" in ln)
        self.assertIn(long_hw, long_line)
        self.assertEqual(short_line.index("results"), long_line.index("results"))
        self.assertEqual(short_line.index("2026-10-19"), long_line.index("2026-10-19"))

    def test_index_rows_deduplicates_stages_and_guards_malformed_manifests(self):
        # F-78640749: duplicate (manifest_id, path), partial-commit on failing manifest, non-dict items, malformed pack.
        sha1, sha2, sha3 = "a" * 64, "b" * 64, "c" * 64
        # 1. Duplicate path within one rnd-data manifest + colliding manifest id across two manifests.
        write(self.root, "rnd-data/runs/dup1/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "dup",
            "files": [
                {"path": "out/a.json", "sha256": sha1, "bytes": 10},
                {"path": "out/a.json", "sha256": sha2, "bytes": 20},
            ],
            "copies": [{"sha256": sha1, "store": "d", "location": "runs/dup1/a.json"}],
        }))
        write(self.root, "rnd-data/runs/dup2/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "dup",
            "files": [{"path": "out/a.json", "sha256": sha3, "bytes": 30}],
            "copies": [],
        }))
        # 2. Manifest failing mid-parse (bad copies) must NOT leave partial rows indexed.
        sha_partial = "1" * 64
        write(self.root, "rnd-data/runs/halfbad/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "halfbad",
            "files": [{"path": "out/partial.json", "sha256": sha_partial, "bytes": 5}],
            "copies": [{"sha256": sha_partial}],  # missing store & location
        }))
        # 3. Non-dict item in rnd-data files raises AttributeError if unguarded.
        write(self.root, "rnd-data/runs/nondict/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "nondict",
            "files": ["not-a-dict"],
            "copies": [],
        }))
        # 4. Malformed datapack manifest (non-dict file item) is skipped with a warning.
        write(self.root, "datapacks/badpack/datapack.json", json.dumps({
            "name": "badpack",
            "files": ["not-a-dict"],
        }))

        rows, probs = runs.index_rows(self.root)
        # No partial rows from halfbad.
        self.assertNotIn(sha_partial, {f[0] for f in rows["files"]})
        self.assertFalse(any(mf[0] == "rnd-data:halfbad" for mf in rows["manifest_files"]))
        # Duplicate (manifest_id, path) deduplicated with warning.
        dup_mfs = [mf for mf in rows["manifest_files"] if mf[0] == "rnd-data:dup" and mf[1] == "out/a.json"]
        self.assertEqual(len(dup_mfs), 1)
        self.assertTrue(any("duplicate manifest_files" in p[2] for p in probs))
        self.assertTrue(any("halfbad" in p[1] and "skipped" in p[2] for p in probs))
        self.assertTrue(any("nondict" in p[1] and "skipped" in p[2] for p in probs))
        self.assertTrue(any("badpack" in p[1] and "skipped" in p[2] for p in probs))
        # Full store.build succeeds without sqlite3.IntegrityError.
        counts, _ = store.build(self.root, self.root / "dedup.db")
        self.assertIsNotNone(counts)

        # Sibling traversal check: runs.record rejects path traversal experiment names.
        with self.assertRaises(runs.RecordError) as ctx:
            runs.record(self.root, "../outside", runs.from_outcome(OUTCOME, venue="colab", cost_unit="colab_units"))
        self.assertEqual(ctx.exception.code, "NO_RECORD")
        self.assertEqual(ctx.exception.exit_code, 2)

    def test_index_rows_validates_bytes_tier_and_licence_scalar_types(self):
        # F-aa741d6d: non-scalar bytes/tier/licence in datapack or rnd-data manifests warn and skip, never crash build.
        write(self.root, "datapacks/bad-bytes-list/datapack.json", json.dumps({
            "name": "bad-bytes-list",
            "files": [{"path": "a.json", "sha256": "1" * 64, "bytes": [123]}],
        }))
        write(self.root, "datapacks/bad-bytes-bool/datapack.json", json.dumps({
            "name": "bad-bytes-bool",
            "files": [{"path": "b.json", "sha256": "2" * 64, "bytes": True}],
        }))
        write(self.root, "datapacks/bad-lic-dict/datapack.json", json.dumps({
            "name": "bad-lic-dict",
            "licences": [{"applies_to": "*", "licence": {"spdx": "MIT"}}],
            "files": [{"path": "c.json", "sha256": "3" * 64, "bytes": 10}],
        }))
        write(self.root, "rnd-data/runs/bad-bytes/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "bad-bytes",
            "files": [{"path": "d.json", "sha256": "4" * 64, "bytes": {"n": 1}}],
            "copies": [],
        }))
        write(self.root, "rnd-data/runs/bad-tier/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "bad-tier",
            "files": [{"path": "e.json", "sha256": "5" * 64, "bytes": 5, "tier": ["T4"]}],
            "copies": [],
        }))
        write(self.root, "rnd-data/runs/bad-licence/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "bad-licence",
            "files": [{"path": "f.json", "sha256": "6" * 64, "bytes": 5, "tier": "T4", "licence": ["MIT"]}],
            "copies": [],
        }))
        write(self.root, "rnd-data-private/manifest.json", json.dumps({
            "schema": runs.RNDDATA_PRIVATE_SCHEMA,
            "files": [{"path": "p.json", "sha256": "7" * 64, "bytes": False, "licence": "private"}],
            "copies": [],
        }))
        # One clean run manifest alongside the malformed ones must still be indexed.
        good_sha = "8" * 64
        write(self.root, "rnd-data/runs/good/manifest.json", json.dumps({
            "schema": runs.RNDDATA_RUN_SCHEMA,
            "id": "good",
            "files": [{"path": "g.json", "sha256": good_sha, "bytes": 42, "tier": "T4", "licence": "MIT"}],
            "copies": [{"sha256": good_sha, "store": "d", "location": "runs/good/g.json"}],
        }))

        rows, probs = runs.index_rows(self.root)
        indexed_shas = {f[0] for f in rows["files"]}
        self.assertIn(good_sha, indexed_shas)
        for bad_digit in ("1", "2", "3", "4", "5", "6", "7"):
            self.assertNotIn(bad_digit * 64, indexed_shas)
        for needle in (
            "bad-bytes-list",
            "bad-bytes-bool",
            "bad-lic-dict",
            "bad-bytes",
            "bad-tier",
            "bad-licence",
            "rnd-data-private/manifest.json",
        ):
            self.assertTrue(
                any(p[0] == "warning" and needle in p[1] and "skipped" in p[2] for p in probs),
                (needle, probs),
            )

        counts, build_probs = store.build(self.root, self.root / "typed.db")
        self.assertIsNotNone(counts)
        self.assertFalse(any(p.level == "error" for p in build_probs))
        code, _, err = self.run_cli("build")
        self.assertEqual(code, 0, err)

    def test_wave7_runs_mode_flags_unreadable_experiment_and_ledger_hints(self):
        # F-394b4b65: reject record-only flags in list mode and --outcome in record mode.
        src = self.outcome()
        code, _, err = self.run_cli("runs", "--from", src, "--experiment", "demo")
        self.assertEqual(code, 2)
        self.assertIn("RUNS_USAGE", err)
        self.assertIn("rnd runs record", err)

        for flag_args in (
            ("--date", "2026-01-01"),
            ("--id", "w0"),
            ("--projected-cost", "0"),
            ("--raw-manifest", "m1"),
            ("--replace",),
        ):
            code, _, err = self.run_cli("runs", *flag_args)
            self.assertEqual(code, 2, (flag_args, err))
            self.assertIn("RUNS_USAGE", err)
            self.assertIn("rnd runs record", err)

        code, _, err = self.run_cli(
            "runs", "record", "--experiment", "demo", "--from", src,
            "--venue", "colab", "--cost-unit", "colab_units", "--outcome", "results",
        )
        self.assertEqual(code, 2)
        self.assertIn("RUNS_USAGE", err)
        self.assertIn("--outcome", err)

        # F-f72352b6: cmd_ledger suggests close match or available experiments instead of raw SQL.
        self.assertEqual(self.run_cli("build")[0], 0)
        code, _, err = self.run_cli("ledger", "demx")
        self.assertEqual(code, 2)
        self.assertIn("NO_EXPERIMENT", err)
        self.assertIn("did you mean: demo", err)
        self.assertNotIn("SELECT name FROM experiments", err)

        code, _, err = self.run_cli("ledger", "zzz")
        self.assertEqual(code, 2)
        self.assertIn("NO_EXPERIMENT", err)
        self.assertIn("available experiments: demo", err)
        self.assertNotIn("SELECT name FROM experiments", err)

        # F-566860ee: unreadable file under experiments/ reports INDEX_INVALID (exit 1) naming the file,
        # preserves the previous index, and never misdiagnoses as DB_ERROR.
        db_file = self.root / "rnd.db"
        before_db = db_file.read_bytes()
        write(self.root, "experiments/demo/data/locked.txt", "data")
        real_sha = runs._sha256

        def fail_locked(path):
            if path.name == "locked.txt":
                raise PermissionError(13, "permission denied", str(path))
            return real_sha(path)

        with mock.patch.object(runs, "_sha256", side_effect=fail_locked):
            code, _, err = self.run_cli("build")
        self.assertEqual(code, 1, err)
        self.assertIn("INDEX_INVALID", err)
        self.assertIn("experiments/demo/data/locked.txt", err)
        self.assertIn("could not read file", err)
        self.assertNotIn("DB_ERROR", err)
        self.assertEqual(db_file.read_bytes(), before_db)

        # Also cover OSError on rec.read_text() after validate_record succeeds.
        orig_read_text = runs.Path.read_text

        def fail_rec_read(path_self, *args, **kwargs):
            if path_self.name == "experiment.json":
                raise PermissionError(13, "locked", str(path_self))
            return orig_read_text(path_self, *args, **kwargs)

        with mock.patch.object(layout, "validate_record", return_value=[]), \
                mock.patch.object(runs.Path, "read_text", fail_rec_read):
            _, probs = runs.index_rows(self.root)
        self.assertTrue(
            any(p[0] == "error" and p[1] == "experiments/demo/experiment.json" and "could not read file" in p[2]
                for p in probs),
            probs,
        )
