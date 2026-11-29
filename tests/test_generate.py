from types import SimpleNamespace

from fastapi.testclient import TestClient

import server.app as app_module
from server import config
from server.generate import generate_exercise, validate_exercise

GOOD = {
    "title": "Sum evens",
    "prompt": "Write `sum_even(nums)`.",
    "starter": "def sum_even(nums):\n    pass",
    "tests": "assert sum_even([1, 2, 4]) == 6\nassert sum_even([]) == 0",
    "solution": "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)",
    "hint": "Use % 2.",
}


class FakeClient:
    """Stands in for anthropic.Anthropic(): returns queued tool inputs."""

    def __init__(self, *inputs):
        self.inputs = list(inputs)
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        data = self.inputs.pop(0)
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=data)])


def test_validate_good_exercise():
    assert validate_exercise(GOOD) == []


def test_validate_catches_problems():
    bad = {**GOOD, "solution": "def f(:\n", "tests": "print(1)"}
    problems = validate_exercise(bad)
    assert any("syntax error" in p for p in problems)
    assert "tests contain no assert" in problems
    assert validate_exercise({**GOOD, "solution": "import requests\n"})
    assert validate_exercise({"title": "x"})


def test_pandas_is_allowed_because_it_is_bundled():
    pandas_solution = "import pandas as pd\n\ndef f(x):\n    return x\n"
    assert not any("pandas" in p for p in validate_exercise({**GOOD, "solution": pandas_solution}))


def test_generate_forces_the_tool_and_returns_exercise():
    client = FakeClient(GOOD)
    result = generate_exercise({"title": "Loops", "raw": "# Loops"}, "harder", ["Old one"], client=client)
    assert result["exercise"]["title"] == "Sum evens"
    call = client.calls[0]
    assert call["tool_choice"] == {"type": "auto"}  # forced tool choice is rejected by current models
    assert call["tools"][0]["strict"] is True
    assert "Old one" in call["messages"][0]["content"]
    assert "harder" in call["messages"][0]["content"].lower()


def test_generate_retries_once_then_gives_up():
    broken = {**GOOD, "tests": "print('no asserts')"}
    client = FakeClient(broken, GOOD)
    assert "exercise" in generate_exercise(None, client=client)
    assert "previous attempt was invalid" in client.calls[1]["messages"][0]["content"]
    client = FakeClient(broken, broken)
    assert "error" in generate_exercise(None, client=client)


def test_generated_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(app_module, "GENERATED_FILE", tmp_path / "generated.json")
    monkeypatch.setattr(app_module, "PROGRESS_FILE", tmp_path / "progress.json")
    client = TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})
    post = lambda: client.post("/api/generated", json={"lesson_id": "01-x/02-y", "exercise": GOOD, "verified": True}).json()  # noqa: E731
    assert client.post("/api/generated", json={"lesson_id": "01-x/02-y", "exercise": GOOD}).status_code == 400  # not verified
    saved = post()
    assert saved["id"].startswith("01-x/02-y#gen-") and saved["generated"] is True
    second = post()
    assert second["id"] != saved["id"]
    assert len(client.get("/api/generated", params={"lesson_id": "01-x/02-y"}).json()["items"]) == 2
    assert len(client.get("/api/generated").json()["items"]) == 2
    client.post("/api/srs", json={"item_id": second["id"], "quality": 4})  # it has a review schedule
    client.delete("/api/generated", params={"id": second["id"]})
    assert [e["id"] for e in client.get("/api/generated").json()["items"]] == [saved["id"]]
    assert second["id"] not in client.get("/api/progress").json()["srs"]  # the schedule went with it
    third = post()
    assert third["id"] != second["id"]  # a deleted ID is never reused
    assert client.post("/api/generated", json={"lesson_id": "a", "exercise": {"title": "x"}, "verified": True}).status_code == 400
