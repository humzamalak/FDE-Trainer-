"""Tests must not depend on the AI settings in your own .env file."""

import pytest

AI_SETTINGS = (
    "AI_BACKEND", "AI_BACKEND_TUTOR", "AI_BACKEND_GRADING", "AI_BACKEND_MOCK", "AI_BACKEND_GENERATE",
    "LOCAL_MODEL", "LOCAL_BASE_URL", "LOCAL_CONTEXT", "LOCAL_MAX_TOKENS", "LOCAL_THINK", "CLAUDE_CODE_MODEL",
)  # fmt: skip


@pytest.fixture(autouse=True)
def temporary_data_folder(monkeypatch, tmp_path):
    """No test writes to your own data/ folder (usage.json, progress.json, ...)."""
    from server import config

    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "data")


@pytest.fixture(autouse=True)
def default_ai_settings(monkeypatch):
    for name in AI_SETTINGS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_real_ollama(monkeypatch, tmp_path):
    """No test starts the Ollama of this computer, or starts, stops or changes your own Clicky (its .env.local).
    Tests of server/ollama.py switch Ollama's start on, with fakes."""
    monkeypatch.setenv("OLLAMA_AUTOSTART", "off")
    monkeypatch.setenv("CLICKY_PATH", str(tmp_path / "no-clicky"))
    monkeypatch.setenv("CLICKY_AUTOSTART", "off")
