"""Shared setup for the end-to-end tests (Playwright + Chromium).

Each test FILE gets its own copy of the app on a free port with an empty, temporary data folder,
so files do not see each other's progress. Every request that does not go to the app is blocked,
to prove the app works offline. A test fails if the page throws a JavaScript error."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory, request):
    """The app with an empty data folder. A test file can change its settings with
    @pytest.mark.parametrize("server", [{...settings...}], indirect=True)."""
    data_dir = tmp_path_factory.mktemp("data")
    port = _free_port()
    env = {
        **os.environ,
        "FDE_DATA_DIR": str(data_dir),
        "ANTHROPIC_API_KEY": "",
        "AI_BACKEND": "api",
        "CLICKY_AUTOSTART": "off",
        # No real Ollama for the tests, also on a computer where one is running: nothing listens on port 9.
        "LOCAL_BASE_URL": "http://127.0.0.1:9",
        "LOCAL_MODEL": "",
        "FDE_ENV_FILE": str(data_dir / "test.env"),
        "FDE_PROFILE_FILE": str(data_dir / "profile.md"),
    }
    for name in ("AI_BACKEND_TUTOR", "AI_BACKEND_GRADING", "AI_BACKEND_MOCK", "AI_BACKEND_GENERATE", "ANTHROPIC_BASE_URL"):
        env[name] = ""  # your own .env must not change what the tests see
    env.update(getattr(request, "param", None) or {})
    # Log to a file, not a pipe: nobody reads a pipe while the tests run, and once its
    # buffer fills (quickly on Windows) uvicorn blocks on its next access-log line.
    log_path = data_dir / "server.log"
    log = log_path.open("wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(f"{url}/api/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        log.close()
        pytest.fail("server did not start: " + log_path.read_text(errors="replace"))
    yield {"url": url, "data": data_dir, "log": log_path, "env": getattr(request, "param", None) or {}}
    proc.terminate()
    proc.wait(timeout=10)
    log.close()


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        try:
            b = p.chromium.launch(args=["--no-sandbox"])
        except Exception:
            if not chrome:
                pytest.skip("No Chromium: run `python -m playwright install chromium`")
            b = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.set_default_timeout(60000)  # Pyodide can take a while to start on a busy CI machine
    blocked: list[str] = []

    def guard(route):
        if route.request.url.startswith(server["url"]):
            return route.continue_()
        blocked.append(route.request.url)
        return route.abort()

    context.route("**/*", guard)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(server["url"] + "/#/")
    pg.wait_for_selector(".track-card")
    yield pg
    assert not errors, f"JavaScript errors: {errors}"
    assert not blocked, f"The app tried to load from the internet: {blocked}"
    context.close()


def _edit_progress(server, change):
    """Change data/progress.json as if time had passed (the server reads the file on every request)."""
    path = server["data"] / "progress.json"
    progress = json.loads(path.read_text())
    change(progress)
    path.write_text(json.dumps(progress))


def _wait_progress(server, ready):
    """The progress file, once ready(progress) is true. The page shows a result first and saves
    after it, in one or two requests, so a test must not read the file at once."""
    path = server["data"] / "progress.json"
    for _ in range(100):
        progress = json.loads(path.read_text()) if path.exists() else {}
        try:
            if ready(progress):
                return progress
        except KeyError:
            pass
        time.sleep(0.1)
    raise AssertionError("progress.json did not reach the expected state")


@pytest.fixture
def edit_progress(server):
    """edit_progress(change): change the saved progress file, as if time had passed."""
    return lambda change: _edit_progress(server, change)


@pytest.fixture
def wait_progress(server):
    """wait_progress(ready): the saved progress, once ready(progress) is true (the page saves after it shows a result)."""
    return lambda ready: _wait_progress(server, ready)
