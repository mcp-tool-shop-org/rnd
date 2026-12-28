#!/usr/bin/env bash
# One command for test + build + smoke. Exits non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONPATH="${PWD}${PYTHONPATH:+:$PYTHONPATH}"

probe_reason=""
check_py310_plus() {
  local cand="$1" out="" rc=0
  if ! command -v "$cand" >/dev/null 2>&1 && ! { [ -f "$cand" ] && [ -x "$cand" ]; }; then
    probe_reason="not found"
    return 1
  fi
  if out="$("$cand" -c "import sys; print('%d.%d.%d' % sys.version_info[:3]); raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" 2>/dev/null)"; then
    probe_reason=""
    return 0
  else
    rc=$?
    out="${out%$'\r'}"
    if [ "$rc" -eq 2 ] && [[ "$out" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
      probe_reason="version ${out} < 3.10"
    else
      probe_reason="probe failed"
    fi
    return 1
  fi
}

PY=""
details=""
if [ -n "${PYTHON:-}" ]; then
  if check_py310_plus "$PYTHON"; then
    PY="$PYTHON"
  else
    details="${PYTHON}: ${probe_reason}"
  fi
else
  for cand in python python3; do
    if check_py310_plus "$cand"; then
      PY="$cand"
      break
    fi
    if [ -n "$details" ]; then
      details="${details}; ${cand}: ${probe_reason}"
    else
      details="${cand}: ${probe_reason}"
    fi
  done
fi

if [ -z "$PY" ]; then
  echo "verify.sh: error: Python >=3.10 not found (${details}). Install Python 3.10+ or set PYTHON=/path/to/python3." >&2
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

echo "== tests"
if "$PY" -c "import pytest" >/dev/null 2>&1; then
  "$PY" -W error -m pytest
else
  "$PY" -W error -m unittest discover -s tests -t .
  "$PY" -W error -m unittest discover -s experiments/interlock-relay/stage1 -p "test_*.py"
  "$PY" -W error -m unittest discover -s experiments/ollama-cuda-backend/diag -p "test_*.py"
  "$PY" -W error -m unittest discover -s experiments/data-designer/tests -p "test_*.py"
fi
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
