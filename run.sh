#!/usr/bin/env bash
# Start FDE Trainer on macOS / Linux / WSL.
# Reinstalls packages when requirements.txt changes; opens the browser when the server answers.
# If the app already runs, this only opens the browser.
set -euo pipefail
cd "$(dirname "$0")"

PORT=8765
URL="http://127.0.0.1:$PORT"
STAMP=".venv/requirements.sha256"

open_browser() {
  (command -v xdg-open >/dev/null && xdg-open "$URL") || (command -v open >/dev/null && open "$URL") || true
}

# True when an FDE Trainer server answers (Python, so it works without curl).
app_running() {
  "$1" - "$URL" <<'EOF' >/dev/null 2>&1
import sys, urllib.request
with urllib.request.urlopen(sys.argv[1] + "/api/health", timeout=2) as r:
    sys.exit(0 if b'"ok"' in r.read() else 1)
EOF
}

# Python 3.12 or newer. macOS's own python3 (from the Xcode tools) is often older.
find_python() {
  for p in python3.13 python3.12 python3 python; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c "import sys; sys.exit(sys.version_info < (3, 12))" 2>/dev/null; then
      echo "$p"
      return 0
    fi
  done
  return 1
}

if ! PY=$(find_python); then
  echo "Python 3.12 or newer is not installed. Install it from python.org (or: brew install python@3.12), then start again." >&2
  exit 1
fi

if app_running "$PY"; then
  echo "FDE Trainer is already running. Opening $URL"
  open_browser
  exit 0
fi
if ! "$PY" -c "import socket; s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.bind(('127.0.0.1', $PORT))" 2>/dev/null; then
  echo "Port $PORT is used by another program. Close it, then start again." >&2
  exit 1
fi

# A .venv from a Python that was removed or updated no longer works: make it again.
if [ -e .venv ] && ! .venv/bin/python -c "import sys; sys.exit(sys.version_info < (3, 12))" 2>/dev/null; then
  echo "The .venv folder does not work with this computer's Python. Making it again..."
  rm -rf .venv
fi
if [ ! -x .venv/bin/python ]; then
  echo "Creating virtual environment with $("$PY" --version)..."
  "$PY" -m venv .venv
fi

want=$("$PY" -c "import hashlib;print(hashlib.sha256(open('requirements.txt','rb').read()).hexdigest().upper())")
have=$(cat "$STAMP" 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  echo "Installing packages (requirements.txt changed or first run)..."
  .venv/bin/python -m pip install --upgrade pip --quiet
  if ! .venv/bin/python -m pip install -r requirements.txt; then
    echo "pip install failed. Check your internet connection, fix the error above and start again." >&2
    exit 1
  fi
  echo "$want" > "$STAMP"
fi

[ -f .env ] || { cp .env.example .env; echo "Created .env. To use the AI features, open Settings in the app (no need to edit .env)."; }

(
  for _ in $(seq 120); do
    if app_running .venv/bin/python; then
      open_browser
      exit 0
    fi
    sleep 0.5
  done
) &

echo "Starting FDE Trainer at $URL (Ctrl+C to stop)"
exec .venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port "$PORT"
