"""Start the app from the Windows installer (FDE Trainer.exe), or with `python -m server.launcher`.

The installed program folder is read only for the app. Your data and settings go to a folder of
your own, so an update or an uninstall never deletes them:
    %LOCALAPPDATA%\\FDE Trainer\\   (data\\, .env, learner_profile.md)
Set FDE_HOME to use another folder.

The port is always 8765: the browser keeps a copy of your progress per address, so a new port
would look like a new, empty app. If the app already runs, this only opens the browser.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"


def user_home() -> Path:
    """The folder for your data and settings (made if it is missing)."""
    if os.environ.get("FDE_HOME"):
        home = Path(os.environ["FDE_HOME"])
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        home = Path(base) / "FDE Trainer"
    home.mkdir(parents=True, exist_ok=True)
    return home


def prepare(home: Path) -> None:
    """Point the app at the user folder. Must run before server.config is imported."""
    os.environ.setdefault("FDE_DATA_DIR", str(home / "data"))
    os.environ.setdefault("FDE_ENV_FILE", str(home / ".env"))
    os.environ.setdefault("FDE_PROFILE_FILE", str(home / "learner_profile.md"))
    os.environ.setdefault("FDE_PORT", str(PORT))


def app_is_running(timeout: float = 1.0) -> bool:
    """True when an FDE Trainer server already answers on the port."""
    try:
        with urllib.request.urlopen(f"{URL}/api/health", timeout=timeout) as response:
            return response.status == 200 and b'"ok"' in response.read()
    except OSError:
        return False


def open_browser_when_ready(max_seconds: float = 60) -> None:
    """Open the browser as soon as the server answers, so the first page always loads."""
    end = time.monotonic() + max_seconds
    while time.monotonic() < end:
        if app_is_running(timeout=0.5):
            if os.environ.get("FDE_NO_BROWSER") != "1":
                webbrowser.open(URL)
            return
        time.sleep(0.3)


def main() -> int:
    home = user_home()
    prepare(home)
    if app_is_running():
        print(f"FDE Trainer is already running. Opening {URL}")
        if os.environ.get("FDE_NO_BROWSER") != "1":
            webbrowser.open(URL)
        return 0

    import uvicorn  # after prepare(): the app reads the folders when it is imported

    from server.app import app

    print("FDE Trainer")
    print(f"  Address:   {URL}")
    print(f"  Your data: {home}")
    print("  Close this window to stop the app.\n")
    threading.Thread(target=open_browser_when_ready, daemon=True).start()
    try:
        uvicorn.run(app, host=HOST, port=PORT, log_level="warning")
    except (OSError, SystemExit) as exc:  # uvicorn exits when another program uses the port
        if isinstance(exc, SystemExit) and not exc.code:
            return 0
        print(f"\nCannot start on port {PORT}. Another program uses it. Close that program and try again.")
        pause()
        return 1
    return 0


def pause() -> None:
    """Keep the window open so the message can be read (the installed app has its own window)."""
    if getattr(sys, "frozen", False) and sys.stdin and sys.stdin.isatty():
        input("Press Enter to close.")


if __name__ == "__main__":
    sys.exit(main())
