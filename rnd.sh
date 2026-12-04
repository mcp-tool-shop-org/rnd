#!/bin/sh
# POSIX wrapper: run the rnd CLI from any directory.
here="$(cd "$(dirname "$0")" && pwd)"
if [ -n "${PYTHON:-}" ]; then
  py="$PYTHON"
elif command -v python >/dev/null 2>&1; then
  py="python"
else
  py="python3"
fi
if ! command -v "$py" >/dev/null 2>&1 && ! { [ -f "$py" ] && [ -x "$py" ]; }; then
  printf 'rnd.sh: error: Python >=3.10 not found (tried %s). Install Python 3.10+ or set PYTHON=/path/to/python3.\n' "$py" >&2
  exit 127
fi
PYTHONPATH="${here}${PYTHONPATH:+:$PYTHONPATH}" exec "$py" -m mcptoolshop_rnd "$@"
