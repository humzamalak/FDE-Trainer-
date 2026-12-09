"""Keep the local model's server (Ollama) running, at the address in LOCAL_BASE_URL.

Why the app starts Ollama itself: Clicky (server/clicky.py) gets the app's own address as its
OLLAMA_HOST, so that its questions pass through the app. When Clicky finds no Ollama, it starts
Ollama itself, and Ollama inherits that OLLAMA_HOST. Ollama's server reads OLLAMA_HOST as the
address to LISTEN on, so it tries the app's port (8765), cannot get it, and stops, again and again.
Then nothing answers on 11434 and both the app and Clicky say that Ollama is missing.

So the app makes sure Ollama runs before Clicky needs it, and it starts Ollama with a clean
environment: OLLAMA_HOST is set to the address in LOCAL_BASE_URL, never to Clicky's.
"""

from __future__ import annotations

import json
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

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
NOT_RUNNING = "Ollama is not running. Start it, then reload this page."
STARTING = "Ollama is starting. Reload this page in a few seconds."
RETRY_SECONDS = 30  # do not start Ollama more often than this (for example while it installs an update)

_lock = threading.Lock()
_last_start = 0.0


def is_up(timeout: float = 2) -> bool:
    """True when Ollama answers at LOCAL_BASE_URL."""
    try:
        with urllib.request.urlopen(config.local_url().rstrip("/") + "/api/tags", timeout=timeout) as response:
            return response.status == 200
    except (OSError, ValueError):
        return False


def has_model(name: str) -> bool:
    """True when Ollama answers and has the model `name` (exactly, or as name:latest)."""
    try:
        with urllib.request.urlopen(config.local_url().rstrip("/") + "/api/tags", timeout=3) as response:
            names = {str(m.get("name", "")) for m in json.loads(response.read()).get("models") or []}
    except (OSError, ValueError, AttributeError):
        return False
    return name in names or f"{name}:latest" in names


def _address() -> tuple[str, int] | None:
    """(host, port) of LOCAL_BASE_URL when it is this computer; None for another computer."""
    parts = urllib.parse.urlsplit(config.local_url())
    if parts.hostname not in LOCAL_HOSTS:
        return None
    try:
        return parts.hostname, parts.port or 11434
    except ValueError:  # a port that is not a number
        return None


def binary() -> Path | None:
    """Where ollama is installed: the PATH first, then the places its installers use.
    (Ollama's Windows installer does not always add itself to the PATH of programs that already run.)"""
    found = shutil.which("ollama")
    if found:
        return Path(found)
    places: list[Path] = []
    if sys.platform == "win32":
        for name in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMW6432"):
            if os.environ.get(name):
                base = Path(os.environ[name])
                places += [base / "Programs" / "Ollama" / "ollama.exe", base / "Ollama" / "ollama.exe"]
    elif sys.platform == "darwin":
        places.append(Path("/Applications/Ollama.app/Contents/Resources/ollama"))
    else:
        places += [Path("/usr/local/bin/ollama"), Path("/usr/bin/ollama")]
    return next((path for path in places if path.is_file()), None)


def clean_env(host: str, port: int) -> dict[str, str]:
    """The environment for Ollama: this app's, with OLLAMA_HOST set to the address the app asks."""
    env = {name: value for name, value in os.environ.items() if name.upper() != "OLLAMA_HOST"}
    env["OLLAMA_HOST"] = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    return env


def _tray_app_running() -> bool:
    """Windows: is Ollama's tray program open? (It starts the server and restarts it when it stops.)"""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq ollama app.exe", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            check=False,
            timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "ollama app.exe" in out.lower()


def command(exe: Path) -> list[str]:
    """How to start Ollama. On Windows the tray program, if it is not open yet: it keeps the server
    running and installs Ollama's updates. If it is open but the server does not answer, it may run
    with a wrong address (see the top of this file), so start the server itself."""
    if sys.platform == "win32":
        tray = exe.with_name("ollama app.exe")
        if tray.is_file() and not _tray_app_running():
            return [str(tray)]
    return [str(exe), "serve"]


def _launch(cmd: list[str], env: dict[str, str]) -> None:
    """Start Ollama on its own: it keeps running when the app closes, and shows no console window."""
    options: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if sys.platform == "win32":
        options["creationflags"] = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen(cmd, env=env, close_fds=True, **options)


def start(wait: float = 0) -> str | None:
    """Make sure Ollama runs. Starts it if it is installed and does not answer, then waits up to
    `wait` seconds for it. Returns None when Ollama answers; otherwise one sentence that says what
    to do (STARTING when it may only need a few more seconds)."""
    global _last_start
    if is_up():
        return None
    if not config.ollama_autostart():
        return NOT_RUNNING
    address = _address()
    if address is None:
        return f"Ollama does not answer at {config.local_url()}. Start it on that computer."
    exe = binary()
    if exe is None:
        return "Ollama is not installed. Install it from ollama.com, then reload this page."
    with _lock:
        if time.monotonic() - _last_start > RETRY_SECONDS or _last_start == 0.0:
            _last_start = time.monotonic()
            try:
                _launch(command(exe), clean_env(*address))
            except OSError as exc:
                return f"Ollama did not start ({exc}). Start it from the Start menu, then reload this page."
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline:
        if is_up(timeout=1):
            return None
        time.sleep(0.5)
    if time.monotonic() - _last_start < max(wait, 0) + 15:
        return STARTING
    return "Ollama is installed but does not answer. Quit Ollama (tray icon), start it again, then reload this page."
