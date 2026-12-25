"""The CUDA-backend diagnosis harness's own tests, run with the suite.

They live beside the frozen harness in experiments/ollama-cuda-backend/diag/. They include an offline dry run of the
harness's main() through every arm to the verdict, so a bug on that path fails here, not under a GPU grant.
"""

import os
import sys
import unittest

import mcptoolshop_rnd.abmine  # ensure this checkout's package is loaded before diag_test mutates sys.path  # noqa: F401

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIAG = os.path.join(REPO, "experiments", "ollama-cuda-backend", "diag")


def _load_diag_test_module():
    saved_path = list(sys.path)
    try:
        if DIAG not in sys.path:
            sys.path.insert(0, DIAG)
        import test_diag_test
    finally:
        sys.path[:] = saved_path
    return test_diag_test


def _export_test_cases(mod, namespace):
    for name, obj in vars(mod).items():
        if (
            isinstance(obj, type)
            and issubclass(obj, unittest.TestCase)
            and obj.__module__ == mod.__name__
            and any(attr.startswith("test") for attr in dir(obj))
        ):
            namespace[name] = obj


_DIAG_MOD = _load_diag_test_module()
# Re-export TestCase subclasses at module scope so both pytest and unittest discover and run them.
_export_test_cases(_DIAG_MOD, globals())


if __name__ == "__main__":
    unittest.main()
