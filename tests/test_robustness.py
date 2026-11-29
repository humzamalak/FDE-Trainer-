"""Regression tests for the bugs found in the November 2026 review: stale browser copies,
damaged imports, due items that no longer exist, and mock verdicts."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import server.app as app_module
from server import config
from server import progress as P


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DATA_DIR", tmp_path)
    for name in ("PROGRESS_FILE", "GENERATED_FILE", "MOCKS_FILE", "CHATS_FILE"):
        monkeypatch.setattr(app_module, name, tmp_path / getattr(app_module, name).name)
    return TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})


def save(client, section, key, value):
    return client.post("/api/progress", json={"section": section, "key": key, "value": value}).json()


def test_every_save_increases_the_revision(client):
    first = save(client, "lessons", "a/b", "2026-11-28")
    second = save(client, "lessons", "a/c", "2026-11-28")
    assert second["rev"] == first["rev"] + 1


def test_stale_browser_copy_does_not_undo_a_removal(client):
    browser_copy = save(client, "lessons", "a/b", "2026-11-28")  # the browser saved this copy
    save(client, "lessons", "a/b", None)  # later: un-completed (e.g. in another browser)
    merged = client.post("/api/progress/merge", json={"progress": browser_copy}).json()
    assert "a/b" not in merged["lessons"]


def test_stale_browser_copy_does_not_undo_a_reset(client):
    browser_copy = save(client, "lessons", "a/b", "2026-11-28")
    client.post("/api/reset")
    merged = client.post("/api/progress/merge", json={"progress": browser_copy}).json()
    assert merged["lessons"] == {}


def test_lost_file_is_still_restored_from_the_browser(client):
    browser_copy = save(client, "lessons", "a/b", "2026-11-28")
    app_module.PROGRESS_FILE.unlink()  # the data folder was deleted
    merged = client.post("/api/progress/merge", json={"progress": browser_copy}).json()
    assert merged["lessons"] == {"a/b": "2026-11-28"}


def test_damaged_sections_are_dropped_not_fatal():
    data = P.normalise({"quizzes": None, "applications": "x", "time": {"days": 3}, "rev": -1, "plan": []})
    assert data["quizzes"] == {} and data["applications"] == [] and data["plan"] == {}
    assert data["time"] == {"days": {}, "lessons": {}} and data["rev"] == 0
    assert P.merge(P.empty(), {"quizzes": None, "srs": "x"})["srs"] == {}


def test_import_skips_malformed_mocks(client):
    bad = {"app": "fde-trainer", "mocks": {"m1": {"mode": "coding"}, "m2": "x"}}
    assert client.post("/api/import", json={"data": bad}).status_code == 200
    response = client.get("/api/mocks")
    assert response.status_code == 200 and response.json()["items"] == []


def test_due_list_ignores_items_that_no_longer_exist(client):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    real = next(iter(sorted(app_module.CONTENT.srs_ids())))
    srs = {real: {"due": yesterday}, "gone/lesson#ex-removed": {"due": yesterday}}
    progress = P.normalise({"srs": srs})
    app_module.write_json(app_module.PROGRESS_FILE, progress)
    assert client.get("/api/srs/due").json()["items"] == [real]


@pytest.mark.parametrize(
    "text, verdict",
    [
        ("To reach a hire you must explain trade-offs.\nVerdict: lean no hire", "lean no hire"),
        ("**Verdict:** strong hire", "strong hire"),
        ("Verdict: No. You did not test edge cases.", "no hire"),
        ("Verdict: yes", "hire"),
        ("Good effort. Keep practising.", None),
    ],
)
def test_mock_verdict_is_the_final_one(text, verdict):
    assert app_module.verdict_of([{"role": "assistant", "content": text}]) == verdict
