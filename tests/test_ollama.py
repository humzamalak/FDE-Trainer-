"""The app keeps Ollama running at LOCAL_BASE_URL, so Clicky never starts an Ollama with the app's address."""

import json
from pathlib import Path

import pytest

from server import clicky, ollama


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """Ollama is installed (a fake file), autostart is on, and nothing is really started."""
    monkeypatch.setenv("OLLAMA_AUTOSTART", "on")
    monkeypatch.delenv("LOCAL_BASE_URL", raising=False)
    exe = tmp_path / "ollama.exe"
    exe.write_text("", encoding="utf-8")
    state = {"up": False, "launched": [], "up_after_launch": True}

    def launch(cmd, env):
        state["launched"].append((cmd, env))
        if state["up_after_launch"]:
            state["up"] = True

    monkeypatch.setattr(ollama, "binary", lambda: exe)
    monkeypatch.setattr(ollama, "is_up", lambda timeout=2: state["up"])
    monkeypatch.setattr(ollama, "_launch", launch)
    monkeypatch.setattr(ollama, "_last_start", 0.0)
    monkeypatch.setattr(ollama.time, "sleep", lambda s: None)
    return state


def test_ollama_gets_its_own_address_not_clickys(monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")  # what Clicky's children inherit
    env = ollama.clean_env("127.0.0.1", 11434)
    assert env["OLLAMA_HOST"] == "127.0.0.1:11434"
    assert "PATH" in {name.upper() for name in env}
    assert ollama.clean_env("::1", 11434)["OLLAMA_HOST"] == "[::1]:11434"


def test_start_does_nothing_when_ollama_answers(fake):
    fake["up"] = True
    assert ollama.start(wait=5) is None and fake["launched"] == []


def test_start_launches_an_installed_ollama_with_a_clean_address(fake, monkeypatch):
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")
    assert ollama.start(wait=5) is None
    [(cmd, env)] = fake["launched"]
    assert env["OLLAMA_HOST"] == "127.0.0.1:11434"


def test_start_is_not_repeated_within_a_short_time(fake):
    fake["up_after_launch"] = False
    assert ollama.start() == ollama.STARTING  # the Settings page does not wait
    assert ollama.start() == ollama.STARTING
    assert len(fake["launched"]) == 1


def test_start_says_what_to_do(fake, monkeypatch):
    monkeypatch.setenv("OLLAMA_AUTOSTART", "off")
    assert ollama.start() == ollama.NOT_RUNNING and fake["launched"] == []
    monkeypatch.setenv("OLLAMA_AUTOSTART", "on")
    monkeypatch.setenv("LOCAL_BASE_URL", "http://192.168.1.20:11434")  # Ollama on another computer
    assert "192.168.1.20" in ollama.start() and fake["launched"] == []
    monkeypatch.delenv("LOCAL_BASE_URL")
    monkeypatch.setattr(ollama, "binary", lambda: None)
    assert "not installed" in ollama.start() and fake["launched"] == []


def test_windows_starts_the_tray_program_unless_it_is_already_open(monkeypatch, tmp_path):
    monkeypatch.setattr(ollama.sys, "platform", "win32")
    exe = tmp_path / "ollama.exe"
    (tmp_path / "ollama app.exe").write_text("", encoding="utf-8")
    monkeypatch.setattr(ollama, "_tray_app_running", lambda: False)
    assert ollama.command(exe) == [str(tmp_path / "ollama app.exe")]
    # Open but the server does not answer: the tray program may have a wrong address. Start the server itself.
    monkeypatch.setattr(ollama, "_tray_app_running", lambda: True)
    assert ollama.command(exe) == [str(exe), "serve"]
    monkeypatch.setattr(ollama.sys, "platform", "darwin")
    assert ollama.command(Path("/x/ollama")) == [str(Path("/x/ollama")), "serve"]


def down(path, method, data, timeout=600):
    raise clicky.OllamaDown("refused")


class Inline:
    """A Thread that runs its target at once, so a test sees what it did."""

    def __init__(self, target, kwargs=None, daemon=None):
        self.target, self.kwargs = target, kwargs or {}

    def start(self):
        self.target(**self.kwargs)


def test_bridge_never_tells_clicky_that_ollama_is_missing(fake, monkeypatch):
    """Clicky starts its own Ollama (with the wrong address) when /api/tags fails. So the app starts Ollama,
    and while it starts, says that the app's model is there."""
    monkeypatch.setenv("LOCAL_MODEL", "gemma4:12b")
    fake["up_after_launch"] = False
    monkeypatch.setattr(clicky, "forward", down)
    monkeypatch.setattr(clicky.threading, "Thread", Inline)
    status, _, pieces = clicky.handle("tags", "GET", b"", lambda _: None)
    assert status == 200 and json.loads(b"".join(pieces))["models"][0]["name"] == "gemma4:12b"
    assert len(fake["launched"]) == 1


def test_bridge_starts_ollama_and_asks_again(fake, monkeypatch):
    calls = []

    def forward(path, method, data, timeout=600):
        calls.append(path)
        if not fake["up"]:
            raise clicky.OllamaDown("refused")
        return 200, "application/x-ndjson", iter([b'{"done": true}\n'])

    monkeypatch.setattr(clicky, "forward", forward)
    status, _, _ = clicky.handle("chat", "POST", b'{"messages": []}', lambda _: None)
    assert status == 200 and calls == ["chat", "chat"] and len(fake["launched"]) == 1


def test_bridge_reports_when_ollama_cannot_start(fake, monkeypatch):
    monkeypatch.setattr(ollama, "binary", lambda: None)
    monkeypatch.setattr(clicky, "forward", down)
    status, _, pieces = clicky.handle("chat", "POST", b"{}", lambda _: None)
    assert status == 502 and "not installed" in b"".join(pieces).decode()


def test_clicky_is_not_started_without_a_running_ollama(fake, monkeypatch, tmp_path):
    monkeypatch.setattr(clicky, "problem", lambda: None)
    monkeypatch.setattr(clicky, "folder", lambda: tmp_path)
    monkeypatch.setattr(clicky, "_python", lambda path: tmp_path / "python.exe")
    monkeypatch.setattr(ollama, "binary", lambda: None)
    started = []
    monkeypatch.setattr(clicky.subprocess, "Popen", lambda *a, **k: started.append(a))
    assert "not installed" in clicky.start(8765) and started == []


def test_bridge_downloads_only_the_apps_own_model(monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL", "gemma4:12b")
    monkeypatch.setattr(clicky, "forward", lambda path, method, data, timeout=600: (200, "application/json", iter([b"{}"])))
    assert clicky.handle("pull", "POST", b'{"model": "gemma4:12b"}', lambda _: None)[0] == 200
    assert clicky.handle("pull", "POST", b'{"model": "other:70b"}', lambda _: None)[0] == 403
    assert clicky.handle("pull", "POST", b"not json", lambda _: None)[0] == 403


def test_stopping_clicky_takes_the_apps_address_out_of_its_settings(tmp_path):
    target = tmp_path / ".env.local"
    target.write_text("OLLAMA_HOST=http://127.0.0.1:8765/clicky\nOLLAMA_TEXT_MODEL=gemma4:12b\n", encoding="utf-8")
    clicky.forget_settings(tmp_path)
    assert target.read_text(encoding="utf-8") == "OLLAMA_TEXT_MODEL=gemma4:12b\n"
    target.write_text("OLLAMA_HOST=http://localhost:11434\n", encoding="utf-8")  # the user's own: kept
    clicky.forget_settings(tmp_path)
    assert "11434" in target.read_text(encoding="utf-8")


def test_settings_page_does_not_ask_a_stopped_ollama_twice(fake, monkeypatch):
    """On Windows a closed port takes 2 s to refuse: the Settings page must not wait for it again."""
    asked = []
    monkeypatch.setattr(ollama, "is_up", lambda timeout=2: asked.append(1) or False)
    fake["up_after_launch"] = False
    assert ollama.start(known_down=True) == ollama.STARTING and asked == []
