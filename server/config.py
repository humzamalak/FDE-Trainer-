"""All settings in one place. Values come from .env (see .env.example)."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = Path(os.environ.get("FDE_ENV_FILE") or ROOT / ".env")  # tests use a temporary file
load_dotenv(ENV_FILE)

CONTENT_DIR = ROOT / "content"
STATIC_DIR = ROOT / "static"
DATA_DIR = Path(os.environ.get("FDE_DATA_DIR") or ROOT / "data")  # tests use a temporary folder
PROFILE_FILE = Path(os.environ.get("FDE_PROFILE_FILE") or ROOT / "learner_profile.md")

DEFAULT_MODEL = "claude-sonnet-5-5"

# A new random token each time the server starts. The page receives it inside index.html
# and must send it with every /api call, so other web pages cannot use the API.
API_TOKEN = secrets.token_urlsafe(24)
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "testserver"]

MAX_HISTORY_MESSAGES = 30  # older chat turns are dropped before calling the API


def _float(name: str, default: float) -> float:
    """A number from the environment. `default` when the name is not set or its value is not a number."""
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def model() -> str:
    """The Claude model for the API backend (ANTHROPIC_MODEL)."""
    return os.environ.get("ANTHROPIC_MODEL", DEFAULT_MODEL)


def max_tokens() -> int:
    """The longest reply the API backend may write, in tokens (TUTOR_MAX_TOKENS)."""
    return int(_float("TUTOR_MAX_TOKENS", 8000))  # thinking counts toward it; you pay only for tokens used


def monthly_budget_usd() -> float:
    """0 means no limit."""
    return _float("MONTHLY_BUDGET_USD", 10.0)


def prices() -> dict[str, float]:
    """USD per million tokens. Check current prices and set them in .env."""
    return {
        "input": _float("PRICE_INPUT_PER_MTOK", 2.0),
        "output": _float("PRICE_OUTPUT_PER_MTOK", 10.0),
        "cache_write": _float("PRICE_CACHE_WRITE_PER_MTOK", 2.5),
        "cache_read": _float("PRICE_CACHE_READ_PER_MTOK", 0.10),
    }


def api_key_present() -> bool:
    """True when ANTHROPIC_API_KEY has a value. The key itself is not returned."""
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


# ---------- local model (Ollama) and Claude Code: see server/llm.py ----------


def local_url() -> str:
    """The address of Ollama (LOCAL_BASE_URL). The default is Ollama's own default, on this computer."""
    return os.environ.get("LOCAL_BASE_URL") or "http://127.0.0.1:11434"


def local_model() -> str:
    """The name of the Ollama model (LOCAL_MODEL). Empty = the local backend is not set up."""
    return (os.environ.get("LOCAL_MODEL") or "").strip()


def local_context() -> int:
    """Tokens the local model can see at once. More needs more video memory."""
    return int(_float("LOCAL_CONTEXT", 8192))


def local_max_tokens() -> int:
    """The longest reply a local model may write, in tokens (LOCAL_MAX_TOKENS)."""
    return int(_float("LOCAL_MAX_TOKENS", 1500))


def local_think() -> bool:
    """Let a thinking-capable local model think before it answers (slower, sometimes better)."""
    return (os.environ.get("LOCAL_THINK") or "").strip().lower() in ("1", "true", "yes", "on")


def tutor_pointing() -> bool:
    """The tutor may point at parts of the page (TUTOR_POINTING=off stops it)."""
    return (os.environ.get("TUTOR_POINTING") or "on").strip().lower() not in ("0", "false", "no", "off")


def voice_input() -> bool:
    """The microphone button (VOICE_INPUT=off hides it)."""
    return (os.environ.get("VOICE_INPUT") or "on").strip().lower() not in ("0", "false", "no", "off")


def whisper_model() -> str:
    """The speech-to-text model: tiny.en (fastest), base.en, small.en (most accurate of the three)."""
    return (os.environ.get("WHISPER_MODEL") or "base.en").strip()


def port() -> int:
    """The port the app listens on (the start scripts use 8765)."""
    return int(_float("FDE_PORT", 8765))


def clicky_path() -> str:
    """The folder of the Clicky program (server/clicky.py). Empty = a 'clicky-windows' folder next to this project."""
    return (os.environ.get("CLICKY_PATH") or "").strip()


def clicky_autostart() -> bool:
    """Start Clicky together with the app."""
    return (os.environ.get("CLICKY_AUTOSTART") or "").strip().lower() in ("1", "true", "yes", "on")


def claude_code_model() -> str:
    """Empty = whatever Claude Code uses by default."""
    return (os.environ.get("CLAUDE_CODE_MODEL") or "").strip()
