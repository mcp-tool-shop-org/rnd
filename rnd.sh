#!/bin/sh
# POSIX wrapper: run the rnd CLI from any directory.
here="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="${here}${PYTHONPATH:+:$PYTHONPATH}" exec "${PYTHON:-python}" -m mcptoolshop_rnd "$@"
