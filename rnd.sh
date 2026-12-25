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

probe_reason=""
check_py310_plus() {
  cand="$1"
  if ! command -v "$cand" >/dev/null 2>&1 && ! { [ -f "$cand" ] && [ -x "$cand" ]; }; then
    probe_reason="not found"
    return 1
  fi
  out=""
  if out="$("$cand" -c "import sys; print('%d.%d.%d' % sys.version_info[:3]); raise SystemExit(0 if sys.version_info >= (3, 10) else 2)" 2>/dev/null)"; then
    probe_reason=""
    return 0
  else
    rc=$?
    cr="$(printf '\r')"
    out="${out%"$cr"}"
    case "$rc:$out" in
      2:[0-9]*.[0-9]*.[0-9]*) probe_reason="version ${out} < 3.10" ;;
      *) probe_reason="probe failed" ;;
    esac
    return 1
  fi
}

py=""
details=""
if [ -n "${PYTHON:-}" ]; then
  if check_py310_plus "$PYTHON"; then
    py="$PYTHON"
  else
    details="${PYTHON}: ${probe_reason}"
  fi
else
  for cand in python python3; do
    if check_py310_plus "$cand"; then
      py="$cand"
      break
    fi
    if [ -n "$details" ]; then
      details="${details}; ${cand}: ${probe_reason}"
    else
      details="${cand}: ${probe_reason}"
    fi
  done
fi

if [ -z "$py" ]; then
  printf 'rnd.sh: error: Python >=3.10 not found (%s). Install Python 3.10+ or set PYTHON=/path/to/python3 (single executable path).\n' "$details" >&2
  exit 127
fi
PYTHONPATH="${here}${PYTHONPATH:+:$PYTHONPATH}" exec "$py" -m mcptoolshop_rnd "$@"
