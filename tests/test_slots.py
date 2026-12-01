"""Save slots (three profiles), the reset backups and the atomic writes."""

import json

import pytest
from fastapi.testclient import TestClient

import server.app as app_module
from server import config, settings, slots


@pytest.fixture
def c(tmp_path, monkeypatch):
    """A client whose data folder and learner profile are in a temporary folder, slot 1 in use."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "PROFILE_FILE", tmp_path / "learner_profile.md")
    monkeypatch.setattr(app_module, "BASE_PROFILE_FILE", tmp_path / "learner_profile.md")
    for name in ("ACTIVE_SLOT", "DATA_DIR", "PROGRESS_FILE", "CHATS_FILE", "GENERATED_FILE", "MOCKS_FILE"):
        monkeypatch.setattr(app_module, name, getattr(app_module, name))  # put back after the test
    app_module.use_slot(1)
    yield TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})


def lesson(c, key):
    assert c.post("/api/progress", json={"section": "lessons", "key": key, "value": "2026-12-01"}).status_code == 200


def test_slot_1_uses_the_old_places(c, tmp_path):
    lesson(c, "a/one")
    assert json.loads((tmp_path / "progress.json").read_text())["lessons"] == {"a/one": "2026-12-01"}
    body = c.get("/api/slots").json()
    assert body["active"] == 1
    assert [s["name"] for s in body["slots"]] == ["Profile 1", "Profile 2", "Profile 3"]
    assert body["slots"][0]["lessons_done"] == 1 and body["slots"][1]["empty"]


def test_slots_keep_data_apart(c, tmp_path):
    lesson(c, "a/one")
    c.post("/api/settings", json={"profile": "- Goal: slot one"})
    assert c.post("/api/slots/switch", json={"slot": 2}).json()["active"] == 2
    assert c.get("/api/progress").json()["lessons"] == {}
    assert c.get("/api/settings").json()["profile"] == ""  # slot 2 has its own learner profile
    lesson(c, "b/two")
    c.post("/api/settings", json={"profile": "- Goal: slot two"})
    assert (tmp_path / "slots" / "2" / "progress.json").exists()
    assert (tmp_path / "slots" / "2" / "learner_profile.md").read_text().startswith("- Goal: slot two")
    c.post("/api/slots/switch", json={"slot": 1})
    assert c.get("/api/progress").json()["lessons"] == {"a/one": "2026-12-01"}
    assert c.get("/api/settings").json()["profile"].startswith("- Goal: slot one")
    # The active slot is saved: a restart reads it from data/slots.json.
    c.post("/api/slots/switch", json={"slot": 3})
    assert slots.read_index()["active"] == 3


def test_a_tab_of_another_slot_cannot_save(c):
    c.post("/api/slots/switch", json={"slot": 2})
    stale = c.post("/api/progress", json={"section": "lessons", "key": "x/y", "value": "2026-12-01"}, headers={"X-FDE-Slot": "1"})
    assert stale.status_code == 409 and "Reload" in stale.json()["detail"]
    assert c.get("/api/progress").json()["lessons"] == {}
    assert c.get("/api/slots", headers={"X-FDE-Slot": "1"}).status_code == 200  # the picker still works
    ok = c.post("/api/progress", json={"section": "lessons", "key": "x/y", "value": "1"}, headers={"X-FDE-Slot": "2"})
    assert ok.status_code == 200


def test_rename_clear_and_bad_slot(c, tmp_path):
    named = c.post("/api/slots/rename", json={"slot": 2, "name": "  Sister\x07 " + "x" * 60}).json()
    assert named["slots"][1]["name"] == ("Sister " + "x" * 60)[:40]
    c.post("/api/slots/switch", json={"slot": 2})
    lesson(c, "b/two")
    assert c.post("/api/slots/clear", json={"slot": 2}).status_code == 400  # in use
    c.post("/api/slots/switch", json={"slot": 1})
    cleared = c.post("/api/slots/clear", json={"slot": 2}).json()
    assert cleared["slots"][1]["empty"] and cleared["slots"][1]["name"] == "Profile 2"
    moved = tmp_path / cleared["moved_to"]
    assert json.loads((moved / "progress.json").read_text())["lessons"] == {"b/two": "2026-12-01"}  # kept, not deleted
    assert c.post("/api/slots/clear", json={"slot": 3}).json()["moved_to"] is None
    assert c.post("/api/slots/switch", json={"slot": 4}).status_code == 400
    assert c.post("/api/slots/rename", json={"slot": 0, "name": "x"}).status_code == 400


def test_damaged_slots_file_gives_slot_1(c, tmp_path):
    (tmp_path / "slots.json").write_text('{"active": 7, "names": [1]}')
    assert slots.read_index() == {"active": 1, "names": {"1": "", "2": "", "3": ""}}
    (tmp_path / "slots.json").write_text("{not json")
    assert slots.read_index()["active"] == 1


def test_page_knows_its_slot(c):
    assert '<meta name="fde-slot" content="1">' in c.get("/").text
    c.post("/api/slots/switch", json={"slot": 3})
    assert '<meta name="fde-slot" content="3">' in c.get("/").text
    assert c.get("/api/export").json()["slot"] == 3


def test_second_reset_keeps_the_first_backup(c, tmp_path):
    lesson(c, "a/one")
    c.post("/api/reset")
    lesson(c, "a/two")
    c.post("/api/reset")
    assert json.loads((tmp_path / "progress.backup.json").read_text())["lessons"] == {"a/two": "2026-12-01"}
    older = list(tmp_path.glob("progress.backup-*.json"))
    assert len(older) == 1 and json.loads(older[0].read_text())["lessons"] == {"a/one": "2026-12-01"}


def test_atomic_writes_leave_no_temporary_files(c, tmp_path):
    lesson(c, "a/one")
    settings.write_env({"MONTHLY_BUDGET_USD": "5"}, tmp_path / ".env")
    settings.save_profile("- Goal: FDE")
    assert (tmp_path / ".env").read_text() == "MONTHLY_BUDGET_USD=5\n"
    assert not list(tmp_path.glob("*.tmp"))
