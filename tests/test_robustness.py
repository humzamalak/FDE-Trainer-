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


# ---------- damaged data files (the e2e review of November 2026) ----------


@pytest.fixture
def data(client, tmp_path, monkeypatch):
    """The data folder of `client`, also for usage.json, with an empty list of set-aside files."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DAMAGED", [])
    return tmp_path


@pytest.mark.parametrize("content", [b"{cut off", b"", b"[1, 2]", b"\xff\xfe\x00not text", b'"a string"'])
@pytest.mark.parametrize("name", ["progress.json", "chats.json", "generated.json", "mocks.json", "usage.json"])
def test_damaged_data_file_is_set_aside_once_and_every_page_answers(client, data, name, content):
    (data / name).write_bytes(content)
    for path in ("/api/progress", "/api/stats", "/api/today", "/api/review", "/api/mocks", "/api/chats/general"):
        assert client.get(path).status_code == 200, path
    assert client.get("/api/usage").json()["cost"] == 0
    assert client.get("/api/export").status_code == 200
    copies = [p for p in data.iterdir() if p.name.startswith(name.removesuffix(".json") + ".damaged-")]
    assert len(copies) == 1 and copies[0].read_bytes() == content  # nothing is lost, and it is copied once
    assert client.get("/api/stats").json()["set_aside"] == [copies[0].name]  # the dashboard shows this
    # The next save writes a new file; the copy stays.
    assert client.post("/api/progress", json={"section": "lessons", "key": "a/b", "value": "2026-11-30"}).status_code == 200
    assert copies[0].read_bytes() == content


def test_set_aside_file_is_still_reported_after_a_restart(client, data, monkeypatch):
    (data / "progress.json").write_bytes(b"{cut off")
    name = client.get("/api/stats").json()["set_aside"][0]
    monkeypatch.setattr(config, "DAMAGED", [])  # a restart: the list in memory is empty again
    assert client.get("/api/stats").json()["set_aside"] == [name]
    (data / name).unlink()  # the learner looked at the file and deleted it
    assert client.get("/api/stats").json()["set_aside"] == []


def test_two_damaged_files_in_the_same_second_are_both_kept(data):
    path = data / "mocks.json"
    for content in (b"[1]", b"[2]"):
        path.write_bytes(content)
        assert config.load_json(path, {}) == {}
    assert sorted(p.read_bytes() for p in data.iterdir()) == [b"[1]", b"[2]"]
    assert len(config.DAMAGED) == 2


def test_wrong_types_inside_good_files_are_left_out_not_fatal(client, data):
    real = next(iter(sorted(app_module.CONTENT.srs_ids())))
    progress = {
        "lessons": {"a/b": "2026-11-01"},
        "srs": {real: "tomorrow", "x": {"due": 5}, "ok": {"due": "2026-01-01"}},
        "exercises": {real: "yes"},
        "written": {"w": 3},
        "activity": {"2026-11-01": "many"},
        "applications": ["not a row", {"company": "Acme"}],
    }
    app_module.write_json(app_module.PROGRESS_FILE, progress)
    app_module.write_json(app_module.MOCKS_FILE, {"m1": 7, "m2": {"started": 5}, "m3": {"started": "2026-11-01", "messages": []}})
    app_module.write_json(app_module.GENERATED_FILE, {"a/b": "x", "c/d": [1, {"title": "no id"}]})
    (data / "usage.json").write_text('{"2026-11": 5}', encoding="utf-8")
    for path in (
        "/api/progress",
        "/api/stats",
        "/api/today",
        "/api/review",
        "/api/srs/due",
        "/api/mocks",
        "/api/generated",
        "/api/usage",
    ):
        assert client.get(path).status_code == 200, path
    saved = client.get("/api/progress").json()
    assert saved["lessons"] == {"a/b": "2026-11-01"} and list(saved["srs"]) == ["ok"]
    assert [row["company"] for row in saved["applications"]] == ["Acme"]
    assert [m["started"] for m in client.get("/api/mocks").json()["items"]] == ["2026-11-01"]  # only the good mock
    assert not config.DAMAGED  # the files are good JSON objects: nothing is set aside


# ---------- the job tracker: one row per save ----------


def test_job_tracker_rows_are_saved_one_by_one_so_two_tabs_keep_both(client):
    save(client, "applications", "row-a", {"company": "Tab A", "stage": "To apply"})
    rows = save(client, "applications", "row-b", {"company": "Tab B"})["applications"]  # a tab that never saw row-a
    assert [(r["id"], r["company"]) for r in rows] == [("row-a", "Tab A"), ("row-b", "Tab B")]
    rows = save(client, "applications", "row-a", {"company": "Tab A Ltd"})["applications"]
    assert [r["company"] for r in rows] == ["Tab A Ltd", "Tab B"]  # changed in place, the order stays
    rows = save(client, "applications", "row-a", None)["applications"]
    assert [r["id"] for r in rows] == ["row-b"]
    assert save(client, "applications", "no-such-row", None)["applications"] == rows  # deleted in another tab: not an error
    bad = client.post("/api/progress", json={"section": "applications", "key": "row-c", "value": ["a list"]})
    assert bad.status_code == 400


def test_job_tracker_rows_from_an_older_version_get_an_id(client):
    rows = save(client, "applications", None, [{"company": "Old 1"}, {"company": "Old 2", "id": "keep"}, {"id": "keep"}])[
        "applications"
    ]
    again = client.get("/api/progress").json()["applications"]
    ids = [r["id"] for r in again]
    assert len(set(ids)) == 3 and ids[1] == "keep" and all(ids)
    assert [r["id"] for r in client.get("/api/progress").json()["applications"]] == ids  # the ids do not change again
    assert len(rows) == 3


def test_import_cleans_chats_and_mocks_like_a_save(client):
    data = {
        "app": "fde-trainer",
        "chats": {"c1": [{"role": "user", "content": 5}, {"role": "system", "content": "x"}, "bad"], "c2": ["bad"]},
        "mocks": {
            "good-1": {
                "id": "other",
                "mode": "behavioural",
                "started": "2026-12-01T10:00",
                "verdict": "<b>",
                "messages": [{"role": "assistant", "content": "Verdict: lean hire"}, {"role": "tool", "content": "x"}],
            },
            "bad id/..": {"mode": "behavioural", "started": "2026-12-01T10:00", "messages": []},
        },
    }
    added = client.post("/api/import", json={"data": data}).json()["added"]
    assert added["chats"] == 1 and added["mocks"] == 1
    assert client.get("/api/chats/c1").json()["messages"] == [{"role": "user", "content": "5"}]
    mock = client.get("/api/mocks/good-1").json()
    assert mock["id"] == "good-1"  # the page opens a mock by this id
    assert mock["verdict"] == "lean hire"  # worked out again, not taken from the file
    assert mock["messages"] == [{"role": "assistant", "content": "Verdict: lean hire"}]


def test_page_token_only_for_a_page_load_and_worker_policy(client):
    plain = TestClient(app_module.app)
    assert config.API_TOKEN in plain.get("/", headers={"Sec-Fetch-Dest": "document"}).text
    page = plain.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "script-src 'self' 'sha256-" in page.headers["content-security-policy"]
    # Exercise code in a worker can fetch("/"): it must not get the token from the HTML.
    stolen = plain.get("/", headers={"Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin"})
    assert stolen.status_code == 403 and config.API_TOKEN not in stolen.text
    for worker in app_module.WORKER_SCRIPTS:
        assert "connect-src 'self'" in plain.get(worker).headers["content-security-policy"]
