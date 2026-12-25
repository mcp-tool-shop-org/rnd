#!/bin/sh
# POSIX wrapper: run the rnd CLI from any directory.
set -eu
script="$0"
while [ -L "$script" ]; do
  link="$(readlink "$script")"
  case "$link" in
    /*) script="$link" ;;
    *) script="$(dirname "$script")/$link" ;;
  esac
done
here="$(cd "$(dirname "$script")" && pwd)"

is_py310_plus() {
  cand="$1"
  if ! command -v "$cand" >/dev/null 2>&1 && ! { [ -f "$cand" ] && [ -x "$cand" ]; }; then
    return 1
  fi
  "$cand" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >/dev/null 2>&1
}

py=""
if [ -n "${PYTHON:-}" ]; then
  if is_py310_plus "$PYTHON"; then
    py="$PYTHON"
  fi
  tried="$PYTHON"
else
  tried="python, python3"
  for cand in python python3; do
    if is_py310_plus "$cand"; then
      py="$cand"
      break
    fi
  done
fi

if [ -z "$py" ]; then
  printf 'rnd.sh: error: Python >=3.10 not found (tried %s). Install Python 3.10+ or set PYTHON=/path/to/python3 (single executable path).\n' "$tried" >&2
  exit 127
fi
PYTHONPATH="${here}${PYTHONPATH:+:$PYTHONPATH}" exec "$py" -m mcptoolshop_rnd "$@"
