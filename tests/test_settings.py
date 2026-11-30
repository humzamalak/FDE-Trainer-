"""Settings changed from the Settings page: checked, written to .env, used at once."""

import pytest
from fastapi.testclient import TestClient

from server import app as app_module
from server import config, llm, settings


@pytest.fixture
def env_file(tmp_path, monkeypatch):
    path = tmp_path / ".env"
    path.write_text("# my settings\nANTHROPIC_API_KEY=\nAI_BACKEND=api\n\n# budget\nMONTHLY_BUDGET_USD=10\n", encoding="utf-8")
    monkeypatch.setattr(config, "ENV_FILE", path)
    monkeypatch.setattr(config, "PROFILE_FILE", tmp_path / "learner_profile.md")
    monkeypatch.setattr(settings, "local_models", lambda: [{"name": "gemma4:12b", "gb": 8.0}])
    for name in settings.EDITABLE:  # every change in a test is undone after it
        monkeypatch.setenv(name, "")
        monkeypatch.delenv(name)
    monkeypatch.setenv("AI_BACKEND", "api")
    return path


def test_a_change_is_written_in_place_and_used_at_once(env_file):
    assert llm.backend_for("tutor") == "api"
    assert settings.save({"AI_BACKEND_TUTOR": "local", "LOCAL_MODEL": "gemma4:12b", "MONTHLY_BUDGET_USD": 25}) == {}
    assert llm.backend_for("tutor") == "local" and llm.backend_for("grading") == "api"
    assert config.local_model() == "gemma4:12b" and config.monthly_budget_usd() == 25
    assert env_file.read_text(encoding="utf-8").splitlines() == [
        "# my settings",
        "ANTHROPIC_API_KEY=",
        "AI_BACKEND=api",
        "",
        "# budget",
        "MONTHLY_BUDGET_USD=25",  # replaced where it was
        "AI_BACKEND_TUTOR=local",  # new ones at the end
        "LOCAL_MODEL=gemma4:12b",
    ]


@pytest.mark.parametrize(
    ("changes", "word"),
    [
        ({"AI_BACKEND_TUTOR": "gpt"}, "one of"),
        ({"LOCAL_MODEL": "x; rm -rf"}, "model name"),
        ({"LOCAL_MODEL": "a\nANTHROPIC_API_KEY=stolen"}, "one line"),  # no second line can get into the file
        ({"MONTHLY_BUDGET_USD": "lots"}, "number"),
        ({"MONTHLY_BUDGET_USD": "-5"}, "between"),
        ({"VOICE_INPUT": "maybe"}, "one of"),
        ({"ANTHROPIC_API_KEY": "short"}, "API key"),
        ({"PATH": "C:/evil"}, "cannot be changed"),
        ({"LOCAL_BASE_URL": "http://evil.example"}, "cannot be changed"),
        ({"TUTOR_POINTING": True}, "empty"),
    ],
)
def test_a_bad_value_saves_nothing(env_file, changes, word):
    before = env_file.read_text(encoding="utf-8")
    problems = settings.save({"MONTHLY_BUDGET_USD": "30", **changes})  # the good change is not saved either
    assert word in next(iter(problems.values()))
    assert env_file.read_text(encoding="utf-8") == before
    assert config.monthly_budget_usd() == 10


def test_settings_routes_never_return_the_key(env_file):
    client = TestClient(app_module.app)
    token = {"X-FDE-Token": config.API_TOKEN}
    assert client.get("/api/settings").status_code == 403
    first = client.get("/api/settings", headers=token).json()
    assert first["api_key_set"] is False and first["backends"]["api"]["problem"]
    assert first["local_models"] == [{"name": "gemma4:12b", "gb": 8.0}] and first["profile"] == ""

    secret = "sk-ant-test-" + "a" * 40
    reply = client.post(
        "/api/settings", headers=token, json={"changes": {"ANTHROPIC_API_KEY": secret}, "profile": "- Goal: FDE\n"}
    )
    body = reply.json()
    assert body["problems"] == {} and body["api_key_set"] is True and body["backends"]["api"]["problem"] is None
    assert secret not in reply.text
    assert f"ANTHROPIC_API_KEY={secret}" in env_file.read_text(encoding="utf-8")
    assert body["profile"] == "- Goal: FDE\n" and config.PROFILE_FILE.read_text(encoding="utf-8") == "- Goal: FDE\n"

    bad = client.post("/api/settings", headers=token, json={"changes": {"AI_BACKEND_MOCK": "nope"}, "profile": "changed"}).json()
    assert "AI_BACKEND_MOCK" in bad["problems"] and bad["profile"] == "- Goal: FDE\n"  # nothing saved, the profile too


def test_local_models_is_none_when_ollama_does_not_answer(monkeypatch):
    monkeypatch.setenv("LOCAL_BASE_URL", "http://127.0.0.1:9")  # nothing listens there
    assert settings.local_models() is None
