"""Get the local model's server (Ollama) running, so the learner never has to start it by hand.

The app starts the installed Ollama when the local model is in use and Ollama does not answer:
at server start-up (in the background) and before it starts Clicky.

Why the app and not Clicky: Clicky also starts Ollama when its Ollama address does not answer, and
that Ollama gets Clicky's environment. Clicky's Ollama address is this app
(OLLAMA_HOST=http://127.0.0.1:8765/clicky), and an Ollama server reads OLLAMA_HOST as the address
to LISTEN on: it tried to take the app's port, crashed in a loop, and Clicky said Ollama was not
installed. Started here, Ollama gets OLLAMA_HOST from LOCAL_BASE_URL, the address the app asks on.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

from server import config

WAIT_SECONDS = 25
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
_lock = threading.Lock()  # start-up and a Clicky start at the same moment start one Ollama


def answers(timeout: float = 2) -> bool:
    """True when Ollama answers at LOCAL_BASE_URL."""
    try:
        with urllib.request.urlopen(config.local_url().rstrip("/") + "/api/tags", timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def program() -> Path | None:
    """The installed Ollama: its tray app (which keeps the server running), else ollama.exe. None if not found."""
    found = shutil.which("ollama")
    folders = [Path(found).parent] if found else []
    for name in ("LOCALAPPDATA", "PROGRAMFILES"):
        if os.environ.get(name):
            folders += [Path(os.environ[name]) / "Programs" / "Ollama", Path(os.environ[name]) / "Ollama"]
    for place in folders:
        for name in ("ollama app.exe", "ollama.exe"):
            if (place / name).is_file():
                return place / name
    return None


def server_env() -> dict[str, str]:
    """The environment for an Ollama this app starts: the app's, with OLLAMA_HOST set to the address
    the app asks Ollama on (LOCAL_BASE_URL), never to a Clicky address."""
    env = {name: value for name, value in os.environ.items() if name.upper() != "OLLAMA_HOST"}
    address = urllib.parse.urlsplit(config.local_url())
    host = address.hostname or "127.0.0.1"
    env["OLLAMA_HOST"] = f"{f'[{host}]' if ':' in host else host}:{address.port or 11434}"
    return env


def ensure_running() -> None:
    """Start the installed Ollama if it does not answer and LOCAL_BASE_URL is this computer, and wait for it.
    Does nothing on macOS and Linux (Ollama runs as a service there) or when Ollama is not installed."""
    with _lock:
        if sys.platform != "win32" or answers():
            return
        if urllib.parse.urlsplit(config.local_url()).hostname not in LOCAL_HOSTS:
            return  # Ollama on another computer: not this app's to start
        found = program()
        if found is None:
            return  # not installed: Settings and the Setup guide say how to install it
        command = [str(found)] if found.name == "ollama app.exe" else [str(found), "serve"]
        try:
            subprocess.Popen(
                command,
                env=server_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: outlives the app
            )
        except OSError:
            return
        deadline = time.monotonic() + WAIT_SECONDS
        while time.monotonic() < deadline and not answers():
            time.sleep(0.5)
