"""Clicky, the desktop buddy: its questions pass through the app and get the tutor's rules and the lesson."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from server import app as app_module
from server import clicky, config

LESSON = {"title": "Loops", "raw": "# Loops\n\nA loop repeats work.\n\n## While\n\nBeware of the infinite zebra.\n"}
CLICKY_PROMPT = (
    'You are Clicky, a VISUAL AI tutor running on Windows.\n\nTODAY\'S DATE: Monday.\nACTIVE WINDOW: "{title}"\n\n'
    "STYLE: warm.\n\nCOORDINATE SYSTEM (applies to every tag below): coordinates are NORMALIZED"
)


def chat(title: str, question: str = "Why does my while loop never stop?", **options) -> dict:
    return {
        "model": "tiny",
        "messages": [
            {"role": "system", "content": CLICKY_PROMPT.format(title=title)},
            {"role": "user", "content": question, "images": ["aGVsbG8="]},
        ],
        "stream": True,
        "options": {"num_ctx": 8192, "num_predict": 1024, **options},
    }


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch):
    monkeypatch.setattr(clicky, "_study", {"lesson_id": None, "context": "", "at": 0.0})
    monkeypatch.setattr(clicky, "_seen", {"at": 0.0, "tutored": 0.0})


def lookup(lesson_id):
    return LESSON if lesson_id == "loops" else None


def test_question_about_the_app_gets_rules_lesson_and_code():
    clicky.note_study("loops", "Exercise: Count down\n\nMy code:\nwhile True:\n    pass")
    body = chat("FDE Trainer - Google Chrome")
    assert clicky.enrich(body, lookup) is True
    system = body["messages"][0]["content"]
    assert clicky.MARK in system and "smallest useful hint" in system
    assert "The open lesson is 'Loops'" in system and "infinite zebra" in system
    assert "while True:" in system
    # Clicky's own pointing rules stay last, and nothing else in the request changes.
    assert system.index(clicky.MARK) < system.index("COORDINATE SYSTEM")
    assert system.startswith("You are Clicky")
    assert body["messages"][1] == chat("x")["messages"][1]
    assert clicky.enrich(body, lookup) is False  # not added twice


def test_other_windows_and_other_requests_are_left_alone():
    clicky.note_study("loops", "my code")
    for body in (
        chat("Premiere Pro"),  # another program in front: plain Clicky
        {"model": "tiny", "messages": [{"role": "user", "content": "Which grid cell has the button?"}]},  # the pointing helper
        {"model": "tiny", "messages": []},
        {"model": "tiny"},
    ):
        before = json.dumps(body)
        assert clicky.enrich(body, lookup) is False
        assert json.dumps(body) == before


def test_typed_in_clickys_own_panel_counts_only_right_after_study():
    assert clicky.enrich(chat("Clicky - AI Companion"), lookup) is False  # nothing studied
    clicky.note_study("loops", "")
    assert clicky.enrich(chat("Clicky - AI Companion"), lookup) is True
    clicky._study["at"] = time.time() - clicky.STUDY_FRESH_SECONDS - 1
    assert clicky.enrich(chat("Clicky - AI Companion"), lookup) is False


def test_old_study_is_not_sent_but_the_rules_are():
    clicky.note_study("loops", "old code")
    clicky._study["at"] = time.time() - clicky.STUDY_FRESH_SECONDS - 1
    body = chat("FDE Trainer - Microsoft Edge")
    assert clicky.enrich(body, lookup) is True
    system = body["messages"][0]["content"]
    assert clicky.MARK in system and "old code" not in system and "infinite zebra" not in system


def test_the_added_text_fits_the_models_window():
    long_lesson = {
        "title": "Long",
        "raw": "# Long\n\nIntro.\n\n"
        + "".join(f"## Part {i}\n\n" + "filler words here. " * 150 + "\n\n" for i in range(12))
        + "## Zebra\n\nThe zebra fact.\n",
    }
    clicky.note_study("long", "my code\n" * 500)
    for window in (4096, 8192):
        body = chat("FDE Trainer", "Tell me the zebra fact.", num_ctx=window)
        before = len(body["messages"][0]["content"])
        assert clicky.enrich(body, lambda _id, lesson=long_lesson: lesson) is True
        system = body["messages"][0]["content"]
        room = (window - 1024 - clicky.IMAGE_TOKENS) * 3
        assert len(system) + len(body["messages"][1]["content"]) <= room, window
        assert len(system) > before
    assert "The zebra fact." in system  # with 8192: the section that matches the question, not the first ones


def test_bridge_route_passes_requests_on_and_refuses_web_pages(monkeypatch):
    sent = {}

    def fake_forward(path, method, data):
        sent.update(path=path, method=method, data=data)
        return 200, "application/x-ndjson", iter([b'{"message": {"content": "hi"}, "done": true}\n'])

    monkeypatch.setattr(clicky, "forward", fake_forward)
    monkeypatch.setattr(app_module.CONTENT, "lesson", lookup)
    client = TestClient(app_module.app)
    token = {"X-FDE-Token": config.API_TOKEN}

    assert (
        client.post("/api/clicky/study", json={"lesson_id": "loops", "context": "x = 1"}).status_code == 403
    )  # the page's token is needed
    assert client.post("/api/clicky/study", json={"lesson_id": "loops", "context": "x = 1"}, headers=token).json() == {"ok": True}

    reply = client.post("/clicky/api/chat", json=chat("FDE Trainer - Google Chrome"))  # Clicky has no token
    assert reply.status_code == 200 and '"hi"' in reply.text
    forwarded = json.loads(sent["data"])
    assert clicky.MARK in forwarded["messages"][0]["content"] and "x = 1" in forwarded["messages"][0]["content"]
    assert forwarded["messages"][1]["images"] == ["aGVsbG8="]  # the screenshot is passed on untouched

    assert client.get("/clicky/api/tags").status_code == 200 and sent["path"] == "tags" and sent["data"] is None
    assert client.post("/clicky/api/pull", json={"model": "x"}).status_code == 403  # the app does not download models for anyone
    assert (
        client.post("/clicky/api/chat", json=chat("FDE Trainer"), headers={"Origin": "https://evil.example"}).status_code == 403
    )

    status = client.get("/api/clicky", headers=token).json()
    assert status["connected"] is True and status["tutored"] is True and status["running"] is False


def test_settings_file_keeps_other_lines(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL", "gemma4:12b")
    monkeypatch.setenv("LOCAL_CONTEXT", "8192")
    (tmp_path / ".env.local").write_text("ELEVENLABS_API_KEY=keep\nOLLAMA_HOST=http://old\n", encoding="utf-8")
    clicky.write_settings(tmp_path, clicky.settings(8765))
    lines = (tmp_path / ".env.local").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "ELEVENLABS_API_KEY=keep"
    assert "OLLAMA_HOST=http://127.0.0.1:8765/clicky" in lines and "OLLAMA_HOST=http://old" not in lines
    assert "OLLAMA_VISION_MODEL=gemma4:12b" in lines and "OLLAMA_NUM_CTX=8192" in lines


def test_problem_says_what_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(clicky.sys, "platform", "win32")
    monkeypatch.setenv("CLICKY_PATH", str(tmp_path))
    monkeypatch.setenv("LOCAL_MODEL", "tiny")
    assert "not installed" in clicky.problem()
    (tmp_path / "main.py").write_text("", encoding="utf-8")
    assert "packages are not installed" in clicky.problem()
    scripts = tmp_path / ".venv" / "Scripts"
    scripts.mkdir(parents=True)
    (scripts / "python.exe").write_text("", encoding="utf-8")
    assert clicky.problem() is None
    monkeypatch.setenv("LOCAL_MODEL", "")
    assert "LOCAL_MODEL" in clicky.problem()
    monkeypatch.setattr(clicky.sys, "platform", "darwin")
    assert "Windows program" in clicky.problem()
    assert clicky.start(8765) == clicky.problem()  # it does not try to start


def test_clicky_does_not_get_the_apps_keys(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("LOCAL_MODEL", "tiny")
    env = clicky.child_env(8765)
    assert not [name for name in env if "KEY" in name.upper() or "TOKEN" in name.upper()]
    assert env["OLLAMA_HOST"] == "http://127.0.0.1:8765/clicky" and env["OLLAMA_VISION_MODEL"] == "tiny"
    assert "PATH" in {name.upper() for name in env}  # the rest of the environment stays


def test_bridge_refuses_every_browser_request_and_survives_odd_options(monkeypatch):
    monkeypatch.setattr(clicky, "forward", lambda path, method, data: (200, "application/json", iter([b"{}"])))
    client = TestClient(app_module.app)
    assert (
        client.get("/clicky/api/tags", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
    )  # an <img> or no-cors fetch
    assert client.get("/clicky/api/tags").status_code == 200
    clicky.note_study("loops", "")
    body = chat("FDE Trainer", num_ctx="big", num_predict=None)
    assert clicky.enrich(body, lookup) is True  # falls back to the app's own window size


def test_ollama_the_app_starts_listens_on_ollamas_address_not_the_apps(monkeypatch):
    """The bug: Clicky's OLLAMA_HOST (this app's /clicky address) reached the Ollama server, which then
    tried to listen on the app's port and kept crashing, and Clicky said Ollama was not installed."""
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")
    monkeypatch.delenv("LOCAL_BASE_URL", raising=False)
    assert clicky.ollama_env()["OLLAMA_HOST"] == "127.0.0.1:11434"
    monkeypatch.setenv("LOCAL_BASE_URL", "http://localhost:11500")
    assert clicky.ollama_env()["OLLAMA_HOST"] == "localhost:11500"
    monkeypatch.setenv("LOCAL_BASE_URL", "http://[::1]:11434")
    assert clicky.ollama_env()["OLLAMA_HOST"] == "[::1]:11434"


def test_ensure_ollama_starts_the_installed_ollama_once_and_waits(tmp_path, monkeypatch):
    monkeypatch.setattr(clicky.sys, "platform", "win32")
    monkeypatch.delenv("LOCAL_BASE_URL", raising=False)
    monkeypatch.setenv("OLLAMA_HOST", "http://127.0.0.1:8765/clicky")
    monkeypatch.setattr(clicky.shutil, "which", lambda name: None)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    (tmp_path / "Programs" / "Ollama").mkdir(parents=True)
    (tmp_path / "Programs" / "Ollama" / "ollama app.exe").write_text("", encoding="utf-8")
    started = []
    answers = iter([False, False, True])
    monkeypatch.setattr(clicky, "ollama_answers", lambda timeout=2: next(answers))
    monkeypatch.setattr(clicky.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(clicky.subprocess, "Popen", lambda command, **kw: started.append((command, kw["env"])))
    clicky.ensure_ollama()
    assert len(started) == 1 and started[0][0][0].endswith("ollama app.exe")
    assert started[0][1]["OLLAMA_HOST"] == "127.0.0.1:11434"

    started.clear()
    monkeypatch.setattr(clicky, "ollama_answers", lambda timeout=2: True)
    clicky.ensure_ollama()  # already answering: nothing started
    monkeypatch.setattr(clicky, "ollama_answers", lambda timeout=2: False)
    monkeypatch.setenv("LOCAL_BASE_URL", "http://gpu-box:11434")
    clicky.ensure_ollama()  # Ollama on another computer: not the app's to start
    assert started == []
