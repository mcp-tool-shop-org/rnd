"""Offline unit tests for pure-logic helpers in experiments/embeddinggemma-2/harness/."""

from __future__ import annotations

import gc
import hashlib
import importlib.util
import io
import json
import sqlite3
import sys
import tarfile
import tempfile
import types
import unittest
import warnings
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
HARNESS = ROOT / "experiments" / "embeddinggemma-2" / "harness"


def _load_harness_modules() -> dict[str, types.ModuleType]:
    """Load harness modules without leaking sys.path/sys.modules or requiring numpy."""
    saved_path = list(sys.path)
    saved_modules = {k: sys.modules.get(k) for k in ("numpy", "common", "embed")}
    loaded: dict[str, types.ModuleType] = {}
    try:
        if str(HARNESS) not in sys.path:
            sys.path.insert(0, str(HARNESS))
        if importlib.util.find_spec("numpy") is None and "numpy" not in sys.modules:
            sys.modules["numpy"] = types.ModuleType("numpy")

        def _exec(mod_name: str, filename: str) -> types.ModuleType:
            spec = importlib.util.spec_from_file_location(mod_name, HARNESS / filename)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod

        common = _exec("eg2_common", "common.py")
        sys.modules["common"] = common
        loaded["common"] = common

        embed = _exec("eg2_embed", "embed.py")
        sys.modules["embed"] = embed
        loaded["embed"] = embed

        for key, filename in (
            ("build_corpus", "build_corpus.py"),
            ("rank", "rank.py"),
            ("score", "score.py"),
            ("validate", "validate.py"),
            ("collect_queries", "collect_queries.py"),
            ("check_grades", "check_grades.py"),
        ):
            loaded[key] = _exec(f"eg2_{key}", filename)
    finally:
        sys.path[:] = saved_path
        for key, prev in saved_modules.items():
            if prev is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = prev
    return loaded


MODS = _load_harness_modules()
common = MODS["common"]
build_corpus = MODS["build_corpus"]
rank = MODS["rank"]
score = MODS["score"]
validate = MODS["validate"]
collect_queries = MODS["collect_queries"]
check_grades = MODS["check_grades"]


class CommonHelpersTests(unittest.TestCase):
    def test_fts_query_splits_quotes_and_joins_with_or(self):
        self.assertEqual(common.fts_query("foo_bar baz-1.2:3!"), '"foo_bar" OR "baz-1.2:3"')
        self.assertIsNone(common.fts_query("   !!!   "))

    def test_rrf_fuses_ranks_and_breaks_ties_by_first_seen(self):
        # 10 and 20 get identical RRF score (1/(60+1) + 1/(60+2)); 10 was seen first.
        fused = common.rrf([[10, 20, 30], [20, 10, 40]], k=60.0, keep=3)
        self.assertEqual(fused, [10, 20, 30])

        # Item appearing at rank 1 in both lists strictly beats rank 2.
        fused2 = common.rrf([[1, 2], [1, 3]], k=60.0, keep=2)
        self.assertEqual(fused2, [1, 2])

    def test_ndcg_at_perfect_imperfect_and_zero_relevance(self):
        grades = {1: 2, 2: 1, 3: 0}
        self.assertAlmostEqual(common.ndcg_at([1, 2, 3], grades, k=10), 1.0)
        self.assertLess(common.ndcg_at([2, 1, 3], grades, k=10), 1.0)
        self.assertEqual(common.ndcg_at([3, 99], {3: 0}, k=10), 0.0)

    def test_jsonl_roundtrip_and_sha256_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "rows.jsonl"
            rows = [{"id": 1, "text": "alpha"}, {"id": 2, "text": "beta"}]
            common.write_jsonl(path, rows)
            self.assertEqual(common.read_jsonl(path), rows)
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertEqual(common.sha256_file(path), expected)


class BuildCorpusTests(unittest.TestCase):
    def test_keep_rules_across_sources(self):
        # rnd: includes entries/, instruments/, experiments/*.md; excludes experiments/embeddinggemma-2/ and non-.md in experiments/
        rnd_inc = ["entries/", "instruments/", "experiments/"]
        rnd_exc = ["experiments/embeddinggemma-2/"]
        self.assertTrue(build_corpus.keep("rnd", "entries/001.md", rnd_inc, rnd_exc, None))
        self.assertTrue(build_corpus.keep("rnd", "experiments/other/README.md", rnd_inc, rnd_exc, None))
        self.assertFalse(build_corpus.keep("rnd", "experiments/other/script.py", rnd_inc, rnd_exc, None))
        self.assertFalse(build_corpus.keep("rnd", "experiments/embeddinggemma-2/design.md", rnd_inc, rnd_exc, None))
        self.assertFalse(build_corpus.keep("rnd", "docs/guide.md", rnd_inc, rnd_exc, None))

        # readouts: only <something>-knowledge/*.md
        self.assertTrue(build_corpus.keep("readouts", "cuda-knowledge/note.md", None, [], (".md",)))
        self.assertFalse(build_corpus.keep("readouts", "cuda-knowledge/data.json", None, [], (".md",)))
        self.assertFalse(build_corpus.keep("readouts", "other/note.md", None, [], (".md",)))

        # role-set: src/*.py
        self.assertTrue(build_corpus.keep("role-set", "src/mod.py", ["src/"], [], (".py",)))
        self.assertFalse(build_corpus.keep("role-set", "tests/test_mod.py", ["src/"], [], (".py",)))

        # offrig: crates/.../src/*.rs
        self.assertTrue(build_corpus.keep("offrig", "crates/offrig-core/src/index.rs", ["crates/"], [], (".rs",)))
        self.assertFalse(build_corpus.keep("offrig", "crates/offrig-core/tests/it.rs", ["crates/"], [], (".rs",)))

    def test_archive_extracts_only_kept_members(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for name, payload in (
                ("entries/a.md", b"# Entry A\n"),
                ("experiments/other/run.py", b"print(1)\n"),
                ("experiments/embeddinggemma-2/design.md", b"excluded\n"),
                ("experiments/other/README.md", b"# Other\n"),
            ):
                info = tarfile.TarInfo(name=name)
                info.size = len(payload)
                tar.addfile(info, io.BytesIO(payload))
        tar_bytes = buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            corpus_dir = Path(tmp) / "corpus"
            fake_completed = mock.Mock(stdout=tar_bytes)
            with (
                mock.patch.object(build_corpus, "CORPUS", corpus_dir),
                mock.patch.object(build_corpus, "git", return_value="abc1234"),
                mock.patch.object(build_corpus.subprocess, "run", return_value=fake_completed),
            ):
                pin = build_corpus.archive(
                    "rnd",
                    "/fake/repo",
                    "origin/main",
                    ["entries/", "experiments/"],
                    ["experiments/embeddinggemma-2/"],
                    None,
                )
            self.assertEqual(pin, {"name": "rnd", "ref": "origin/main", "commit": "abc1234", "files": 2})
            self.assertTrue((corpus_dir / "rnd" / "entries" / "a.md").exists())
            self.assertTrue((corpus_dir / "rnd" / "experiments" / "other" / "README.md").exists())
            self.assertFalse((corpus_dir / "rnd" / "experiments" / "other" / "run.py").exists())
            self.assertFalse((corpus_dir / "rnd" / "experiments" / "embeddinggemma-2" / "design.md").exists())


class RankAndScoreTests(unittest.TestCase):
    def test_bm25_queries_sqlite_fts5_and_handles_empty_query(self):
        con = sqlite3.connect(":memory:")
        try:
            con.execute("CREATE TABLE chunks (id INTEGER PRIMARY KEY, body TEXT)")
            con.execute("CREATE VIRTUAL TABLE chunks_fts USING fts5(body, content='chunks', content_rowid='id')")
            con.executemany(
                "INSERT INTO chunks (id, body) VALUES (?, ?)",
                [
                    (10, "offrig hybrid retrieval uses reciprocal rank fusion"),
                    (20, "cuda graphs reduce python launch overhead"),
                    (30, "reciprocal rank fusion combines dense and bm25 retrieval"),
                ],
            )
            con.execute("INSERT INTO chunks_fts(chunks_fts) VALUES ('rebuild')")

            hits = rank.bm25(con, "reciprocal rank fusion")
            self.assertEqual(set(hits), {10, 30})
            self.assertEqual(rank.bm25(con, "   ---   "), [])
        finally:
            con.close()

    def test_score_metrics_computes_ndcg10_recall5_and_mrr(self):
        grades = {1: 2, 2: 1, 3: 0, 4: 1}
        m = score.metrics([3, 1, 99, 2, 5, 4], grades)
        self.assertAlmostEqual(m["mrr"], 0.5)
        self.assertAlmostEqual(m["recall5"], 2 / 3)
        self.assertGreater(m["ndcg10"], 0.0)
        self.assertLess(m["ndcg10"], 1.0)

        empty = score.metrics([99, 100], {1: 0, 2: 0})
        self.assertEqual(empty, {"ndcg10": 0.0, "recall5": 0.0, "mrr": 0.0})


class ValidateTests(unittest.TestCase):
    def test_dtype_gate_chooses_bfloat16_only_when_parity_holds_and_faster(self):
        class _VecArray:
            def __init__(self, rows: list[list[float]]):
                self.rows = rows

            def __mul__(self, other: "_VecArray") -> "_VecArray":
                return _VecArray([[a * b for a, b in zip(r1, r2)] for r1, r2 in zip(self.rows, other.rows)])

            def min(self) -> float:
                return min(self.rows)

            def mean(self) -> float:
                return sum(self.rows) / len(self.rows)

        fake_np = types.SimpleNamespace(
            sum=lambda arr, axis=1: _VecArray([sum(r) for r in arr.rows]),
        )
        chunks = [{"body": f"doc {i}"} for i in range(6)]

        # Parity holds (cos = 1.0) and bfloat16 is faster -> choose bfloat16.
        times = iter([0.0, 2.0, 2.0, 2.5])
        with (
            mock.patch.object(validate, "np", fake_np),
            mock.patch.object(validate, "load_b", side_effect=lambda dt: (dt, 100)),
            mock.patch.object(validate, "embed_b", side_effect=lambda m, ts: _VecArray([[1.0, 0.0] for _ in ts])),
            mock.patch.object(validate.time, "perf_counter", side_effect=lambda: next(times)),
        ):
            res = validate.dtype_gate(chunks)
        self.assertTrue(res["parity_ok"])
        self.assertEqual(res["chosen"], "bfloat16")

        # Parity fails (cos = 0.5 < 0.999) -> fall back to float32 even if bfloat16 is faster.
        times2 = iter([0.0, 2.0, 2.0, 2.5])
        with (
            mock.patch.object(validate, "np", fake_np),
            mock.patch.object(validate, "load_b", side_effect=lambda dt: (dt, 100)),
            mock.patch.object(
                validate,
                "embed_b",
                side_effect=lambda m, ts: _VecArray([[1.0, 0.0] if m == "float32" else [0.5, 0.0] for _ in ts]),
            ),
            mock.patch.object(validate.time, "perf_counter", side_effect=lambda: next(times2)),
        ):
            res2 = validate.dtype_gate(chunks)
        self.assertFalse(res2["parity_ok"])
        self.assertEqual(res2["chosen"], "float32")

    def test_wrapped_b_serves_batches_over_loopback(self):
        class _FakeMat:
            def __init__(self, n: int):
                self._n = n

            def tolist(self):
                return [[0.5, 0.5] for _ in range(self._n)]

        seen_batches: list[int] = []

        def fake_embed_b(model, texts):
            seen_batches.append(len(texts))
            return _FakeMat(len(texts))

        orig_server = validate.ThreadingHTTPServer

        class _ClosingServer(orig_server):
            def shutdown(self):
                super().shutdown()
                self.server_close()

        orig_urlopen = validate.urllib.request.urlopen

        def _closing_urlopen(*args, **kwargs):
            with orig_urlopen(*args, **kwargs) as resp:
                data = resp.read()
            return types.SimpleNamespace(read=lambda: data)

        chunks = [{"body": f"chunk {i}"} for i in range(5)]
        with (
            mock.patch.object(validate, "BATCH", 2),
            mock.patch.object(validate, "ThreadingHTTPServer", _ClosingServer),
            mock.patch.object(validate.urllib.request, "urlopen", side_effect=_closing_urlopen),
            mock.patch.object(validate, "load_b", return_value=("stub-model", 10)),
            mock.patch.object(validate, "embed_b", side_effect=fake_embed_b),
        ):
            secs = validate.wrapped_b(chunks, "float32")
        self.assertGreaterEqual(secs, 0.0)
        self.assertEqual(seen_batches, [2, 2, 1])


class QueryAndGradeHelpersTests(unittest.TestCase):
    def test_collect_queries_from_bash_and_when(self):
        self.assertEqual(
            collect_queries.from_bash('rnd search "cuda graphs" --limit=5 && python -m rnd readouts rrf'),
            [("rnd search", "cuda graphs"), ("rnd readouts", "rrf")],
        )
        self.assertIsNotNone(collect_queries.when("2026-10-15T12:00:00Z"))
        self.assertIsNone(collect_queries.when("not-a-timestamp"))
        self.assertIsNone(collect_queries.when(None))

    def test_check_grades_validates_packet_completeness(self):
        with tempfile.TemporaryDirectory() as tmp:
            grading_dir = Path(tmp) / "grading"
            grades_dir = Path(tmp) / "grades"
            grading_dir.mkdir()
            grades_dir.mkdir()
            (grading_dir / "q01.jsonl").write_text(
                '{"chunk_id": 1}\n{"chunk_id": 2}\n',
                encoding="utf-8",
            )
            (grades_dir / "q01.jsonl").write_text(
                json.dumps({"query_id": "q01", "chunk_id": 1, "grade": 2, "reason": "direct match"})
                + "\n"
                + json.dumps({"query_id": "q01", "chunk_id": 2, "grade": 0, "reason": "unrelated"})
                + "\n",
                encoding="utf-8",
            )
            with (
                warnings.catch_warnings(),
                mock.patch.object(check_grades, "GRADING", grading_dir),
                mock.patch.object(check_grades, "GRADES", grades_dir),
            ):
                warnings.simplefilter("ignore", ResourceWarning)
                ok_line = check_grades.check("q01")
                self.assertIn("OK ", ok_line)
                self.assertIn("missing 0 extra 0 dupes 0 bad 0", ok_line)

                # Overwrite with a missing chunk and invalid grade.
                (grades_dir / "q01.jsonl").write_text(
                    json.dumps({"query_id": "q01", "chunk_id": 1, "grade": 5, "reason": "bad grade"}) + "\n",
                    encoding="utf-8",
                )
                bad_line = check_grades.check("q01")
                self.assertIn("BAD", bad_line)
                self.assertIn("missing 1", bad_line)
                self.assertIn("bad 1", bad_line)
                gc.collect()


if __name__ == "__main__":
    unittest.main()
