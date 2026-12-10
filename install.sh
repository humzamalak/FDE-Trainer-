#!/usr/bin/env bash
# Install or update FDE Trainer on macOS or Linux with one command:
#
#   curl -fsSL https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.sh | bash
#
# What it does:
# 1. Gets the code into ~/FDE-Trainer (set FDE_DIR to use another folder).
#    With Git: clone, or "git pull" when the folder is already there. Without Git: the ZIP from GitHub.
# 2. On a Mac: puts "FDE Trainer.command" on the desktop (double-click it to start the app).
# 3. Starts the app (run.sh). The first start gets Python 3.12+ if needed, installs the packages
#    and opens the browser.
# Run it again at any time to update. Your data (data/, .env, learner_profile.md) is never touched.
set -euo pipefail
REPO="humzamalak/FDE-Trainer-"
DIR="${FDE_DIR:-$HOME/FDE-Trainer}"
REF="${FDE_REF:-main}"   # a branch, for testing

echo "FDE Trainer: installing into $DIR"

if command -v git >/dev/null 2>&1 && git --version >/dev/null 2>&1; then
  if [ -d "$DIR/.git" ]; then
    echo "Updating the code (git pull)..."
    git -C "$DIR" pull --ff-only || { echo "git pull failed (you changed files in $DIR?). Fix it, or set FDE_DIR to a new folder."; exit 1; }
  elif [ -d "$DIR" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
    echo "$DIR exists and is not a Git folder. Move it away, or set FDE_DIR to another folder, then run this again."; exit 1
  else
    git clone --depth 1 --branch "$REF" "https://github.com/$REPO.git" "$DIR"
  fi
else
  # On a Mac without the developer tools, "git" only asks to install them: use the ZIP instead.
  echo "Git is not available: downloading the code as a ZIP..."
  tmp=$(mktemp -d)
  curl -fsSL "https://github.com/$REPO/archive/refs/heads/$REF.zip" -o "$tmp/code.zip"
  (cd "$tmp" && unzip -q code.zip)
  mkdir -p "$DIR"
  # Copy over the old code. data/, .env, .venv and learner_profile.md are not in the ZIP, so they stay.
  cp -R "$tmp"/*/. "$DIR"/
  rm -rf "$tmp"
fi
chmod +x "$DIR/run.sh" "$DIR/start.command" 2>/dev/null || true

if [ "$(uname)" = "Darwin" ] && [ -d "$HOME/Desktop" ]; then
  launcher="$HOME/Desktop/FDE Trainer.command"
  printf '#!/usr/bin/env bash\nexec "%s/start.command"\n' "$DIR" > "$launcher"
  chmod +x "$launcher"
  echo "Made 'FDE Trainer.command' on your desktop. Double-click it to start the app."
fi

if [ "${FDE_NO_START:-}" = "1" ]; then echo "Installed. Start it with: $DIR/run.sh"; exit 0; fi
echo "Starting the app. The first start takes a few minutes; the browser opens when it is ready."
cd "$DIR"
exec ./run.sh
