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
PYTHONPATH="${here}${PYTHONPATH:+:$PYTHONPATH}" exec "$py" -m mcptoolshop_rnd "$@"
