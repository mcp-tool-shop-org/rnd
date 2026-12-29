"""Offline unit tests for experiments/verifier-gold/ scripts and fact tables."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
VG = ROOT / "experiments" / "verifier-gold"


def _load(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, VG / rel_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


leakage = _load("vg_leakage_check", "leakage_check.py")
replay = _load("vg_thinking_policy_replay", "calibration/thinking_policy_replay.py")
difficulty = _load("vg_difficulty", "calibration/difficulty.py")
build_grounded = _load("vg_build_grounded", "build_grounded.py")
facts_offrig = _load("vg_facts_offrig", "facts_offrig.py")
facts_roleos = _load("vg_facts_roleos", "facts_roleos.py")
facts_roleos_docs = _load("vg_facts_roleos_docs", "facts_roleos_docs.py")


class LeakageCheckTests(unittest.TestCase):
    def test_norm_grams_text_of_and_fields(self):
        self.assertEqual(leakage.norm("Hello,   WORLD!!"), "hello world")
        self.assertIn("hello", leakage.grams("Hello world", n=5))
        self.assertEqual(leakage.text_of([{"text": "line one"}, {"text": "line two"}]), "line one\nline two")

        claim, mat = leakage.fields(
            {
                "turns": [{"user": "First user turn."}, {"user": "Second user turn."}],
                "evidence": [{"text": "pub const MAX_ABSTAIN: f64 = 0.20;"}],
            }
        )
        self.assertEqual(claim, "First user turn.\nSecond user turn.")
        self.assertEqual(mat, "pub const MAX_ABSTAIN: f64 = 0.20;")

    def test_load_markdown_questions_and_jsonl(self):
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "interview.md"
            md.write_text(
                "# Pre-interview\n\n## Questions\n1. First question spans\n   two lines?\n2. Second question?\n\n## Notes\n3. Ignored\n",
                encoding="utf-8",
            )
            rows = leakage.load(md)
            self.assertEqual(
                rows,
                [
                    {"id": "interview#1", "claim": "First question spans two lines?"},
                    {"id": "interview#2", "claim": "Second question?"},
                ],
            )

            jl = Path(tmp) / "tasks.jsonl"
            jl.write_text('{"id": "t1", "claim": "abc"}\n\n{"id": "t2", "claim": "def"}\n', encoding="utf-8")
            self.assertEqual([r["id"] for r in leakage.load(jl)], ["t1", "t2"])

    def test_check_against_enforces_exact_near_duplicate_paraphrase_and_material_thresholds(self):
        with tempfile.TemporaryDirectory() as tmp:
            ref = Path(tmp) / "heldout.jsonl"
            ref_rows = [
                {
                    "id": "h1",
                    "claim": "The default rule allows an abstain rate of at most 0.20.",
                    "material": "line alpha is longer than twelve chars\nline beta is also longer than twelve chars\n",
                }
            ]
            ref.write_text("\n".join(json.dumps(r) for r in ref_rows) + "\n", encoding="utf-8")

            tasks = [
                {"id": "exact", "claim": "The default rule allows an abstain rate of at most 0.20!"},
                {"id": "near", "claim": "The default rule allows an abstain rate of at most 0.21."},
                {"id": "para", "claim": "The default rule allows an abstain rate of at most twenty percent."},
                {
                    "id": "lines",
                    "claim": "Completely different question about networking.",
                    "material": "line alpha is longer than twelve chars\nline beta is also longer than twelve chars\n",
                },
                {"id": "clean", "claim": "Unrelated topic about botany and photosynthesis."},
            ]
            hits = {h["task"]: h for h in leakage.check_against(tasks, ref)}
            self.assertTrue(hits["exact"]["fail"])
            self.assertIn("same claim", hits["exact"]["why"])
            self.assertTrue(hits["near"]["fail"])
            self.assertTrue(any("near-duplicate" in w for w in hits["near"]["why"]))
            self.assertFalse(hits["para"]["fail"])
            self.assertTrue(any("paraphrase" in w for w in hits["para"]["why"]))
            self.assertTrue(hits["lines"]["fail"])
            self.assertTrue(any("shared material lines" in w for w in hits["lines"]["why"]))
            self.assertNotIn("clean", hits)

    def test_check_against_gold_warns_on_shared_evidence_and_fails_on_duplicate_claim(self):
        with tempfile.TemporaryDirectory() as tmp:
            gold = Path(tmp) / "gold.jsonl"
            shared_ev = "\n".join(
                [
                    "pub const MAX_FALSE_ACCEPT_UPPER: f64 = 0.10;",
                    "pub const MAX_ABSTAIN: f64 = 0.20;",
                    "pub const MIN_BALANCED_ACCURACY: f64 = 0.80;",
                ]
            )
            gold.write_text(
                json.dumps({"id": "g1", "split": "tune", "claim": "Abstain cap is 0.20.", "context": [{"text": shared_ev}]})
                + "\n",
                encoding="utf-8",
            )
            tasks = [
                {"id": "dup", "claim": "Abstain cap is 0.20."},
                {"id": "ev_only", "claim": "Something else entirely.", "evidence": shared_ev},
            ]
            with mock.patch.object(leakage, "GOLD", [gold]):
                hits = {h["task"]: h for h in leakage.check(tasks)}
            self.assertTrue(hits["dup"]["fail"])
            self.assertFalse(hits["ev_only"]["fail"])
            self.assertTrue(any("3 shared evidence lines" in w for w in hits["ev_only"]["why"]))


class CalibrationScriptsTests(unittest.TestCase):
    def test_thinking_policy_replay_upper_policy_and_score(self):
        self.assertEqual(replay.upper(0, 0), 1.0)
        self.assertEqual(replay.upper(5, 5), 1.0)
        self.assertGreater(replay.upper(0, 50), 0.0)
        self.assertLess(replay.upper(0, 50), 0.1)

        off_unsup = {"status": "ok", "final_verdict": "unsupported", "gold_label": "unsupported"}
        off_sup = {"status": "ok", "final_verdict": "supported", "gold_label": "supported"}
        on_ok = {"status": "ok", "final_verdict": "supported", "gold_label": "supported"}
        on_err = {"status": "error", "final_verdict": "cannot_tell", "gold_label": "supported"}

        self.assertEqual(replay.think_before_accepting(off_unsup, on_ok), (off_unsup, False))
        self.assertEqual(replay.think_before_accepting(off_sup, on_ok), (on_ok, True))
        fallback, thought = replay.think_before_accepting(off_sup, on_err)
        self.assertTrue(thought)
        self.assertEqual(fallback["final_verdict"], "cannot_tell")

        rows = [
            {"status": "ok", "gold_label": "supported", "final_verdict": "supported"},
            {"status": "ok", "gold_label": "unsupported", "final_verdict": "unsupported"},
            {"status": "ok", "gold_label": "cannot_tell", "final_verdict": "cannot_tell"},
        ]
        summary = replay.score(rows)
        self.assertIn("FA 0/2", summary)
        self.assertIn("abstain 0.000", summary)
        self.assertIn("BA 1.000", summary)

    def test_difficulty_wilson_edges_and_tier_classification(self):
        self.assertEqual(difficulty.wilson(0, 0), (0.0, 1.0))
        lo0, hi0 = difficulty.wilson(0, 20)
        self.assertEqual(lo0, 0.0)
        self.assertGreater(hi0, 0.0)
        lon, hin = difficulty.wilson(20, 20)
        self.assertEqual(hin, 1.0)
        self.assertLess(lon, 1.0)

        self.assertEqual(difficulty.tier({"label": "cannot_tell", "notes": ""}), "T4")
        self.assertEqual(difficulty.tier({"label": "supported", "notes": "hard: subtle"}), "T3")
        self.assertEqual(difficulty.tier({"label": "supported", "notes": ""}), "T1")
        self.assertEqual(difficulty.tier({"label": "unsupported", "notes": "near-miss: changed number"}), "T1")
        self.assertEqual(difficulty.tier({"label": "unsupported", "notes": "near-miss: dropped condition"}), "T2")


class BuildGroundedAndFactsTests(unittest.TestCase):
    def test_assign_splits_keeps_fact_variants_together_and_deterministic(self):
        rows = [
            {"id": "f1-t", "split": None},
            {"id": "f1-f", "split": None},
            {"id": "f1-s", "split": None},
            {"id": "f2-t", "split": None},
            {"id": "f2-f", "split": None},
        ]
        build_grounded.assign_splits(rows)
        self.assertEqual({r["split"] for r in rows[:3]}, {rows[0]["split"]})
        self.assertEqual({r["split"] for r in rows[3:]}, {rows[3]["split"]})
        self.assertTrue({r["split"] for r in rows} <= {"tune", "heldout"})

        rows_copy = [{"id": r["id"], "split": None} for r in rows]
        build_grounded.assign_splits(rows_copy)
        self.assertEqual([r["split"] for r in rows], [r["split"] for r in rows_copy])

    def test_build_emits_supported_unsupported_and_optional_silent(self):
        facts = [
            {
                "id": "demo-1",
                "file": "src/a.rs",
                "anchor": "const X = 1;",
                "must": ["X = 1"],
                "true": "X is 1.",
                "false": "X is 2.",
                "kind": "changed number",
                "silent": "X is configurable.",
            }
        ]
        with mock.patch.object(build_grounded, "evidence", return_value=("const X = 1;", 10, 12)):
            rows = build_grounded.build(Path("/fake"), "deadbeef", facts, "demo")
        self.assertEqual([r["id"] for r in rows], ["demo-1-t", "demo-1-f", "demo-1-s"])
        self.assertEqual([r["label"] for r in rows], ["supported", "unsupported", "cannot_tell"])

    def test_fact_tables_have_valid_schema_and_globally_unique_ids(self):
        seen_ids: set[str] = set()
        for mod in (facts_offrig, facts_roleos, facts_roleos_docs):
            self.assertTrue(mod.NAME)
            self.assertGreater(len(mod.FACTS), 0)
            for fact in mod.FACTS:
                fid = fact["id"]
                self.assertNotIn(fid, seen_ids, f"duplicate fact id {fid}")
                seen_ids.add(fid)
                for req in ("true", "false", "kind"):
                    self.assertIsInstance(fact.get(req), str)
                    self.assertTrue(fact[req].strip(), f"{fid} missing {req}")
                self.assertNotEqual(fact["true"], fact["false"], f"{fid} true/false must differ")
                spans = fact.get("spans") or [{"file": fact.get("file"), "anchor": fact.get("anchor")}]
                self.assertGreater(len(spans), 0)
                for sp in spans:
                    self.assertTrue(sp.get("file"), f"{fid} span missing file")
                    self.assertTrue(sp.get("anchor"), f"{fid} span missing anchor")


if __name__ == "__main__":
    unittest.main()
