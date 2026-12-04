"""The CUDA-backend diagnosis harness's own tests, run with the suite.

They live beside the frozen harness in experiments/ollama-cuda-backend/diag/. They include an offline dry run of the
harness's main() through every arm to the verdict, so a bug on that path fails here, not under a GPU grant.
"""

import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIAG = os.path.join(REPO, "experiments", "ollama-cuda-backend", "diag")


def load_tests(loader, tests, pattern):
    import mcptoolshop_rnd.abmine  # ensure this checkout's package is loaded before diag_test mutates sys.path  # noqa: F401

    saved_path = list(sys.path)
    try:
        if DIAG not in sys.path:
            sys.path.insert(0, DIAG)
        import test_diag_test
    finally:
        sys.path[:] = saved_path

    tests.addTests(loader.loadTestsFromModule(test_diag_test))
    return tests


if __name__ == "__main__":
    unittest.main()
