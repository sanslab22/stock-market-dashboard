#!/bin/sh
set -eu

include_outside_session=0
mock_mode=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --include-outside-session) include_outside_session=1 ;;
    --mock) mock_mode=1 ;;
    *)
      echo "Usage: $0 [--include-outside-session] [--mock]" >&2
      exit 2
      ;;
  esac
  shift
done

ROOT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PYTHON="$ROOT_DIR/.venv/bin/python"
VITE="$ROOT_DIR/frontend/node_modules/.bin/vite"

if [ ! -x "$PYTHON" ]; then
  PYTHON=$(command -v python3 || true)
fi
if [ -z "$PYTHON" ]; then
  echo "Python 3 is required to run the dashboard backend." >&2
  exit 1
fi
if [ ! -x "$VITE" ]; then
  echo "Frontend dependencies are missing. Run: npm --prefix frontend install" >&2
  exit 1
fi
if ! command -v lsof >/dev/null 2>&1; then
  echo "lsof is required to verify that dashboard ports are free." >&2
  exit 1
fi

assert_port_free() {
  port=$1
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    echo "Port $port is already in use. Stop the existing process before starting the dashboard." >&2
    exit 1
  fi
}

wait_for_port_free() {
  port=$1
  attempts=0
  while lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; do
    attempts=$((attempts + 1))
    if [ "$attempts" -ge 15 ]; then
      echo "Port $port is still in use after stopping the dashboard." >&2
      return 1
    fi
    sleep 1
  done
}

wait_for_port_listening() {
  port=$1
  while ! lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; do
    if ! kill -0 "$api_pid" 2>/dev/null; then
      echo "The market data API exited before becoming ready." >&2
      return 1
    fi
    sleep 1
  done
}

assert_port_free 8010
assert_port_free 5173

api_pid=
vite_pid=
stop_process() {
  pid=$1
  if [ -n "$pid" ]; then
    kill -TERM "$pid" 2>/dev/null || true
    kill -CONT "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
  fi
}

cleanup() {
  status=$?
  trap - EXIT INT TERM
  stop_process "$vite_pid"
  stop_process "$api_pid"
  wait_for_port_free 5173 || status=1
  wait_for_port_free 8010 || status=1
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [ "$mock_mode" -eq 1 ]; then
  "$PYTHON" "$ROOT_DIR/backend/scripts/realtime_api.py" --mock &
else
  if [ -r /dev/tty ]; then
    "$PYTHON" "$ROOT_DIR/backend/scripts/realtime_api.py" < /dev/tty &
  else
    "$PYTHON" "$ROOT_DIR/backend/scripts/realtime_api.py" &
  fi
fi
api_pid=$!

if [ "$mock_mode" -eq 1 ]; then
  printf 'Dashboard starting with generated provider mock data. Press Ctrl+C to stop backend and frontend.\n'
else
  printf 'Enter the Robinhood password when prompted; the dashboard UI starts after you submit it.\n'
fi
wait_for_port_listening 8010
(
  cd "$ROOT_DIR/frontend"
  export VITE_INCLUDE_OUTSIDE_SESSION=$include_outside_session
  export VITE_USE_MOCK_DATA=$mock_mode
  exec "$VITE" --host 127.0.0.1
) &
vite_pid=$!
wait "$vite_pid"
