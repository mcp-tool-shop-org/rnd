#!/usr/bin/env bash
# One command for test + build + smoke. Exits non-zero on the first failure.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python}"

tmpdir="$(mktemp -d)"
trap 'rm -rf "$tmpdir"' EXIT
db="$tmpdir/rnd.db"

echo "== tests";  "$PY" -m unittest discover -s tests -t .
echo "== check";  "$PY" -m mcptoolshop_rnd check
echo "== build";  "$PY" -m mcptoolshop_rnd --db "$db" build
echo "== smoke"
"$PY" -m mcptoolshop_rnd --version
"$PY" -m rnd --version >/dev/null
"$PY" -m mcptoolshop_rnd --db "$db" search cuda --limit 1 >/dev/null
"$PY" -m mcptoolshop_rnd --db "$db" tools --json | "$PY" -c "import json,sys; assert json.load(sys.stdin), 'no instruments'"
"$PY" -m mcptoolshop_rnd --db "$db" stats >/dev/null
echo "verify: ok"
