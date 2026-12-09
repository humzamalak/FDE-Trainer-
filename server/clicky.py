"""Clicky as the tutor: the desktop buddy that sits next to your cursor, sees your screen, talks and points.

Clicky is a separate program (a Windows port: github.com/Bitshank-2338/clicky-windows). It asks a
local model through Ollama's API. This module puts the app between the two:

    Clicky  ->  http://127.0.0.1:8765/clicky/api/chat  ->  Ollama

When you ask Clicky something while the app is the window in front, the question gets the tutor's
rules, your learner profile, the lesson you have open (the sections that match the question) and
the code you are working on. Questions about any other window pass through unchanged.

The app can also start and stop Clicky (Settings page, or CLICKY_AUTOSTART=on).
"""

from __future__ import annotations

import atexit
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

from server import config, focus, ollama, tutor

# The parts of Ollama's API that Clicky needs. "pull": on its first run Clicky downloads its model,
# and only the app's own model (LOCAL_MODEL) may be downloaded that way (see handle).
PASS_THROUGH = {"tags", "show", "ps", "version", "chat", "pull"}
WINDOW_RE = re.compile(r'ACTIVE WINDOW: "([^"\n]*)"')
APP_TITLE = "FDE Trainer"  # in the browser tab's title on every page of the app (static/index.html)
STUDY_FRESH_SECONDS = 15 * 60
IMAGE_TOKENS = 1200  # room kept for one screenshot (a careful estimate)
MARK = "FDE TRAINER TUTOR"

RULES = (
    f"{MARK}: the learner has the FDE Trainer course open, and you are also its tutor. "
    "These rules come first when they disagree with a rule above. "
    "When the learner is stuck on an exercise, give the smallest useful hint first. "
    "Do not say or show the full solution unless the learner asks for it directly. "
    "If the learner's understanding is wrong, say so clearly and explain why. "
    "Answer from the lesson text below when it has the answer. Use short sentences and common words. "
    "You speak your answers: say code in plain words, and keep an answer to a few sentences."
)

_lock = threading.Lock()
_study: dict = {"lesson_id": None, "context": "", "at": 0.0}
_seen = {"at": 0.0, "tutored": 0.0}  # when Clicky last asked anything / asked about the app
_process: subprocess.Popen | None = None
_start_lock = threading.Lock()


# ---------- what the learner is studying (reported by the page) ----------


def note_study(lesson_id: str | None, context: str | None) -> None:
    """Remember what the page reports: the open lesson and the learner's work (at most 6000 characters)."""
    with _lock:
        _study.update(lesson_id=lesson_id or None, context=(context or "")[:6000], at=time.time())


def study() -> dict:
    """A copy of the page's last report: {"lesson_id", "context", "at"} ("at" is the time it came in)."""
    with _lock:
        return dict(_study)


# ---------- the bridge ----------


def enrich(body: dict, lesson_lookup: Callable[[str], dict | None]) -> bool:
    """Add the tutor's rules and the lesson to one of Clicky's chat requests, in place.
    Returns True when it did. Only for a question about the app's own window, and only once."""
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages or not isinstance(messages[0], dict):
        return False
    system = messages[0]
    text = system.get("content")
    if system.get("role") != "system" or not isinstance(text, str) or MARK in text:
        return False
    found = WINDOW_RE.search(text)
    title = found.group(1) if found else ""
    now = study()
    fresh = time.time() - now["at"] < STUDY_FRESH_SECONDS
    # The app's tab is in front. Or Clicky's own panel is (a typed question) right after study in the app.
    about_app = APP_TITLE in title or ("Clicky" in title and fresh)
    if not about_app:
        return False

    options: dict = body.get("options") if isinstance(body.get("options"), dict) else {}  # type: ignore[assignment]
    try:
        window_tokens = int(options.get("num_ctx") or config.local_context())
        reply_tokens = int(options.get("num_predict") or 1024)
    except (TypeError, ValueError):
        window_tokens, reply_tokens = config.local_context(), 1024
    said = [m for m in messages[1:] if isinstance(m, dict)]
    images = sum(len(m.get("images") or []) for m in said)
    used = len(text) + sum(len(str(m.get("content") or "")) for m in said)
    # Characters still free in the model's window, after the reply, the screenshots, Clicky's own text and the rules.
    room = (window_tokens - reply_tokens - images * IMAGE_TOKENS - 200) * focus.CHARS_PER_TOKEN - used - len(RULES) - 400

    parts = [RULES, tutor.learner_profile()[:1200]]
    lesson = lesson_lookup(now["lesson_id"]) if fresh and now["lesson_id"] else None
    context = now["context"] if fresh else ""
    if context and room > 800:
        context = context[: max(600, room * 2 // 5)]
        parts.append(f"What the learner is working on in the app now:\n<context>\n{context}\n</context>")
        room -= len(context)
    if lesson:
        question = next((str(m.get("content") or "") for m in reversed(said) if m.get("role") == "user"), "")
        if room > 1500:
            shown = focus.focus_lesson(lesson["raw"], question[:1500] + "\n" + context[:800], room)
            parts.append(f"The open lesson is '{lesson['title']}'. Lesson content:\n<lesson>\n{shown}\n</lesson>")
        else:
            parts.append(f"The open lesson is '{lesson['title']}'.")
    block = "\n\n".join(parts)
    # Before Clicky's own technical rules (how to write pointing tags): a small model follows the last thing it read.
    head, mark, tail = text.partition("\n\nCOORDINATE SYSTEM")
    system["content"] = f"{head}\n\n{block}{mark}{tail}"
    return True


class OllamaDown(OSError):
    """Ollama does not answer at LOCAL_BASE_URL."""


def forward(path: str, method: str, data: bytes | None, timeout: float = 600) -> tuple[int, str, Iterator[bytes]]:
    """Send one request on to Ollama. Returns (status, content type, the reply in pieces).
    Raises OllamaDown when Ollama does not answer."""
    request = urllib.request.Request(
        config.local_url().rstrip("/") + "/api/" + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"} if data is not None else {},
    )
    try:
        response = urllib.request.urlopen(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", "application/json"), iter([exc.read()])
    except OSError as exc:
        raise OllamaDown(str(exc)) from exc

    def pieces() -> Iterator[bytes]:
        """The reply line by line, so a streamed answer reaches Clicky while Ollama writes it. Closes the connection."""
        with response:
            while True:
                piece = response.readline()  # Ollama streams one JSON object per line
                if not piece:
                    return
                yield piece

    return response.status, response.headers.get("Content-Type", "application/json"), pieces()


def _pulls_own_model(method: str, data: bytes) -> bool:
    """True for a download request (POST /api/pull) of the app's own model, LOCAL_MODEL."""
    try:
        body = json.loads(data) if method == "POST" else None
    except ValueError:
        return False
    if not isinstance(body, dict) or not config.local_model():
        return False
    return config.local_model() in {body.get("model"), body.get("name")}


def handle(path: str, method: str, data: bytes, lesson_lookup: Callable[[str], dict | None]) -> tuple[int, str, Iterator[bytes]]:
    """One request from Clicky. Chat requests about the app are enriched; the rest pass through."""
    if path not in PASS_THROUGH:
        return 403, "application/json", iter([b'{"error": "FDE Trainer does not pass this request on to Ollama."}'])
    if path == "pull" and not _pulls_own_model(method, data):
        return 403, "application/json", iter([b'{"error": "FDE Trainer downloads only its own model (LOCAL_MODEL)."}'])
    with _lock:
        _seen["at"] = time.time()
    if path == "chat" and method == "POST":
        try:
            body = json.loads(data)
        except ValueError:
            body = None
        if isinstance(body, dict) and enrich(body, lesson_lookup):
            with _lock:
                _seen["tutored"] = time.time()
            data = json.dumps(body).encode("utf-8")
    sent = data if method == "POST" else None
    try:
        # Clicky asks for the list of models to see whether Ollama runs, and gives up after 1.5 s.
        return forward(path, method, sent, timeout=1.0 if path == "tags" else 600)
    except OllamaDown as exc:
        down = str(exc)
    # Ollama does not answer. Clicky must not see that: it would start Ollama itself, with the app's
    # address as OLLAMA_HOST, and that Ollama cannot listen (see server/ollama.py). So the app starts it.
    if path == "tags":
        # In the background, and say at once that the app's model is there: Clicky then waits for its
        # next question instead of starting Ollama.
        threading.Thread(target=ollama.start, kwargs={"known_down": True}, daemon=True).start()
        model = config.local_model()
        listed = json.dumps({"models": [{"name": model, "model": model}] if model else []})
        return 200, "application/json", iter([listed.encode()])
    wrong = ollama.start(wait=30, known_down=True)
    if wrong is None:
        try:
            return forward(path, method, sent)
        except OllamaDown as exc:
            down = str(exc)
    message = json.dumps({"error": f"FDE Trainer cannot reach Ollama at {config.local_url()}: {wrong or down}"})
    return 502, "application/json", iter([message.encode()])


# ---------- starting and stopping the program ----------


def folder() -> Path | None:
    """Where Clicky is installed: CLICKY_PATH, or a 'clicky-windows' folder next to this project."""
    path = Path(config.clicky_path()) if config.clicky_path() else config.ROOT.parent / "clicky-windows"
    return path if (path / "main.py").is_file() else None


def _python(path: Path) -> Path | None:
    """The Python of Clicky's own .venv, or None when there is no .venv."""
    for name in ("pythonw.exe", "python.exe"):  # pythonw: no console window
        if (path / ".venv" / "Scripts" / name).is_file():
            return path / ".venv" / "Scripts" / name
    return None


def problem() -> str | None:
    """None if Clicky can be started; otherwise one sentence that says what to do."""
    if sys.platform != "win32":
        return "This Clicky is a Windows program. On macOS or Linux, use the tutor panel in the app."
    path = folder()
    if path is None:
        return "Clicky is not installed. See docs/clicky.md (or set CLICKY_PATH in .env to its folder)."
    if _python(path) is None:
        return f"Clicky's packages are not installed: no .venv in {path}. See docs/clicky.md."
    if not config.local_model():
        return "Clicky uses the local model. Set LOCAL_MODEL in .env (docs/setup.md, Local model)."
    return None


def running() -> bool:
    """True while the Clicky that this run of the app started is alive."""
    return _process is not None and _process.poll() is None


def settings(port: int) -> dict[str, str]:
    """What Clicky needs to ask its questions through this app, with the app's own local model."""
    return {
        "CLICKY_ACTIVE_LLM": "ollama",
        "OLLAMA_HOST": f"http://127.0.0.1:{port}/clicky",
        "OLLAMA_VISION_MODEL": config.local_model(),
        "OLLAMA_TEXT_MODEL": config.local_model(),
        "OLLAMA_NUM_CTX": str(config.local_context()),  # the same window as the app: one loaded model for both
    }


def write_settings(path: Path, values: dict[str, str]) -> None:
    """Clicky reads .env.local after .env, and both win over the process environment.
    So the app writes its values there, and keeps every other line of the file."""
    target = path / ".env.local"
    lines = target.read_text(encoding="utf-8").splitlines() if target.exists() else []
    lines = [line for line in lines if line.split("=", 1)[0].strip() not in values]
    lines += [f"{key}={value}" for key, value in values.items()]
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")


def forget_settings(path: Path | None = None) -> None:
    """Take the app's address out of Clicky's .env.local, so a Clicky started on its own (without
    the app) asks Ollama directly. Left there, it asked a closed port, said Ollama was not
    installed and offered to download it again. The other lines (the models) are harmless and stay."""
    path = path or folder()
    target = path / ".env.local" if path else None
    if target is None or not target.is_file():
        return
    lines = target.read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not (line.split("=", 1)[0].strip() == "OLLAMA_HOST" and "/clicky" in line)]
    if kept != lines:
        target.write_text("\n".join(kept) + "\n" if kept else "", encoding="utf-8")


SECRET_RE = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD)", re.I)


def child_env(port: int) -> dict[str, str]:
    """The environment for Clicky: this app's, WITHOUT its keys and tokens. Clicky uses any key it
    finds (with an Anthropic key it sends screenshots to Claude to find things on the screen),
    and the app's keys are for the app. A key for Clicky belongs in Clicky's own settings."""
    env = {name: value for name, value in os.environ.items() if not SECRET_RE.search(name)}
    return {**env, **settings(port)}


def _pid_file() -> Path:
    """The file with the process number of the Clicky the app started. The next run reads it (_stop_earlier)."""
    return config.DATA_DIR / "clicky.pid"


def _kill(pid: int) -> None:
    """Stop a Clicky this app started, with its child processes (the .venv python is a launcher
    that starts the real one, so stopping only the first leaves Clicky running)."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False, timeout=15)


def _stop_earlier() -> None:
    """A Clicky left by an earlier run of the app (its window was closed, so nothing stopped it)."""
    try:
        pid = int(_pid_file().read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True, text=True, check=False, timeout=15
        ).stdout.lower()
    except (OSError, subprocess.SubprocessError):
        out = ""
    if "python" in out:  # the number can belong to another program by now: only stop a Python
        _kill(pid)
    _pid_file().unlink(missing_ok=True)


def start(port: int) -> str | None:
    """Start Clicky. Returns None, or a sentence that says why it did not start."""
    global _process
    wrong = problem()
    if wrong:
        return wrong
    with _start_lock:  # two clicks, or autostart and a click, start one Clicky
        if running():
            return None
        path = folder()
        python = _python(path) if path else None
        if path is None or python is None:
            return problem()
        # Ollama must answer before Clicky starts. Otherwise Clicky starts Ollama with the app's address
        # as OLLAMA_HOST, and that Ollama cannot listen (see server/ollama.py).
        wrong = ollama.start(wait=30)
        if wrong:
            return f"Clicky did not start: {wrong}"
        try:
            _stop_earlier()
            write_settings(path, settings(port))
            _process = subprocess.Popen([str(python), "main.py"], cwd=path, env=child_env(port))
            config.DATA_DIR.mkdir(parents=True, exist_ok=True)
            _pid_file().write_text(str(_process.pid), encoding="utf-8")
        except OSError as exc:
            return f"Clicky did not start: {exc}"
    return None


def stop() -> None:
    """Stop the Clicky that this run of the app started, and remove its pid file."""
    global _process
    with _start_lock:
        if _process is None:
            return  # this run of the app did not start one (and must not touch another run's file)
        if running():
            _kill(_process.pid)
            if _process.poll() is None:
                _process.terminate()
        _process = None
        _pid_file().unlink(missing_ok=True)
        try:
            forget_settings()
        except OSError:
            pass  # the app is closing: a file in Clicky's folder that cannot be written is not worth an error


atexit.register(stop)  # Clicky started by the app closes with the app


def status() -> dict:
    """For the Settings page: can Clicky start, is it running, and did it ask through the app a short time ago."""
    with _lock:
        seen = dict(_seen)
    now = time.time()
    return {
        "problem": problem(),
        "folder": str(folder() or ""),
        "running": running(),
        "autostart": config.clicky_autostart(),
        "connected": now - seen["at"] < 300,  # Clicky asked through the app in the last five minutes
        "tutored": now - seen["tutored"] < STUDY_FRESH_SECONDS,  # a recent question got the tutor's rules added
    }
