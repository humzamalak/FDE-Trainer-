"""One place that talks to a model. Every AI feature goes through here.

Three backends, chosen per feature in .env (see docs/setup.md):

- "api":         the Claude API with ANTHROPIC_API_KEY (pay per use).
- "local":       a model on this computer, served by Ollama (free, private).
- "claude-code": the Claude Code program installed on this computer, signed in with a Claude
                 subscription. It is started as a helper process with all tools switched off.
                 For your own use on your own machine.

Features: "tutor" (questions, hints, explanations), "grading" (written answers), "mock"
(mock interviews) and "generate" (new exercises).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from collections.abc import Iterator

from server import config, usage

BACKENDS = ("api", "local", "claude-code")
FEATURES = ("tutor", "grading", "mock", "generate")
BACKEND_NAMES = {"api": "Claude API", "local": "local model", "claude-code": "Claude subscription"}


def feature_of(mode: str) -> str:
    """Tutor modes map to features: 'review' grades, 'tutor' tutors, the rest are mock interviews."""
    return {"tutor": "tutor", "review": "grading"}.get(mode, "mock")


def backend_for(feature: str) -> str:
    """AI_BACKEND_<FEATURE> wins, then AI_BACKEND, then 'api'."""
    for name in (f"AI_BACKEND_{feature.upper()}", "AI_BACKEND"):
        value = (os.environ.get(name) or "").strip().lower()
        if value in BACKENDS:
            return value
    return "api"


# ---------- readiness (what the page shows before you ask anything) ----------


def claude_code_path() -> str | None:
    """The full path of the Claude Code program (CLAUDE_CODE_PATH, or `claude` on PATH). None when it is not found."""
    return shutil.which(os.environ.get("CLAUDE_CODE_PATH") or "claude")


# `claude auth status` costs about a second, and the page asks for the status often: keep the answer a short time.
_SIGN_IN: dict[str, tuple[float, bool | None]] = {}
SIGN_IN_TTL = 15.0


def claude_code_signed_in() -> bool | None:
    """True or False from `claude auth status`. None when it cannot tell (an old version, a timeout): then the
    app does not block, and a real call explains any problem."""
    path = claude_code_path()
    if not path:
        return False
    now = time.monotonic()
    cached = _SIGN_IN.get(path)
    if cached and now - cached[0] < SIGN_IN_TTL:
        return cached[1]
    # Without the API key in the environment, as for a real call: the subscription sign-in is what counts.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    answer: bool | None = None
    try:
        done = subprocess.run(
            [path, "auth", "status"], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
        logged_in = json.loads(done.stdout or "{}").get("loggedIn")
        answer = logged_in if isinstance(logged_in, bool) else None
    except (OSError, ValueError, subprocess.SubprocessError, AttributeError):
        answer = None
    _SIGN_IN[path] = (now, answer)
    return answer


# Ready states for the coloured dots: "ready" (green), "warn" (orange: set up, but not working now),
# "off" (red: not set up).
def backend_check(backend: str) -> tuple[str, str | None]:
    """(state, problem). problem is None when the backend is ready; otherwise one sentence that says what to do."""
    if backend == "api":
        if config.api_key_present():
            return "ready", None
        return "off", "Add an Anthropic API key in Settings (Which AI answers), or choose another AI there."
    if backend == "local":
        if config.local_model():
            return "ready", None
        return "off", "Choose a local model in Settings (Which AI answers). It needs Ollama: see Setup, Local model."
    if backend == "claude-code":
        if not claude_code_path():
            return "off", "Install Claude Code, then sign in (in a terminal: claude, then /login)."
        if claude_code_signed_in() is False:
            return (
                "warn",
                "Claude Code is installed but not signed in, or the sign-in expired. In a terminal: claude, then /login.",
            )
        return "ready", None
    return "off", f"Unknown backend '{backend}'."


def backend_problem(backend: str) -> str | None:
    """None if the backend is set up; otherwise one sentence that says what to do."""
    return backend_check(backend)[1]


def status() -> dict:
    """For the Settings page and the 'tutor is off' notices."""
    features = {}
    for feature in FEATURES:
        backend = backend_for(feature)
        state, problem = backend_check(backend)
        features[feature] = {"backend": backend, "name": BACKEND_NAMES[backend], "state": state, "problem": problem}
    return {
        "features": features,
        "local_model": config.local_model(),
        "local_url": config.local_url(),
        "api_model": config.model(),
        "claude_code": bool(claude_code_path()),
    }


def ready(feature: str = "tutor") -> bool:
    """True when the backend chosen for this feature is set up."""
    return backend_problem(backend_for(feature)) is None


# ---------- prompts ----------


def flatten(system: list[dict] | str) -> str:
    """The API takes the system prompt as blocks (for prompt caching); other backends take text."""
    if isinstance(system, str):
        return system
    return "\n\n".join(str(block.get("text", "")) for block in system)


def schema_problems(data: object, schema: dict, where: str = "reply") -> list[str]:
    """Check a JSON reply against the part of JSON Schema the app uses (object, array, string,
    number, integer, boolean, enum, required, additionalProperties). [] means it matches.
    A backend should enforce the schema itself; this catches the times it does not."""
    kind = schema.get("type")
    types: dict[str, type | tuple[type, ...]] = {
        "object": dict, "array": list, "string": str, "number": (int, float), "integer": int, "boolean": bool,
    }  # fmt: skip
    if kind in types and (not isinstance(data, types[kind]) or (kind in ("number", "integer") and isinstance(data, bool))):
        return [f"{where} must be {kind}"]
    if "enum" in schema and data not in schema["enum"]:
        return [f"{where} must be one of {schema['enum']}"]
    problems: list[str] = []
    if isinstance(data, dict):
        properties = schema.get("properties") or {}
        problems += [f"{where} has no '{key}'" for key in schema.get("required") or [] if key not in data]
        if schema.get("additionalProperties") is False:
            problems += [f"{where} has an unknown field '{key}'" for key in data if key not in properties]
        for key, value in data.items():
            if key in properties:
                problems += schema_problems(value, properties[key], f"'{key}'")
    elif isinstance(data, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(data):
            problems += schema_problems(item, schema["items"], f"{where}[{i}]")
    return problems


# ---------- streaming chat ----------


def stream_chat(
    feature: str, label: str, system: list[dict], messages: list[dict], temperature: float | None = None
) -> Iterator[str]:
    """Yield the reply as text chunks. Errors come back as text that starts with a bold
    '**... error:**' marker, which the page recognises (static/js/api.js, FAILED_REPLY).
    `temperature` is for the local model only (the Claude API rejects it on current models)."""
    backend = backend_for(feature)
    problem = backend_problem(backend)
    if problem:
        title = "No API key found." if backend == "api" else f"The {BACKEND_NAMES[backend]} is not set up."
        yield f"**{title}** {problem}"
        return
    if backend == "local":
        yield from _local_stream(label, flatten(system), messages, temperature)
    elif backend == "claude-code":
        yield from _claude_code_stream(label, flatten(system), messages)
    else:
        yield from _api_stream(label, system, messages)


def _api_stream(label: str, system: list[dict], messages: list[dict]) -> Iterator[str]:
    """Stream a reply from the Claude API. When the monthly budget is spent, it yields the budget notice and
    makes no call. The cost of each call is recorded under `label`."""
    over = usage.budget_message()
    if over:
        yield over
        return

    import anthropic  # imported here so the app still starts without the package configured

    client = anthropic.Anthropic()
    try:
        with client.messages.stream(
            model=config.model(),
            max_tokens=config.max_tokens(),
            system=system,  # type: ignore[arg-type]
            messages=messages,  # type: ignore[arg-type]
        ) as stream:
            try:
                yield from stream.text_stream
            finally:  # also when the browser disconnects or the stream fails: the tokens are billed
                snapshot = stream._current_snapshot_or_none()
                if snapshot is not None:
                    usage.record(snapshot.usage, label)
            stop = stream.get_final_message().stop_reason
            if stop == "refusal":
                yield "\n\n*The model declined to answer this. Try asking in a different way.*"
            elif stop == "max_tokens":
                yield "\n\n*The reply was cut off at the length limit (`TUTOR_MAX_TOKENS` in `.env`).*"
    except anthropic.AuthenticationError:
        yield "\n\n**The API key was rejected.** Check `ANTHROPIC_API_KEY` in your `.env` file."
    except anthropic.APIError as exc:  # network, rate limit, bad model name, ...
        yield f"\n\n**API error:** {exc}"


# ---------- local model (Ollama) ----------

_capabilities: dict[str, list[str]] = {}


def _ollama(path: str, body: dict) -> urllib.request.Request:
    """A POST request to Ollama with `body` as JSON. The caller sends it."""
    return urllib.request.Request(
        config.local_url().rstrip("/") + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )


def local_capabilities(model: str) -> list[str]:
    """What the model can do ('thinking', 'vision', 'tools', ...), asked once per model."""
    if model not in _capabilities:
        try:
            with urllib.request.urlopen(_ollama("/api/show", {"model": model}), timeout=5) as response:
                _capabilities[model] = list(json.loads(response.read()).get("capabilities") or [])
        except (OSError, ValueError):
            return []  # not cached: Ollama may just not be running yet
    return _capabilities[model]


def _local_body(system: str, messages: list[dict], stream: bool, temperature: float | None = None) -> dict:
    """The body of an Ollama chat request: the model, the system prompt and messages, and the context window
    and reply limit from .env. `think` is set only for a model that can think."""
    model = config.local_model()
    body: dict = {
        "model": model,
        "messages": [{"role": "system", "content": system}, *messages],
        "stream": stream,
        "options": {"num_ctx": config.local_context(), "num_predict": config.local_max_tokens()},
        # Keep the model in memory for 30 minutes (Ollama's default is 5): a pause to think in a lesson
        # or a mock must not make the next reply wait for the model to load again.
        "keep_alive": "30m",
    }
    if temperature is not None:
        body["options"]["temperature"] = temperature
    if "thinking" in local_capabilities(model):
        body["think"] = config.local_think()  # off by default: much faster, and good enough for tutoring
    return body


def _local_error(exc: Exception) -> str:
    """A failed call to Ollama as a message for the learner, with what to do about it."""
    model = config.local_model()
    if isinstance(exc, urllib.error.HTTPError):
        detail = exc.read().decode("utf-8", "replace")[:300]
        if exc.code == 404:
            return f"**Local model error:** the model `{model}` is not downloaded. Run `ollama pull {model}` in a terminal."
        return f"**Local model error:** Ollama answered {exc.code}: {detail}"
    return (
        f"**Local model error:** cannot reach Ollama at {config.local_url()} ({exc}). "
        "Start Ollama (it has an icon in the system tray), then try again."
    )


def _local_stream(label: str, system: str, messages: list[dict], temperature: float | None = None) -> Iterator[str]:
    """Stream a reply from the local model. Ollama sends one JSON object per line; the last one has "done".
    The call is counted in the usage file at no cost."""
    request = _ollama("/api/chat", _local_body(system, messages, stream=True, temperature=temperature))
    try:
        with urllib.request.urlopen(request, timeout=300) as response:
            for line in response:
                if not line.strip():
                    continue
                chunk = json.loads(line)
                if chunk.get("error"):
                    yield f"\n\n**Local model error:** {chunk['error']}"
                    return
                text = (chunk.get("message") or {}).get("content") or ""
                if text:
                    yield text
                if chunk.get("done"):
                    if chunk.get("done_reason") == "length":
                        yield "\n\n*The reply was cut off at the length limit (`LOCAL_MAX_TOKENS` in `.env`).*"
                    usage.record({}, f"{label} (local)")
    except (OSError, ValueError) as exc:
        yield "\n\n" + _local_error(exc)


class BadReply(RuntimeError):
    """The model answered, but not with usable JSON. Asking again can help."""


def local_json(system: str, user: str, schema: dict) -> dict:
    """One reply that must match a JSON schema (Ollama enforces it). Raises RuntimeError when
    Ollama cannot be reached, and BadReply when the reply is not a JSON object."""
    body = _local_body(system, [{"role": "user", "content": user}], stream=False)
    body["format"] = schema
    try:
        with urllib.request.urlopen(_ollama("/api/chat", body), timeout=300) as response:
            reply = json.loads(response.read())
    except (OSError, ValueError) as exc:
        raise RuntimeError(_local_error(exc).replace("**", "")) from exc
    text = str((reply.get("message") or {}).get("content") or "").strip()
    try:
        data, _ = json.JSONDecoder().raw_decode(text)  # a small model sometimes writes more text after the object
    except ValueError as exc:
        raise BadReply("the reply was not valid JSON") from exc
    if not isinstance(data, dict):
        raise BadReply("the reply was not a JSON object")
    return data


# ---------- Claude Code (subscription) ----------

CLAUDE_CODE_HINT = " If your login has expired: open a terminal, run `claude`, type /login, then try again."


def _claude_code_command(system: str, extra: list[str]) -> tuple[list[str], dict[str, str]]:
    """The command line and the environment to run Claude Code once, with no tools: it can only write text.
    `extra` holds the output options of the caller."""
    command = [
        claude_code_path() or "claude",
        "-p",
        "--system-prompt", system,
        "--tools", "",  # no file, shell or web tools: it can only write text
        "--strict-mcp-config",  # no connectors either
        "--max-turns", "1",
        "--no-session-persistence",
        *extra,
    ]  # fmt: skip
    if config.claude_code_model():
        command += ["--model", config.claude_code_model()]
    # With an API key in the environment, Claude Code would bill the key, not the subscription.
    env = {k: v for k, v in os.environ.items() if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")}
    return command, env


def _transcript(messages: list[dict], material: str = "") -> str:
    """Claude Code takes one prompt, so the conversation is written out as a transcript."""
    parts = [material] if material else []
    if len(messages) > 1:
        parts.append("The conversation so far:")
        parts += [f"<{m['role']}>\n{m['content']}\n</{m['role']}>" for m in messages[:-1]]
        parts.append("Reply to the learner's next message:")
    parts.append(str(messages[-1]["content"]))
    return "\n\n".join(parts)


def split_system(system: str, limit: int = 6000) -> tuple[str, str]:
    """Windows limits the length of a command line, so only the short instructions go in
    --system-prompt; long material (the lesson, the learner's code) goes in with the prompt."""
    if len(system) <= limit:
        return system, ""
    head, _, rest = system.partition("\n\n")
    while rest and len(head) < 1500:
        more, _, rest = rest.partition("\n\n")
        if len(head) + len(more) > limit:
            rest = more + "\n\n" + rest
            break
        head += "\n\n" + more
    return head, "Material for this conversation:\n" + rest


def _claude_code_stream(label: str, system: str, messages: list[dict]) -> Iterator[str]:
    """Stream a reply from Claude Code. The helper runs in an empty temporary folder, gets the conversation
    on its standard input, and writes one JSON event per line. The call is counted in the usage file at no cost."""
    instructions, material = split_system(system)
    command, env = _claude_code_command(
        instructions, ["--output-format", "stream-json", "--verbose", "--include-partial-messages"]
    )
    got_text = False
    with tempfile.TemporaryDirectory(prefix="fde-claude-") as empty_folder:
        try:
            process = subprocess.Popen(
                command, cwd=empty_folder, env=env, text=True, encoding="utf-8", errors="replace",
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            )  # fmt: skip
        except OSError as exc:
            yield f"**Claude Code error:** could not start it ({exc})."
            return
        try:
            assert process.stdin and process.stdout
            process.stdin.write(_transcript(messages, material))
            process.stdin.close()
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("type") == "stream_event":
                    delta = (event.get("event") or {}).get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        got_text = True
                        yield delta["text"]
                elif event.get("type") == "result":
                    result = str(event.get("result") or "")
                    if event.get("is_error"):
                        yield f"\n\n**Claude Code error:** {result}.{CLAUDE_CODE_HINT}"
                    elif not got_text and result:  # nothing was streamed: the result event has the whole reply
                        yield result
                    usage.record({}, f"{label} (subscription)")
        finally:
            if process.poll() is None:  # the browser went away: stop the helper
                process.kill()
            process.wait(timeout=10)


def claude_code_json(system: str, user: str, schema: dict) -> dict:
    """One reply that must match a JSON schema. Raises RuntimeError."""
    instructions, material = split_system(system)
    command, env = _claude_code_command(instructions, ["--output-format", "json", "--json-schema", json.dumps(schema)])
    with tempfile.TemporaryDirectory(prefix="fde-claude-") as empty_folder:
        try:
            done = subprocess.run(
                command, cwd=empty_folder, env=env, text=True, encoding="utf-8", errors="replace",
                input=_transcript([{"role": "user", "content": user}], material), capture_output=True, timeout=300,
            )  # fmt: skip
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"Claude Code error: {exc}") from exc
    try:
        reply = json.loads(done.stdout)
    except ValueError as exc:
        raise RuntimeError("Claude Code error: it did not return JSON." + CLAUDE_CODE_HINT) from exc
    if reply.get("is_error"):
        raise RuntimeError(f"Claude Code error: {reply.get('result')}.{CLAUDE_CODE_HINT}")
    data = reply.get("structured_output")
    if not isinstance(data, dict):
        raise RuntimeError("Claude Code error: the reply had no structured output.")
    return data
