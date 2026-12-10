#!/usr/bin/env bash
# Start FDE Trainer on macOS / Linux / WSL.
# Reinstalls packages when requirements.txt changes; opens the browser when the server answers.
set -euo pipefail
cd "$(dirname "$0")"

URL="http://127.0.0.1:8765"
STAMP=".venv/requirements.sha256"

# A Python 3.12+ (macOS ships an older python3). Else uv, which downloads its own Python (no admin rights).
find_python() {
  for p in python3.13 python3.12 python3 python; do
    if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
      echo "$p"; return 0
    fi
  done
  return 1
}
find_uv() {
  command -v uv 2>/dev/null && return 0
  for p in "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do [ -x "$p" ] && { echo "$p"; return 0; }; done
  return 1
}
if [ ! -x .venv/bin/python ]; then
  if py=$(find_python); then
    echo "Creating virtual environment with $py..."
    "$py" -m venv .venv
  else
    echo "Python 3.12 or newer is not installed. Getting it with uv (no admin rights, about 30 MB, once)..."
    uv=$(find_uv) || { curl -LsSf https://astral.sh/uv/install.sh | sh; uv=$(find_uv); } || {
      echo "Could not install uv. Install Python 3.12+ (python.org or 'brew install python@3.12'), then run this again."; exit 1; }
    "$uv" venv --seed --python 3.12 .venv
  fi
fi

want=$(.venv/bin/python -c "import hashlib;print(hashlib.sha256(open('requirements.txt','rb').read()).hexdigest().upper())")
have=$(cat "$STAMP" 2>/dev/null || true)
if [ "$want" != "$have" ]; then
  echo "Installing packages (requirements.txt changed or first run)..."
  .venv/bin/pip install --upgrade pip --quiet
  .venv/bin/pip install -r requirements.txt --quiet --disable-pip-version-check
  echo "$want" > "$STAMP"
fi

[ -f .env ] || { cp .env.example .env; echo "Created .env. To use the AI features, open Settings in the app (no need to edit .env)."; }

# Already running (a second start): open the browser and stop here.
if curl -fs "$URL/api/health" 2>/dev/null | grep -q '"ok"'; then
  echo "FDE Trainer already runs at $URL. Opening the browser."
  (command -v xdg-open >/dev/null && xdg-open "$URL") || (command -v open >/dev/null && open "$URL") || true
  exit 0
fi

(
  for _ in $(seq 120); do
    if curl -fs "$URL/api/health" >/dev/null 2>&1; then
      (command -v xdg-open >/dev/null && xdg-open "$URL") || (command -v open >/dev/null && open "$URL") || true
      exit 0
    fi
    sleep 0.5
  done
) &

echo ""
echo "  FDE Trainer runs at $URL"
echo "  Keep this window open while you study. Close it (or press Ctrl+C) to stop."
echo ""
exec .venv/bin/python -m uvicorn server.app:app --host 127.0.0.1 --port 8765 --log-level warning
