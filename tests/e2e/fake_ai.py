"""A fake AI model server for the full-stack tests: it speaks the Ollama API and the Claude API.

The app server talks to it as it would talk to a real model (LOCAL_BASE_URL for Ollama,
ANTHROPIC_BASE_URL for the Claude API), so a test goes from the browser, through the app's own
server code (prompts, history, streaming, JSON checks, usage), to the "model" and back.
No real model and no internet are used.

A test sets `fake.reply` to a function (request) -> text, where request is a FakeRequest with the
system prompt, the messages and the backend. With no function, the default reply depends on the
request: an exercise for a JSON / tool request, a grade for a grading request, a verdict for a
feedback request, and a short tutor answer for everything else.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "fake-model:1b"

EXERCISE = {
    "title": "Double it",
    "prompt": "Write `double(n)` that returns two times `n`.",
    "starter": "def double(n):\n    pass\n",
    "tests": "assert double(2) == 4\nassert double(-3) == -6\nassert double(0) == 0\n",
    "solution": "def double(n):\n    return n * 2\n",
    "hint": "Multiply by 2.",
}


@dataclass
class FakeRequest:
    backend: str  # "local" or "api"
    system: str
    messages: list[dict]
    json_schema: dict | None = None  # set for a request that must answer with JSON (exercise generation)
    body: dict = field(default_factory=dict)

    @property
    def last(self) -> str:
        return str(self.messages[-1]["content"]) if self.messages else ""


def default_reply(req: FakeRequest) -> str:
    if req.json_schema is not None:
        return json.dumps(EXERCISE)
    if req.last.startswith("Grade my answer"):
        return "Score: 7/10\n- **Clear goal:** met.\n- Ask for a number next time."
    if req.last.startswith("FEEDBACK"):
        return "**Communication:** clear.\nGAP: Test the edge cases first.\n\nVerdict: lean hire"
    turn = sum(1 for m in req.messages if m["role"] == "user")
    return f"Fake reply {turn}. You asked: *{req.last[:60]}*\n\n- one\n- two"


def _text_of(content) -> str:
    """The text of a Claude API message or system block list."""
    if isinstance(content, str):
        return content
    return "\n\n".join(str(b.get("text", "")) for b in content or [] if isinstance(b, dict))


class FakeAI:
    def __init__(self) -> None:
        self.reply: Callable[[FakeRequest], str] | None = None
        self.delay = 0.0  # seconds between streamed chunks
        self.down = False  # True: every model call answers 503
        self.cut = False  # True: a streamed reply stops half way and the connection closes (the model crashed)
        self.requests: list[FakeRequest] = []
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):  # quiet
                pass

            def _json(self, status: int, data) -> None:
                raw = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _body(self) -> dict:
                size = int(self.headers.get("Content-Length") or 0)
                return json.loads(self.rfile.read(size) or b"{}")

            def do_GET(self):
                if self.path == "/api/tags":
                    return self._json(200, {"models": [{"name": MODEL, "model": MODEL, "size": 1_000_000_000}]})
                if self.path == "/api/version":
                    return self._json(200, {"version": "0.40.0"})
                if self.path == "/api/ps":
                    return self._json(200, {"models": []})
                return self._json(404, {"error": "not found"})

            def do_POST(self):
                body = self._body()
                if self.path == "/api/show":
                    return self._json(200, {"capabilities": ["completion"]})
                if fake.down:
                    return self._json(503, {"error": "model is down"})
                if self.path == "/api/chat":
                    return self._ollama_chat(body)
                if self.path.startswith("/v1/messages"):
                    return self._claude(body)
                return self._json(404, {"error": "not found"})

            # ----- Ollama -----
            def _ollama_chat(self, body: dict):
                if body.get("model") != MODEL:
                    return self._json(404, {"error": f"model '{body.get('model')}' not found"})
                msgs = body.get("messages") or []
                system = "\n\n".join(m["content"] for m in msgs if m["role"] == "system")
                rest = [m for m in msgs if m["role"] != "system"]
                req = FakeRequest("local", system, rest, body.get("format"), body)
                text = fake._answer(req)
                if not body.get("stream", True):
                    return self._json(200, {"model": MODEL, "message": {"role": "assistant", "content": text}, "done": True})
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                for i, piece in enumerate(_pieces(text)):
                    if fake.cut and i == 2:
                        return self._crash()
                    self._chunk(json.dumps({"message": {"role": "assistant", "content": piece}, "done": False}) + "\n")
                    fake._pause()
                self._chunk(
                    json.dumps({"message": {"role": "assistant", "content": ""}, "done": True, "done_reason": "stop"}) + "\n"
                )
                self._chunk("")

            def _crash(self) -> None:
                """Close the connection in the middle of a chunked reply, as a crashed model server does."""
                self.close_connection = True
                self.wfile.flush()
                self.connection.shutdown(2)

            def _chunk(self, text: str) -> None:
                raw = text.encode()
                self.wfile.write(f"{len(raw):x}\r\n".encode() + raw + b"\r\n")
                self.wfile.flush()

            # ----- Claude API -----
            def _claude(self, body: dict):
                tools = body.get("tools") or []
                schema = tools[0].get("input_schema") if tools else None
                req = FakeRequest(
                    "api",
                    _text_of(body.get("system")),
                    [{"role": m["role"], "content": _text_of(m["content"])} for m in body.get("messages") or []],
                    schema,
                    body,
                )
                text = fake._answer(req)
                usage = {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
                base = {"id": "msg_fake", "type": "message", "role": "assistant", "model": body.get("model", "")}
                if not body.get("stream"):
                    if tools:
                        content = [{"type": "tool_use", "id": "toolu_fake", "name": tools[0]["name"], "input": json.loads(text)}]
                        stop = "tool_use"
                    else:
                        content, stop = [{"type": "text", "text": text}], "end_turn"
                    return self._json(
                        200, {**base, "content": content, "stop_reason": stop, "stop_sequence": None, "usage": usage}
                    )
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()

                def event(name: str, data: dict) -> None:
                    self._chunk(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n")

                event(
                    "message_start",
                    {"message": {**base, "content": [], "stop_reason": None, "stop_sequence": None, "usage": usage}},
                )
                event("content_block_start", {"index": 0, "content_block": {"type": "text", "text": ""}})
                for i, piece in enumerate(_pieces(text)):
                    if fake.cut and i == 2:
                        return self._crash()
                    event("content_block_delta", {"index": 0, "delta": {"type": "text_delta", "text": piece}})
                    fake._pause()
                event("content_block_stop", {"index": 0})
                event(
                    "message_delta", {"delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 20}}
                )
                event("message_stop", {})
                self._chunk("")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def _answer(self, req: FakeRequest) -> str:
        with self._lock:
            self.requests.append(req)
        return (self.reply or default_reply)(req)

    def _pause(self) -> None:
        if self.delay:
            time.sleep(self.delay)

    def start(self) -> FakeAI:
        self._thread.start()
        return self

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    def reset(self) -> None:
        self.reply, self.delay, self.down, self.cut = None, 0.0, False, False
        with self._lock:
            self.requests.clear()


def _pieces(text: str, size: int = 12) -> list[str]:
    return [text[i : i + size] for i in range(0, len(text), size)] or [""]
