#!/usr/bin/env bash
# One command for test + build + smoke. Exits non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="${PWD}${PYTHONPATH:+:$PYTHONPATH}"
if [ -n "${PYTHON:-}" ]; then
  PY="$PYTHON"
elif command -v python >/dev/null 2>&1; then
  PY="python"
else
  PY="python3"
fi
if ! command -v "$PY" >/dev/null 2>&1 && ! { [ -f "$PY" ] && [ -x "$PY" ]; }; then
  echo "verify.sh: error: Python >=3.10 not found (tried '$PY'). Install Python 3.10+ or set PYTHON=/path/to/python3." >&2
  exit 127
fi
if ! missing=$("$PY" -c "import importlib.util; print(' '.join(m for m in ('hypothesis', 'setuptools') if importlib.util.find_spec(m) is None))"); then
  echo "verify.sh: error: failed to probe Python dependencies using '$PY'." >&2
  exit 1
fi
if [ -n "$missing" ]; then
  echo 'verify.sh: error: missing required packages ('"$missing"'). Install with: pip install hypothesis "setuptools>=77"' >&2
  exit 1
fi

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
db="$tmpdir/rnd.db"

echo "== tests";  "$PY" -m unittest discover -s tests -t .
echo "== check";  "$PY" -m mcptoolshop_rnd check
echo "== build";  "$PY" -m mcptoolshop_rnd --db "$db" build
echo "== smoke"
echo "-- smoke: mcptoolshop_rnd --version"
"$PY" -m mcptoolshop_rnd --version || { echo "verify.sh: smoke failed: $PY -m mcptoolshop_rnd --version" >&2; exit 1; }
echo "-- smoke: rnd --version"
"$PY" -m rnd --version >/dev/null || { echo "verify.sh: smoke failed: $PY -m rnd --version" >&2; exit 1; }
echo "-- smoke: search cuda --limit 1"
"$PY" -m mcptoolshop_rnd --db "$db" search cuda --limit 1 >/dev/null || { echo "verify.sh: smoke failed: search cuda --limit 1" >&2; exit 1; }
echo "-- smoke: tools --json"
"$PY" -m mcptoolshop_rnd --db "$db" tools --json | "$PY" -c "import json,sys; assert json.load(sys.stdin), 'no instruments'" || { echo "verify.sh: smoke failed: tools --json" >&2; exit 1; }
echo "-- smoke: stats"
"$PY" -m mcptoolshop_rnd --db "$db" stats >/dev/null || { echo "verify.sh: smoke failed: stats" >&2; exit 1; }
echo "verify: ok"
