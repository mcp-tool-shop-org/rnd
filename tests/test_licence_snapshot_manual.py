"""snapshot.py's manual-read check: a hand-read entry passes only while its saved copy hashes and quotes as recorded."""

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_SPEC = importlib.util.spec_from_file_location(
    "licence_snapshot", Path(__file__).resolve().parents[1] / "licences" / "snapshot.py")
snapshot = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(snapshot)

TEXT = "Policy text. Works made here are not subject to copyright protection within the country. More text."


def entry(**kw):
    e = {"id": "x", "read_date": "2026-11-15", "read_method": "manual", "snapshot_file": "d/x.txt",
         "snapshot_sha256": hashlib.sha256(TEXT.encode("utf-8")).hexdigest(),
         "clauses": ["not subject to copyright protection within the country"]}
    e.update(kw)
    return e


class ManualRead(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "d").mkdir()
        (self.root / "d" / "x.txt").write_text("https://example.org/x.pdf\n\n" + TEXT, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, e):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            rc = snapshot.check_manual(e, self.root)
        return rc, out.getvalue()

    def test_matching_copy_passes(self):
        rc, out = self.run_check(entry())
        self.assertEqual(rc, 0, out)
        self.assertIn("copy sha256 ok clauses 1/1", out)

    def test_changed_copy_fails(self):
        rc, out = self.run_check(entry(snapshot_sha256="0" * 64))
        self.assertEqual(rc, 1)
        self.assertIn("MISMATCH", out)

    def test_missing_clause_fails(self):
        rc, out = self.run_check(entry(clauses=["a sentence the copy does not hold"]))
        self.assertEqual(rc, 1)
        self.assertIn("MISSING", out)

    def test_no_clause_fails(self):
        rc, _ = self.run_check(entry(clauses=[]))
        self.assertEqual(rc, 1)

    def test_missing_copy_fails(self):
        rc, out = self.run_check(entry(snapshot_file="d/absent.txt"))
        self.assertEqual(rc, 1)
        self.assertIn("saved copy not found", out)


class LiveSnapshotWriteGuards(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.reg_path = self.root / "registry.json"
        self.snap_dir = self.root / "2027-01-02"

    def tearDown(self):
        self.tmp.cleanup()

    def _write_registry(self, entries: list[dict]) -> str:
        raw = json.dumps({"entries": entries}, indent=2) + "\n"
        self.reg_path.write_text(raw, encoding="utf-8")
        return raw

    def test_write_persists_atomically_when_all_clauses_present(self):
        self._write_registry(
            [
                {
                    "id": "ok-lic",
                    "url": "https://example.org/license",
                    "clauses": ["permitted for commercial use"],
                    "snapshot_sha256": "old",
                    "snapshot_file": "old/ok-lic.txt",
                    "archive_url": "https://web.archive.org/old",
                }
            ]
        )
        page_html = "<html><body><p>This work is permitted for commercial use.</p></body></html>"
        expected_text = snapshot.page_text(page_html)
        expected_sha = hashlib.sha256(expected_text.encode("utf-8")).hexdigest()

        with (
            mock.patch.object(snapshot, "REGISTRY", self.reg_path),
            mock.patch.object(snapshot, "fetch", return_value=page_html),
            mock.patch.object(snapshot, "wayback", return_value="https://web.archive.org/new"),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            rc = snapshot.main([str(self.snap_dir), "--write"])

        self.assertEqual(rc, 0, out.getvalue())
        updated = json.loads(self.reg_path.read_text(encoding="utf-8"))
        rec = updated["entries"][0]
        self.assertEqual(rec["snapshot_sha256"], expected_sha)
        self.assertEqual(rec["snapshot_file"], "2027-01-02/ok-lic.txt")
        self.assertEqual(rec["archive_url"], "https://web.archive.org/new")
        self.assertEqual(list(self.root.glob("*.tmp")), [])

    def test_write_refuses_persist_on_missing_clause(self):
        original = self._write_registry(
            [
                {
                    "id": "drift-lic",
                    "url": "https://example.org/changed",
                    "clauses": ["required clause that vanished"],
                    "snapshot_sha256": "keep-old-sha",
                    "snapshot_file": "prev/drift-lic.txt",
                    "archive_url": "https://web.archive.org/prev",
                }
            ]
        )
        with (
            mock.patch.object(snapshot, "REGISTRY", self.reg_path),
            mock.patch.object(snapshot, "fetch", return_value="<p>Completely different terms.</p>"),
            mock.patch.object(snapshot, "wayback", return_value=None),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            rc = snapshot.main([str(self.snap_dir), "--write"])

        self.assertEqual(rc, 1)
        self.assertIn("MISSING:", out.getvalue())
        self.assertEqual(self.reg_path.read_text(encoding="utf-8"), original)

    def test_write_refuses_persist_on_empty_clauses(self):
        original = self._write_registry(
            [
                {
                    "id": "empty-clauses",
                    "url": "https://example.org/empty",
                    "clauses": [],
                    "snapshot_sha256": "keep-old-sha",
                    "snapshot_file": "prev/empty.txt",
                }
            ]
        )
        with (
            mock.patch.object(snapshot, "REGISTRY", self.reg_path),
            mock.patch.object(snapshot, "fetch", return_value="Plain terms text."),
            mock.patch.object(snapshot, "wayback", return_value=None),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            rc = snapshot.main([str(self.snap_dir), "--write"])

        self.assertEqual(rc, 1)
        self.assertIn("NO CLAUSES", out.getvalue())
        self.assertEqual(self.reg_path.read_text(encoding="utf-8"), original)

    def test_atomic_write_json_cleans_up_temp_on_replace_error(self):
        original = self._write_registry([{"id": "orig"}])
        with (
            mock.patch.object(os, "replace", side_effect=OSError("disk full")),
            self.assertRaisesRegex(OSError, "disk full"),
        ):
            snapshot._atomic_write_json(self.reg_path, {"entries": [{"id": "new"}]})
        self.assertEqual(self.reg_path.read_text(encoding="utf-8"), original)
        self.assertEqual(list(self.root.glob("*.tmp")), [])


if __name__ == "__main__":
    unittest.main()
