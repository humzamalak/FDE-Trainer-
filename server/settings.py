"""Settings you can change from the Settings page, without opening the .env file or restarting.

A change does two things: it takes effect at once (the app reads its settings from the environment
each time it needs one), and it is written to the .env file, so it is still there after a restart.
Only the settings listed in EDITABLE can be changed this way, and each value is checked first.
The API key can be saved, but it is never sent back to the page.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from collections.abc import Callable
from pathlib import Path

from server import config, llm, ollama, usage

ON_OFF = ("on", "off")
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}")
KEY_RE = re.compile(r"[A-Za-z0-9_\-]{20,300}")
PROFILE_LIMIT = 4000


def _one_of(*allowed: str) -> Callable[[str], str | None]:
    """A check for EDITABLE that accepts only the listed values."""
    return lambda value: None if value in allowed else f"must be one of: {', '.join(allowed)}"


def _budget(value: str) -> str | None:
    """The check for the monthly budget: a number from 0 to 10000. None when the value is good."""
    try:
        return None if 0 <= float(value) <= 10000 else "must be between 0 and 10000 (0 = no limit)"
    except ValueError:
        return "must be a number"


# name -> check(value) that returns None when the value is good, or what is wrong with it.
EDITABLE: dict[str, Callable[[str], str | None]] = {
    **{f"AI_BACKEND_{feature.upper()}": _one_of(*llm.BACKENDS) for feature in llm.FEATURES},
    "LOCAL_MODEL": lambda v: None if MODEL_RE.fullmatch(v) else "is not a model name (for example gemma4:12b)",
    "MONTHLY_BUDGET_USD": _budget,
    "TUTOR_POINTING": _one_of(*ON_OFF),
    "VOICE_INPUT": _one_of(*ON_OFF),
    "CLICKY_AUTOSTART": _one_of(*ON_OFF),
    "ANTHROPIC_API_KEY": lambda v: (
        None if KEY_RE.fullmatch(v) else "does not look like an API key (letters, digits, - and _ only)"
    ),
}


def write_env(changes: dict[str, str], path: Path | None = None) -> None:
    """Set each name in the .env file: replace its line where it is, or add it at the end.
    Every other line (comments, other settings) stays as it is."""
    path = path or config.ENV_FILE
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    left = dict(changes)
    for i, line in enumerate(lines):
        name = line.split("=", 1)[0].strip()
        if "=" in line and not line.lstrip().startswith("#") and name in left:
            lines[i] = f"{name}={left.pop(name)}"
    lines += [f"{name}={value}" for name, value in left.items()]
    config.write_text_atomic(path, "\n".join(lines) + "\n")  # a crash never leaves half a .env file


def save(changes: dict) -> dict[str, str]:
    """Check and apply the changes. Returns {name: what is wrong}; when that is not empty, nothing was saved."""
    clean: dict[str, str] = {}
    problems: dict[str, str] = {}
    for name, value in changes.items():
        check = EDITABLE.get(str(name))
        text = str(value).strip() if isinstance(value, (str, int, float)) and not isinstance(value, bool) else ""
        if check is None:
            problems[str(name)] = "cannot be changed here"
        elif not text or "\n" in text or "\r" in text:
            problems[name] = "is empty" if not text else "must be one line"
        elif wrong := check(text):
            problems[name] = wrong
        else:
            clean[name] = text
    if problems or not clean:
        return problems
    write_env(clean)
    os.environ.update(clean)
    return {}


_models_cache: tuple[float, str, list[dict] | None] = (0.0, "", None)
MODELS_FRESH_SECONDS = 4  # the Settings page asks three times while it loads, and a closed port takes 2 s to refuse on Windows


def local_models() -> list[dict] | None:
    """The answer of _ask_ollama, kept for a few seconds per Ollama address."""
    global _models_cache
    at, url, models = _models_cache
    if url != config.local_url() or time.monotonic() - at > MODELS_FRESH_SECONDS:
        models = _ask_ollama()
        _models_cache = (time.monotonic(), config.local_url(), models)
    return models


def _ask_ollama() -> list[dict] | None:
    """The models Ollama has on this computer: [{"name", "gb"}]. None when Ollama does not answer."""
    try:
        with urllib.request.urlopen(config.local_url().rstrip("/") + "/api/tags", timeout=2) as response:
            models = json.loads(response.read()).get("models") or []
    except (OSError, ValueError):
        return None
    return [{"name": str(m.get("name", "")), "gb": round((m.get("size") or 0) / 1e9, 1)} for m in models if m.get("name")]


def read_profile() -> str:
    """The learner profile file as text ("" when there is no file)."""
    return config.PROFILE_FILE.read_text(encoding="utf-8") if config.PROFILE_FILE.exists() else ""


def save_profile(text: str) -> None:
    """Write the learner profile file, cut to PROFILE_LIMIT characters (the tutor's prompt includes it)."""
    config.write_text_atomic(config.PROFILE_FILE, text.strip()[:PROFILE_LIMIT] + "\n")


def read() -> dict:
    """Everything the Settings page and the first-run guide show. No secret values."""
    ai = llm.status()
    models = local_models()
    # Ollama installed but not running (after a restart of the computer, or an Ollama update): start it.
    down = (ollama.start(known_down=True) or "Ollama answers now. Reload this page.") if models is None else None
    backends = {name: {"name": llm.BACKEND_NAMES[name], "problem": llm.backend_problem(name)} for name in llm.BACKENDS}
    # A model name alone does not make the local backend ready: Ollama must answer and have that model.
    if backends["local"]["problem"] is None:
        if models is None:
            backends["local"]["problem"] = down
        elif config.local_model() not in {m["name"] for m in models}:
            backends["local"]["problem"] = f"The model {config.local_model()} is not downloaded. Choose one from the list."
    for feature in ai["features"].values():
        if feature["backend"] == "local":
            feature["problem"] = backends["local"]["problem"]
    return {
        "features": ai["features"],
        "backends": backends,
        "local_model": config.local_model(),
        "local_models": models,
        "ollama_problem": down,
        "api_model": config.model(),
        "api_key_set": config.api_key_present(),
        "budget": config.monthly_budget_usd(),
        "spent": usage.this_month()["cost"],
        "pointing": config.tutor_pointing(),
        "voice_input": config.voice_input(),
        "clicky_autostart": config.clicky_autostart(),
        "profile": read_profile(),
        "profile_limit": PROFILE_LIMIT,
    }
