"""The backend router (server/llm.py): which backend a feature uses, the local model through a
fake Ollama server, and Claude Code through a fake program. No model and no login is needed."""

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from server import config, llm
from server.generate import generate_exercise

GOOD_EXERCISE = {
    "title": "Add two numbers",
    "prompt": "Write `add(a, b)`.",
    "starter": "def add(a, b):\n    pass",
    "tests": "assert add(1, 2) == 3",
    "solution": "def add(a, b):\n    return a + b",
    "hint": "Use +.",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch, tmp_path):
    for name in ("AI_BACKEND", *(f"AI_BACKEND_{f.upper()}" for f in llm.FEATURES), "LOCAL_MODEL", "LOCAL_THINK"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)  # usage.json goes to a temporary folder
    llm._capabilities.clear()


def test_backend_choice_per_feature(monkeypatch):
    assert llm.backend_for("tutor") == "api"  # the default
    monkeypatch.setenv("AI_BACKEND", "local")
    monkeypatch.setenv("AI_BACKEND_GRADING", "claude-code")
    monkeypatch.setenv("AI_BACKEND_MOCK", "nonsense")  # ignored
    assert [llm.backend_for(f) for f in ("tutor", "grading", "mock", "generate")] == ["local", "claude-code", "local", "local"]
    assert [llm.feature_of(m) for m in ("tutor", "review", "coding-interviewer")] == ["tutor", "grading", "mock"]


def test_status_says_what_to_do(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("AI_BACKEND_TUTOR", "local")
    status = llm.status()
    assert "local model" in status["features"]["tutor"]["problem"]
    assert "API key in Settings" in status["features"]["grading"]["problem"]
    monkeypatch.setenv("LOCAL_MODEL", "tiny:1b")
    assert llm.ready("tutor") and not llm.ready("grading")
    text = "".join(llm.stream_chat("grading", "x", [{"type": "text", "text": "s"}], [{"role": "user", "content": "q"}]))
    assert text.startswith("**No API key found.**")


# ---------- local model: a fake Ollama ----------


class FakeOllama(BaseHTTPRequestHandler):
    requests: list = []
    capabilities: list = ["completion"]
    exercise: dict = GOOD_EXERCISE

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.requests.append((self.path, body))
        if self.path == "/api/show":
            payload = json.dumps({"capabilities": FakeOllama.capabilities})
        elif body.get("model") == "missing:1b":
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'{"error":"model not found"}')
            return
        elif body.get("stream"):
            chunks = [
                {"message": {"content": "Use a "}},
                {"message": {"content": "loop."}},
                {"done": True, "done_reason": "stop"},
            ]
            payload = "\n".join(json.dumps(c) for c in chunks) + "\n"
        else:
            payload = json.dumps({"message": {"content": json.dumps(FakeOllama.exercise)}, "done": True})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(payload.encode())


@pytest.fixture
def ollama(monkeypatch):
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    FakeOllama.requests, FakeOllama.capabilities, FakeOllama.exercise = [], ["completion"], GOOD_EXERCISE
    monkeypatch.setenv("LOCAL_BASE_URL", f"http://127.0.0.1:{server.server_address[1]}")
    monkeypatch.setenv("LOCAL_MODEL", "tiny:1b")
    monkeypatch.setenv("AI_BACKEND", "local")
    yield FakeOllama
    server.shutdown()


def test_local_stream(ollama):
    system = [{"type": "text", "text": "Be brief.", "cache_control": {"type": "ephemeral"}}, {"type": "text", "text": "Code: x"}]
    text = "".join(llm.stream_chat("tutor", "tutor:tutor", system, [{"role": "user", "content": "How?"}]))
    assert text == "Use a loop."
    path, body = ollama.requests[-1]
    assert path == "/api/chat" and body["model"] == "tiny:1b" and body["stream"] is True
    assert body["messages"][0] == {"role": "system", "content": "Be brief.\n\nCode: x"}  # blocks become one text
    assert body["options"]["num_ctx"] == config.local_context()
    assert "think" not in body  # this model cannot think, so the option is not sent


def test_local_thinking_is_off_unless_asked(ollama, monkeypatch):
    ollama.capabilities = ["completion", "thinking"]
    "".join(llm.stream_chat("tutor", "t", [{"type": "text", "text": "s"}], [{"role": "user", "content": "q"}]))
    assert ollama.requests[-1][1]["think"] is False
    monkeypatch.setenv("LOCAL_THINK", "on")
    "".join(llm.stream_chat("tutor", "t", [{"type": "text", "text": "s"}], [{"role": "user", "content": "q"}]))
    assert ollama.requests[-1][1]["think"] is True


def test_local_errors_are_clear(ollama, monkeypatch):
    monkeypatch.setenv("LOCAL_MODEL", "missing:1b")
    text = "".join(llm.stream_chat("tutor", "t", [{"type": "text", "text": "s"}], [{"role": "user", "content": "q"}]))
    assert "**Local model error:**" in text and "ollama pull missing:1b" in text
    monkeypatch.setenv("LOCAL_BASE_URL", "http://127.0.0.1:9")  # nothing listens here
    text = "".join(llm.stream_chat("tutor", "t", [{"type": "text", "text": "s"}], [{"role": "user", "content": "q"}]))
    assert "**Local model error:** cannot reach Ollama" in text


def test_generate_exercise_with_local_model(ollama):
    result = generate_exercise({"title": "Loops", "raw": "# Loops\n..."}, "same")
    assert result == {"exercise": GOOD_EXERCISE}
    body = ollama.requests[-1][1]
    assert body["format"]["required"] == ["title", "prompt", "starter", "tests", "solution", "hint"]  # the schema is enforced
    assert "JSON object" in body["messages"][1]["content"] and "create_exercise tool" not in body["messages"][1]["content"]


def test_generate_exercise_retries_then_gives_up(ollama):
    ollama.exercise = {**GOOD_EXERCISE, "tests": "print('no assert here')"}
    result = generate_exercise(None, "same")
    assert "no assert" in result["error"]
    assert sum(1 for path, body in ollama.requests if path == "/api/chat") == 3  # three tries for a local model


# ---------- Claude Code: a fake program ----------

FAKE_CLAUDE = r"""
import json, sys
args = sys.argv[1:]
prompt = sys.stdin.read()
open(sys.argv[0] + ".seen.json", "w", encoding="utf-8").write(json.dumps({"args": args, "prompt": prompt}))
if "--json-schema" in args:
    print(json.dumps({"type": "result", "is_error": False, "structured_output": EXERCISE}))
elif "EXPIRED" in prompt:
    print(json.dumps({"type": "result", "is_error": True, "result": "OAuth session expired"}))
else:
    for word in ("Hello ", "there."):
        print(json.dumps({"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": word}}}))
    print(json.dumps({"type": "result", "is_error": False, "result": "Hello there."}))
"""


@pytest.fixture
def claude_code(monkeypatch, tmp_path):
    script = tmp_path / "fake_claude.py"
    script.write_text(FAKE_CLAUDE.replace("EXERCISE", repr(GOOD_EXERCISE)), encoding="utf-8")
    real = llm._claude_code_command

    def with_fake_program(system, extra):
        command, env = real(system, extra)
        with_fake_program.env = env
        return [sys.executable, str(script), *command[1:]], env

    monkeypatch.setattr(llm, "_claude_code_command", with_fake_program)
    monkeypatch.setattr(llm, "claude_code_path", lambda: "claude")
    monkeypatch.setattr(llm, "claude_code_signed_in", lambda: True)
    monkeypatch.setenv("AI_BACKEND", "claude-code")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret")
    seen = lambda: json.loads((tmp_path / "fake_claude.py.seen.json").read_text(encoding="utf-8"))  # noqa: E731
    return with_fake_program, seen


def fake_auth(tmp_path, stdout: str) -> str:
    """A fake `claude` program for `claude auth status`. Returns the command to put in CLAUDE_CODE_PATH."""
    script = tmp_path / "claude_auth.py"
    script.write_text(f"import sys\nprint({stdout!r})\nsys.exit(0)\n", encoding="utf-8")
    if os.name == "nt":
        launcher = tmp_path / "claude.cmd"
        launcher.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        launcher = tmp_path / "claude"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        launcher.chmod(0o755)
    return str(launcher)


@pytest.mark.parametrize(
    ("stdout", "state"),
    [('{"loggedIn": true}', "ready"), ('{"loggedIn": false}', "warn"), ("not json", "ready")],
)
def test_claude_code_ready_state_follows_the_sign_in(monkeypatch, tmp_path, stdout, state):
    monkeypatch.setenv("CLAUDE_CODE_PATH", fake_auth(tmp_path, stdout))
    llm._SIGN_IN.clear()
    got, problem = llm.backend_check("claude-code")
    assert got == state
    assert (problem is None) == (state == "ready")
    if state == "warn":
        assert "/login" in problem and "not signed in" in problem


def test_ready_states_for_missing_backends(monkeypatch, tmp_path):
    monkeypatch.setenv("CLAUDE_CODE_PATH", str(tmp_path / "no-such-claude"))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("LOCAL_MODEL", "")
    assert [llm.backend_check(b)[0] for b in ("claude-code", "api", "local")] == ["off", "off", "off"]
    monkeypatch.setenv("AI_BACKEND", "api")
    assert llm.status()["features"]["tutor"]["state"] == "off"


def test_claude_code_stream_is_locked_down(claude_code):
    command, seen = claude_code
    history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello."}, {"role": "user", "content": "Why?"}]
    text = "".join(llm.stream_chat("tutor", "tutor:tutor", [{"type": "text", "text": "Be brief."}], history))
    assert text == "Hello there."
    args = seen()["args"]
    assert args[args.index("--tools") + 1] == ""  # every tool is off
    assert "--strict-mcp-config" in args and args[args.index("--max-turns") + 1] == "1"
    assert args[args.index("--system-prompt") + 1] == "Be brief."
    assert "ANTHROPIC_API_KEY" not in command.env  # or Claude Code would bill the key, not the subscription
    assert seen()["prompt"].endswith("Why?") and "<assistant>\nHello.\n</assistant>" in seen()["prompt"]


def test_claude_code_long_material_goes_in_the_prompt(claude_code):
    _, seen = claude_code
    system = [{"type": "text", "text": "You are a tutor.\n\nStyle: short.\n\nLesson content:\n" + "x" * 9000}]
    "".join(llm.stream_chat("tutor", "t", system, [{"role": "user", "content": "Q"}]))
    args = seen()["args"]
    assert len(args[args.index("--system-prompt") + 1]) < 6000  # Windows limits the command line
    assert "x" * 9000 in seen()["prompt"]


def test_claude_code_expired_login_is_explained(claude_code):
    text = "".join(llm.stream_chat("tutor", "t", [{"type": "text", "text": "s"}], [{"role": "user", "content": "EXPIRED"}]))
    assert "**Claude Code error:** OAuth session expired" in text and "/login" in text


def test_generate_exercise_with_claude_code(claude_code):
    _, seen = claude_code
    assert generate_exercise(None, "same") == {"exercise": GOOD_EXERCISE}
    args = seen()["args"]
    assert json.loads(args[args.index("--json-schema") + 1])["type"] == "object"


def test_local_model_stays_loaded_between_turns(monkeypatch):
    """Ollama unloads a model after 5 idle minutes by default; the app asks for 30."""
    monkeypatch.setenv("LOCAL_MODEL", "gemma4:12b")
    monkeypatch.setattr(llm, "local_capabilities", lambda model: [])
    assert llm._local_body("system", [], stream=True)["keep_alive"] == "30m"
