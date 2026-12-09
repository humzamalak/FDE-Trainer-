"""The app starts Ollama for the learner, on Ollama's own address, and keeps Clicky's settings clean."""

from pathlib import Path

from fastapi.testclient import TestClient

from server import app as app_module
from server import clicky, ollama

REAL_PROGRAM = ollama.program  # conftest replaces it in every test, so no test finds your real Ollama


def test_ollama_the_app_starts_listens_on_ollamas_address_not_the_apps(monkeypatch):
    """The bug: Clicky's OLLAMA_HOST (this app's /clicky address) reached the Ollama server, which then
    tried to listen on the app's port, crashed in a loop, and Clicky said Ollama was not installed."""
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")
    assert ollama.server_env()["OLLAMA_HOST"] == "127.0.0.1:11434"
    monkeypatch.setenv("LOCAL_BASE_URL", "http://localhost:11500")
    assert ollama.server_env()["OLLAMA_HOST"] == "localhost:11500"
    monkeypatch.setenv("LOCAL_BASE_URL", "http://[::1]:11434")
    assert ollama.server_env()["OLLAMA_HOST"] == "[::1]:11434"


def _installed(monkeypatch, tmp_path):
    """A fake installed Ollama in a temporary LOCALAPPDATA; returns the list of programs started."""
    monkeypatch.setattr(ollama.sys, "platform", "win32")
    monkeypatch.setattr(ollama.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("PROGRAMFILES", raising=False)
    (tmp_path / "Programs" / "Ollama").mkdir(parents=True)
    (tmp_path / "Programs" / "Ollama" / "ollama app.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(ollama, "program", REAL_PROGRAM)
    monkeypatch.setattr(ollama.time, "sleep", lambda seconds: None)
    started = []
    monkeypatch.setattr(ollama.subprocess, "Popen", lambda command, **kw: started.append((command, kw["env"])))
    return started


def test_ensure_running_starts_the_installed_ollama_once_and_waits(tmp_path, monkeypatch):
    started = _installed(monkeypatch, tmp_path)
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")
    answers = iter([False, False, True])
    monkeypatch.setattr(ollama, "answers", lambda timeout=2: next(answers))
    ollama.ensure_running()
    assert len(started) == 1 and Path(started[0][0][0]).name == "ollama app.exe"
    assert started[0][1]["OLLAMA_HOST"] == "127.0.0.1:11434"


def test_ensure_running_leaves_alone_what_is_not_its_to_start(tmp_path, monkeypatch):
    started = _installed(monkeypatch, tmp_path)
    monkeypatch.setattr(ollama, "answers", lambda timeout=2: True)
    ollama.ensure_running()  # already answering
    monkeypatch.setattr(ollama, "answers", lambda timeout=2: False)
    monkeypatch.setenv("LOCAL_BASE_URL", "http://gpu-box:11434")
    ollama.ensure_running()  # Ollama on another computer
    monkeypatch.setenv("LOCAL_BASE_URL", "http://127.0.0.1:11434")
    monkeypatch.setattr(ollama.sys, "platform", "darwin")
    ollama.ensure_running()  # a service on macOS and Linux
    assert started == []


def test_startup_starts_ollama_when_the_local_model_is_in_use(monkeypatch):
    calls = []
    monkeypatch.setattr(ollama, "ensure_running", lambda: calls.append("ollama"))
    with TestClient(app_module.app):
        pass  # no local model: nothing to start
    monkeypatch.setenv("AI_BACKEND_TUTOR", "local")
    with TestClient(app_module.app):
        pass
    for _ in range(50):  # it runs in a background thread
        if calls:
            break
        __import__("time").sleep(0.02)
    assert calls == ["ollama"]


def test_clickys_settings_lose_the_apps_address_when_the_app_is_not_there(tmp_path):
    """Left in .env.local, a Clicky started on its own asked a closed port and said Ollama was missing."""
    (tmp_path / ".env.local").write_text(
        "ELEVENLABS_API_KEY=keep\nOLLAMA_HOST=http://127.0.0.1:8765/clicky\nOLLAMA_TEXT_MODEL=tiny\n", encoding="utf-8"
    )
    clicky.forget_settings(tmp_path)
    assert (tmp_path / ".env.local").read_text(encoding="utf-8") == "ELEVENLABS_API_KEY=keep\nOLLAMA_TEXT_MODEL=tiny\n"
    (tmp_path / ".env.local").write_text("OLLAMA_HOST=http://localhost:11434\n", encoding="utf-8")
    clicky.forget_settings(tmp_path)  # the learner's own address stays
    assert "OLLAMA_HOST=http://localhost:11434" in (tmp_path / ".env.local").read_text(encoding="utf-8")
    clicky.forget_settings(tmp_path / "missing")  # no file: nothing to do


def test_clicky_can_download_its_model_through_the_app(monkeypatch):
    """On its first run Clicky downloads its model (POST /api/pull), through the app."""
    seen = []

    def forward(path, method, data):
        seen.append(path)
        return 200, "application/json", iter([b"{}"])

    monkeypatch.setattr(clicky, "forward", forward)
    monkeypatch.setenv("LOCAL_MODEL", "tiny")
    client = TestClient(app_module.app)
    assert client.post("/clicky/api/pull", json={"name": "tiny"}).status_code == 200
    assert client.post("/clicky/api/pull", json={"model": "huge:70b"}).status_code == 403  # only the app's own model
    assert client.get("/clicky/api/pull").status_code == 403
    assert seen == ["pull"]
