#!/usr/bin/env bash
# One command for test + build + smoke. Exits non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="${PWD}${PYTHONPATH:+:$PYTHONPATH}"

is_py310_plus() {
  local cand="$1"
  if ! command -v "$cand" >/dev/null 2>&1 && ! { [ -f "$cand" ] && [ -x "$cand" ]; }; then
    return 1
  fi
  "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1
}

PY=""
if [ -n "${PYTHON:-}" ]; then
  if is_py310_plus "$PYTHON"; then
    PY="$PYTHON"
  fi
  tried="$PYTHON"
else
  tried="python, python3"
  for cand in python python3; do
    if is_py310_plus "$cand"; then
      PY="$cand"
      break
    fi
  done
fi

if [ -z "$PY" ]; then
  echo "verify.sh: error: Python >=3.10 not found (tried '$tried'). Install Python 3.10+ or set PYTHON=/path/to/python3." >&2
  exit 127
fi

if ! missing=$("$PY" -c "
import importlib.metadata, importlib.util, re
bad = []
if importlib.util.find_spec('hypothesis') is None:
    bad.append('hypothesis')
if importlib.util.find_spec('setuptools') is None:
    bad.append('setuptools>=78.1.1')
else:
    ver = importlib.metadata.version('setuptools')
    m = re.match(r'^(\d+)(?:\.(\d+))?(?:\.(\d+))?', ver)
    parts = tuple(int(g or 0) for g in m.groups()) if m else ()
    if not parts or parts < (78, 1, 1):
        bad.append(f'setuptools>=78.1.1 (found {ver})')
print(' '.join(bad))
"); then
  echo "verify.sh: error: failed to probe Python dependencies using '$PY'." >&2
  exit 1
fi
if [ -n "$missing" ]; then
  echo 'verify.sh: error: missing required packages ('"$missing"'). Install with: pip install hypothesis "setuptools>=78.1.1"' >&2
  exit 1
fi

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
db="$tmpdir/rnd.db"

echo "== tests";  "$PY" -W error -m unittest discover -s tests -t .
echo "== check";  "$PY" -m mcptoolshop_rnd check
echo "== build";  "$PY" -m mcptoolshop_rnd --db "$db" build
echo "== smoke"
echo "-- smoke: mcptoolshop_rnd --version"
"$PY" -m mcptoolshop_rnd --version || { echo "verify.sh: smoke failed: $PY -m mcptoolshop_rnd --version" >&2; exit 1; }
echo "-- smoke: rnd --version"
"$PY" -m rnd --version >/dev/null || { echo "verify.sh: smoke failed: $PY -m rnd --version" >&2; exit 1; }
echo "-- smoke: search cuda --limit 1"
search_out="$("$PY" -m mcptoolshop_rnd --db "$db" search cuda --limit 1)" || { echo "verify.sh: smoke failed: search cuda --limit 1" >&2; exit 1; }
[ -n "$search_out" ] || { echo "verify.sh: smoke failed: search cuda --limit 1 returned empty output" >&2; exit 1; }
echo "-- smoke: tools --json"
"$PY" -m mcptoolshop_rnd --db "$db" tools --json | "$PY" -c "import json,sys; assert json.load(sys.stdin), 'no instruments'" || { echo "verify.sh: smoke failed: tools --json" >&2; exit 1; }
echo "-- smoke: stats"
"$PY" -m mcptoolshop_rnd --db "$db" stats >/dev/null || { echo "verify.sh: smoke failed: stats" >&2; exit 1; }
echo "verify: ok"
