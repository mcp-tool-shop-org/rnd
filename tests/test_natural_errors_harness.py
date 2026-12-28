"""Offline unit tests for experiments/natural-errors/build.py and make_split.py."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
NAT = ROOT / "experiments" / "natural-errors"


def _load(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, NAT / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build_mod = _load("natural_errors_build", "build.py")
split_mod = _load("natural_errors_make_split", "make_split.py")


class BuildHelpersTests(unittest.TestCase):
    def test_json_object_extracts_first_balanced_object(self):
        raw = 'Here is the result:\n{"errors": [{"sentence": "Water boils at 50C.", "why": "wrong temp"}]}\nThanks!'
        self.assertEqual(
            build_mod.json_object(raw),
            {"errors": [{"sentence": "Water boils at 50C.", "why": "wrong temp"}]},
        )

    def test_json_object_raises_when_missing_or_malformed(self):
        with self.assertRaises(json.JSONDecodeError):
            build_mod.json_object("no braces here")
        with self.assertRaises(json.JSONDecodeError):
            build_mod.json_object('{"unclosed": [1, 2')

    def test_refuse_cloud_rejects_cloud_models_case_insensitively(self):
        build_mod.refuse_cloud("llama3.1:8b")
        with self.assertRaises(SystemExit):
            build_mod.refuse_cloud("gemma4:31b-Cloud")

    def test_words_and_jaccard_deduplication(self):
        self.assertEqual(build_mod.words("The hash tables store values."), {"hash", "table", "store", "value"})
        self.assertAlmostEqual(
            build_mod.jaccard("hash tables store values", "hash table stores value"),
            1.0,
        )
        self.assertEqual(build_mod.jaccard("a the and", "foo bar"), 0.0)

    def test_sentences_and_fuzzy_match(self):
        text = "First sentence is here. Second sentence has an error! Ok\nThird line."
        sents = build_mod.sentences(text)
        self.assertEqual(sents, ["First sentence is here.", "Second sentence has an error!", "Third line."])
        self.assertEqual(build_mod.match("Second sentence has an error!", sents), 1)
        self.assertEqual(build_mod.match("Second sentence has a error!", sents), 1)
        self.assertIsNone(build_mod.match("Completely unrelated quote about astronomy.", sents))

    def test_cmd_select_and_cmd_export_on_synthetic_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            answers = {
                "items": [
                    {"id": f"n{i:03d}", "topic": "algorithms", "question": f"Q{i}?", "answer": f"Sent one {i}. Sent two {i}."}
                    for i in range(6)
                ]
            }
            screen = {
                "judges": {"gemma4:31b": "abc"},
                "items": {
                    f"n{i:03d}": {
                        "sentences": [f"Sent one {i}.", f"Sent two {i}."],
                        "flags": {
                            "gemma4:31b": (
                                [{"sentence_index": 1, "quote": f"Sent two {i}.", "why": "mistake"}] if i < 2 else []
                            )
                        },
                    }
                    for i in range(6)
                },
            }
            (data / "answers.json").write_text(json.dumps(answers), encoding="utf-8")
            (data / "screen.json").write_text(json.dumps(screen), encoding="utf-8")

            with mock.patch.object(build_mod, "DATA", data):
                build_mod.cmd_select(types.SimpleNamespace())
                sel = json.loads((data / "selection.json").read_text(encoding="utf-8"))
                self.assertEqual(sel["flagged"], 2)
                self.assertEqual(sel["unflagged"], 4)
                self.assertEqual(set(sel["review"]), {"n000", "n001"} | set(sel["controls"]))
                self.assertTrue(set(sel["relabel_later"]) <= set(sel["review"]))

                build_mod.cmd_export(types.SimpleNamespace())
                exported = json.loads((data / "review_items.json").read_text(encoding="utf-8"))
                self.assertEqual(len(exported), len(sel["review"]))
                flagged_docs = [d for d in exported if d["flags"]]
                self.assertEqual({d["id"] for d in flagged_docs}, {"n000", "n001"})


class MakeSplitTests(unittest.TestCase):
    def _write_synthetic_inputs(self, data: Path) -> list[str]:
        topics = ["algorithms", "databases", "ethics", "everyday-physics", "computer-systems"]
        answers = []
        gold_items = {}
        for i in range(split_mod.N_ITEMS):
            iid = f"n{i:03d}"
            topic = topics[i % len(topics)]
            answers.append({"id": iid, "topic": topic, "question": f"Q{i}", "answer": f"A{i}"})
            if i % 3 == 0:
                gold_items[iid] = {"verdict": "clean", "sentences": []}
            elif i % 3 == 1:
                gold_items[iid] = {"verdict": "error", "sentences": [0]}
            else:
                gold_items[iid] = {"verdict": "error", "sentences": [0, 1]}
        pins = [f"n{i:03d}" for i in range(0, 20, 2)]
        (data / "answers.json").write_text(json.dumps({"items": answers}), encoding="utf-8")
        (data / "gold.json").write_text(json.dumps({"items": gold_items}), encoding="utf-8")
        (data / "selection.json").write_text(json.dumps({"relabel_later": pins}), encoding="utf-8")
        return pins

    def test_band_and_cell_seed_determinism(self):
        self.assertEqual(split_mod.band(0), "0")
        self.assertEqual(split_mod.band(1), "1")
        self.assertEqual(split_mod.band(2), "2+")
        self.assertEqual(split_mod.band(5), "2+")
        self.assertEqual(split_mod.cell_seed(("algorithms", "error", "1")), split_mod.cell_seed(("algorithms", "error", "1")))
        self.assertNotEqual(split_mod.cell_seed(("algorithms", "error", "1")), split_mod.cell_seed(("algorithms", "error", "2+")))

    def test_compute_split_create_and_check_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            pins = self._write_synthetic_inputs(data)
            out = data / "split.json"
            with (
                mock.patch.object(split_mod, "DATA", data),
                mock.patch.object(split_mod, "OUT", out),
            ):
                tune1, report1, got_pins, strata = split_mod.compute_split()
                tune2, report2, _, _ = split_mod.compute_split()
                self.assertEqual(tune1, tune2)
                self.assertEqual(report1, report2)
                self.assertEqual(got_pins, sorted(pins))
                self.assertTrue(set(pins) <= set(report1))
                self.assertFalse(set(tune1) & set(report1))
                self.assertEqual(len(tune1) + len(report1), split_mod.N_ITEMS)
                self.assertEqual(sum(s["n"] for s in strata), split_mod.N_ITEMS)

                # create writes sealed split.json and refuses to overwrite it.
                split_mod.cmd_create(types.SimpleNamespace())
                self.assertTrue(out.exists())
                with self.assertRaises(SystemExit):
                    split_mod.cmd_create(types.SimpleNamespace())

                # check exits 0 on an untampered split and 1 if tampered.
                with self.assertRaises(SystemExit) as ok_exit:
                    split_mod.cmd_check(types.SimpleNamespace())
                self.assertEqual(ok_exit.exception.code, 0)

                tampered = json.loads(out.read_text(encoding="utf-8"))
                tampered["tune"] = tampered["tune"][:-1]
                out.write_text(json.dumps(tampered), encoding="utf-8")
                with self.assertRaises(SystemExit) as fail_exit:
                    split_mod.cmd_check(types.SimpleNamespace())
                self.assertEqual(fail_exit.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
