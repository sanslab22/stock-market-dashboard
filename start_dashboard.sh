#!/bin/sh
set -eu

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHON="$ROOT_DIR/.venv/bin/python"

if [ ! -x "$PYTHON" ]; then
  PYTHON=$(command -v python3 || true)
fi
if [ -z "$PYTHON" ]; then
  echo "Python 3 is required to run the dashboard backend." >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "npm is required to run the dashboard frontend." >&2
  exit 1
fi
if [ ! -x "$ROOT_DIR/frontend/node_modules/.bin/vite" ]; then
  echo "Frontend dependencies are missing. Run: npm --prefix frontend install" >&2
  exit 1
fi

api_pid=
stream_pid=
cleanup() {
  status=$?
  trap - EXIT INT TERM
  if [ -n "$stream_pid" ]; then
    kill "$stream_pid" 2>/dev/null || true
    wait "$stream_pid" 2>/dev/null || true
  fi
  if [ -n "$api_pid" ]; then
    kill "$api_pid" 2>/dev/null || true
    wait "$api_pid" 2>/dev/null || true
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

"$PYTHON" "$ROOT_DIR/backend/scripts/realtime_api.py" &
api_pid=$!
"$PYTHON" "$ROOT_DIR/backend/scripts/stream_mock_data.py" \
  --interval "${STREAM_INTERVAL:-10}" &
stream_pid=$!

printf 'Dashboard starting. Press Ctrl+C to stop all services.\n'
npm --prefix "$ROOT_DIR/frontend" run dev -- --host 127.0.0.1
