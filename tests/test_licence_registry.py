"""The licence registry stays well formed: every bar can be followed back to the clause it rests on."""

import json
import re
import unittest
from pathlib import Path

REGISTRY = Path(__file__).resolve().parents[1] / "licences" / "registry.json"
USES = {"assets", "training", "evaluation", "code"}
VERDICTS = {"allowed", "conditions", "barred", "n/a"}
REQUIRED = ("id", "owner", "kind", "covers", "url", "page_date", "read_date", "clauses", "uses")


class LicenceRegistry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg = json.loads(REGISTRY.read_text(encoding="utf-8"))
        cls.entries = cls.reg["entries"]

    def test_ids_unique(self):
        ids = [e["id"] for e in self.entries]
        duplicates = sorted({eid for eid in ids if ids.count(eid) > 1})
        self.assertEqual(len(ids), len(set(ids)), f"duplicate licence ids: {duplicates}")

    def test_required_fields(self):
        for e in self.entries:
            for k in REQUIRED:
                self.assertIn(k, e, f"{e.get('id')}: missing {k}")
            self.assertTrue(e["url"].startswith("https://"), e["id"])
            self.assertRegex(e["read_date"], r"^\d{4}-\d{2}-\d{2}$", e["id"])
            self.assertTrue(e["covers"], e["id"])

    def test_uses_and_verdicts(self):
        for e in self.entries:
            self.assertEqual(set(e["uses"]), USES, e["id"])
            for use, v in e["uses"].items():
                self.assertIn(v, VERDICTS, f"{e['id']}.{use}")

    def test_a_bar_rests_on_a_clause(self):
        # a use is allowed unless a clause restricts it (2026-10-17): a bar needs quoted text; an allowed use needs none
        for e in self.entries:
            bars = [u for u, v in e["uses"].items() if v == "barred"]
            if bars:
                self.assertTrue(e["clauses"], f"{e['id']}: {bars} barred with no quoted clause")

    def test_conditions_are_listed(self):
        for e in self.entries:
            if "conditions" in e["uses"].values():
                self.assertTrue(e.get("conditions"), f"{e['id']}: a 'conditions' verdict lists none")

    def test_snapshots_hashed(self):
        for e in self.entries:
            if "snapshot_sha256" in e:
                self.assertRegex(e["snapshot_sha256"], r"^[0-9a-f]{64}$", e["id"])

    def test_manual_reads_carry_their_copy(self):
        # a hand-read entry (read_method "manual") is checked only against its saved copy, so it must name one
        for e in self.entries:
            if "read_method" in e:
                self.assertEqual(e["read_method"], "manual", e["id"])
                self.assertTrue(e["clauses"], f"{e['id']}: a manual read quotes no clause")
                self.assertRegex(e.get("snapshot_sha256", ""), r"^[0-9a-f]{64}$", e["id"])
                self.assertTrue(e.get("snapshot_file"), f"{e['id']}: a manual read names no saved copy")

    def test_clauses_are_short_quotes(self):
        for e in self.entries:
            for c in e["clauses"]:
                self.assertLessEqual(len(re.findall(r"\S+", c)), 45, f"{e['id']}: quote longer than 45 words")


if __name__ == "__main__":
    unittest.main()
