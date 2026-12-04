#!/usr/bin/env bash
# Measure Colab's compute-unit rate per GPU type: one short session each.
#
#   GPUS="T4 L4 A100" ./rates.sh
#
# For each card: read `colab usage`, start a session, read the rate while it runs,
# run probe.py on it (wrapped in an outer timeout: a hung exec must not hold a paid
# VM), stop the session, and read the balance after. The rate shows while a session
# runs; the balance only moves after it ends. The last line lists any session still
# alive, and it must be empty.
set -uo pipefail

usage() {
  cat <<'EOF'
Usage: GPUS="T4 L4 A100" ./rates.sh

Measure Colab's compute-unit rate per GPU type by starting one short session per
GPU in $GPUS (default: "T4 L4 A100"), polling `colab usage`, running probe.py,
and stopping the session.

Options:
  -h, --help    Show this help message and exit.
EOF
}

for arg in "$@"; do
  case "$arg" in
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "ERROR: unknown argument: $arg" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if ! command -v colab >/dev/null 2>&1; then
  echo "ERROR: 'colab' command not found on PATH; install colab-cli and ensure it is on PATH." >&2
  exit 1
fi

here="$(cd "$(dirname "$0")" && pwd)"
export COLUMNS=150
active_session=""
cleanup_session() {
  if [ -n "${active_session:-}" ]; then
    local target="$active_session"
    active_session=""
    colab stop -s "$target" 2>&1 | tail -2 || true
  fi
}
trap 'cleanup_session; exit 130' INT
trap 'cleanup_session; exit 143' TERM
trap 'cleanup_session' EXIT

show_usage() {
  local pattern="$1"
  local out
  if ! out="$(colab usage 2>&1)"; then
    echo "ERROR: 'colab usage' failed:" >&2
    printf '%s\n' "$out" >&2
    return 1
  fi
  printf '%s\n' "$out" | grep -E "$pattern" || true
}

for gpu in ${GPUS:-T4 L4 A100}; do
  s="rate-$gpu"
  echo "===== $gpu $(date -u +%FT%TZ)"
  show_usage "balance|rate" || true
  active_session="$s"
  if colab new --gpu "$gpu" -s "$s" 2>&1 | tail -3; then
    sleep 20
    echo "-- during"
    show_usage "balance|rate|assign" || true
    timeout 180 colab exec -s "$s" -f "$here/probe.py" --timeout 90 2>&1 | tail -25 || echo "ERROR: colab exec failed for $s" >&2
  else
    echo "ERROR: colab new failed for GPU $gpu (session $s); skipping exec." >&2
  fi
  colab stop -s "$s" 2>&1 | tail -2 || true
  active_session=""
  sleep 5
  echo "-- after"
  show_usage "balance|rate|assign" || true
done
echo "== sessions still alive (must be none):"
colab sessions 2>&1 | tail -5
