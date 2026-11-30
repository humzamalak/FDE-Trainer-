"""Tests for the daily session and honest scores: scheduled flashcards, the daily cap, the Today
page, clean passes on the skill map, wrong quiz answers, the scenario bank, mock gaps and
model answers."""

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

import server.app as app_module
from server import config, scenarios, tutor
from server import progress as P
from server.content import Content, parse_lesson
from server.stats import compute_stats, mock_gaps, review_items, skill_map

ROOT = Path(__file__).resolve().parent.parent
CONTENT = Content(ROOT / "content")
TODAY = date(2026, 11, 26)
LESSON = "10-decomposition/01-the-decomposition-method"


def _client(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "DATA_DIR", tmp_path)
    for name, file in [
        ("PROGRESS_FILE", "progress.json"),
        ("CHATS_FILE", "chats.json"),
        ("GENERATED_FILE", "generated.json"),
        ("MOCKS_FILE", "mocks.json"),
    ]:
        monkeypatch.setattr(app_module, name, tmp_path / file)
    return TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})


# ---------- flashcards of a completed lesson are scheduled ----------


def test_completed_lesson_schedules_all_its_cards():
    cards = CONTENT.card_ids()[LESSON]
    progress = P.normalise({"lessons": {LESSON: "2026-11-20T10:00:00"}})
    progress["srs"][cards[0]] = {"reps": 2, "interval": 6, "ease": 2.5, "due": "2026-12-01", "last": "2026-11-25"}
    assert P.schedule_cards(progress, CONTENT.card_ids(), TODAY)
    assert set(cards) <= set(progress["srs"])
    assert progress["srs"][cards[0]]["due"] == "2026-12-01"  # a card you rated keeps its schedule
    assert progress["srs"][cards[1]]["due"] == TODAY.isoformat()  # an old lesson: due now, not in the past
    assert not P.schedule_cards(progress, CONTENT.card_ids(), TODAY)  # the second run adds nothing
    fresh = P.normalise({"lessons": {LESSON: TODAY.isoformat()}})
    P.schedule_cards(fresh, CONTENT.card_ids(), TODAY)
    assert fresh["srs"][cards[1]]["due"] == (TODAY + timedelta(days=1)).isoformat()  # completed today: due tomorrow
    assert P.review(fresh["srs"][cards[1]], 4, TODAY)["interval"] == 1  # a scheduled card reviews like a new one


def test_a_lesson_not_completed_schedules_nothing():
    progress = P.normalise({"lessons": {}})
    assert not P.schedule_cards(progress, CONTENT.card_ids(), TODAY)
    assert progress["srs"] == {}


# ---------- the daily cap ----------


def _due(n_cards: int, n_exercises: int) -> dict:
    progress = P.normalise({})
    for i in range(n_cards):
        progress["srs"][f"card:a/b#cards-x/{i}"] = {
            "due": (TODAY - timedelta(days=n_cards - i)).isoformat(),
            "last": "2026-01-01",
        }
    for i in range(n_exercises):
        progress["srs"][f"a/b#ex-{i}"] = {"due": TODAY.isoformat(), "last": "2026-01-01"}
    return progress


def test_daily_queue_is_cut_to_the_cap_most_overdue_first():
    queue = P.daily_queue(_due(P.DAILY_CONCEPTS + 12, P.DAILY_DRILLS + 3), TODAY)
    assert len(queue["concepts"]) == P.DAILY_CONCEPTS
    assert queue["concepts"][0] == "card:a/b#cards-x/0"  # the most overdue
    assert queue["waiting_concepts"] == 12
    assert len(queue["drills"]) == P.DAILY_DRILLS
    assert queue["waiting_drills"] == 3


def test_reviews_done_today_count_against_the_cap():
    progress = _due(P.DAILY_CONCEPTS + 5, 1)
    for i in range(10):  # ten cards already reviewed today
        progress["srs"][f"card:a/b#cards-done/{i}"] = {"due": "2026-12-05", "last": TODAY.isoformat()}
    progress["srs"]["a/b#ex-done"] = {"due": "2026-12-05", "last": TODAY.isoformat()}
    queue = P.daily_queue(progress, TODAY)
    assert queue["done_concepts"] == 10
    assert len(queue["concepts"]) == P.DAILY_CONCEPTS - 10
    assert queue["done_drills"] == 1
    assert len(queue["drills"]) == 1


# ---------- honest scores ----------


def test_skill_map_counts_only_passes_without_the_solution():
    blocks = [b for b in CONTENT.lesson_data("01-python-from-zero/04-loops")["blocks"] if b["kind"] == "exercise"]
    progress = P.normalise({"lessons": {"01-python-from-zero/04-loops": "2026-11-20"}})
    progress["exercises"][blocks[0]["id"]] = {"passed": True, "code": "x"}
    progress["exercises"][blocks[1]["id"]] = {"passed": True, "code": "x", "assisted": True}
    coding = next(s for s in skill_map(progress, CONTENT) if s["skill"] == "coding")
    assert coding["exercises_passed"] == 1
    assert compute_stats(progress, CONTENT, TODAY)["totals"]["exercises_passed"] == 2  # the total still shows both


def test_merge_keeps_the_solution_mark_of_a_browser_pass():
    server = {"exercises": {"e": {"passed": False, "code": "s"}}}
    local = {"exercises": {"e": {"passed": True, "code": "l", "assisted": True}}}
    assert P.merge(server, local)["exercises"]["e"] == {"passed": True, "code": "s", "assisted": True}
    clean = {"exercises": {"e": {"passed": True, "code": "s"}}}
    assert "assisted" not in P.merge(clean, local)["exercises"]["e"]  # a clean pass on the server stays clean


def test_mock_results_count_on_the_skill_map():
    progress = P.normalise({"lessons": {lesson.id: "2026-11-20" for lesson in CONTENT.lessons.values()}})
    mocks = [
        {"id": "1", "mode": "customer-case", "started": "2026-11-20T10:00:00", "verdict": "hire"},
        {"id": "2", "mode": "client-roleplay", "started": "2026-11-21T10:00:00", "verdict": "no hire"},
        {"id": "3", "mode": "behavioural", "started": "2026-11-22T10:00:00", "verdict": None},
    ]
    customer = next(s for s in skill_map(progress, CONTENT, mocks) if s["skill"] == "customer")
    assert customer["mock_pass_rate"] == 50
    assert customer["score"] == 50  # the only evidence for this skill is the mocks
    assert next(s for s in skill_map(progress, CONTENT) if s["skill"] == "customer")["mock_pass_rate"] is None


def test_a_wrong_quiz_answer_comes_back_on_its_review_date_not_at_once():
    quiz = next(b for b in CONTENT.lesson_data(LESSON)["blocks"] if b["kind"] == "quiz")
    key = f"{quiz['id']}/0"
    progress = P.normalise({"quizzes": {key: False}})
    assert [q["key"] for q in review_items(progress, CONTENT, TODAY)["quizzes"]] == [key]  # old file: no review date
    progress["srs"][key] = P.review(None, 1, TODAY)  # answered wrongly today: due tomorrow
    result = review_items(progress, CONTENT, TODAY)
    assert result["quizzes"] == [] and result["due_quizzes"] == []
    tomorrow = review_items(progress, CONTENT, TODAY + timedelta(days=1))
    assert [q["key"] for q in tomorrow["due_quizzes"]] == [key]


# ---------- the scenario bank ----------

SKELETON_MODES = {
    "coding-interviewer",
    "debugging",
    "design-interviewer",
    "customer-case",
    "behavioural",
    "decomposition",
    "client-roleplay",
    "deep-dive",
}


def test_every_mock_type_has_scenarios_with_a_rubric():
    bank = scenarios.load()
    assert set(bank) == SKELETON_MODES == set(tutor.MODES) - {"tutor", "review"}
    ids = [s["id"] for items in bank.values() for s in items]
    assert len(ids) == len(set(ids))
    for mode, items in bank.items():
        assert len(items) >= 3, mode
        for s in items:
            assert s["title"] and s["brief"] and s["level"] in (1, 2, 3), s["id"]
            assert len(s["rubric"]) >= 4, s["id"]


def test_debugging_scenarios_hold_programs_that_parse():
    import ast

    for s in scenarios.load()["debugging"]:
        ast.parse(s["brief"].split("The program:\n", 1)[1])


def test_pick_gives_the_scenario_done_least_recently():
    bank = scenarios.load()["customer-case"]
    assert scenarios.pick("customer-case", [])["id"] == bank[0]["id"]
    mocks = [{"mode": "customer-case", "scenario_id": bank[0]["id"], "started": "2026-11-20T10:00:00"}]
    assert scenarios.pick("customer-case", mocks)["id"] == bank[1]["id"]
    mocks += [
        {"mode": "customer-case", "scenario_id": s["id"], "started": f"2026-11-2{i}T10:00:00"} for i, s in enumerate(bank[1:], 1)
    ]
    assert scenarios.pick("customer-case", mocks)["id"] == bank[0]["id"]  # all done: the oldest comes again
    assert scenarios.pick("no-such-mode", []) is None


def test_scenario_goes_into_the_interviewer_prompt():
    scenario = scenarios.load()["customer-case"][0]
    text = tutor.build_system("customer-case", None, None, scenario=scenario)[0]["text"]
    assert scenario["hidden"][0] in text and scenario["rubric"][0] in text
    assert "Verdict: X" in text and "GAP: " in text
    assert scenario["brief"] not in tutor.build_system("customer-case", None, None)[0]["text"]


FEEDBACK = """Discovery: partly met. You asked about volume.
GAP: Ask for the success metric before you propose a solution.
- **GAP:** Summarise what you heard at least once.
To reach a hire you need more structure.
Verdict: lean no"""


def test_verdict_and_gaps_are_read_from_the_fixed_format():
    messages = [{"role": "user", "content": "FEEDBACK"}, {"role": "assistant", "content": FEEDBACK}]
    assert app_module.verdict_of(messages) == "lean no"  # not the "hire" in the sentence before
    assert scenarios.gaps_of(messages) == [
        "Ask for the success metric before you propose a solution.",
        "Summarise what you heard at least once.",
    ]
    assert app_module.verdict_of([{"role": "assistant", "content": "A clear lean hire for me."}]) == "lean hire"  # old format


def test_mock_saves_scenario_and_gaps_and_today_shows_them(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    scenario = client.get("/api/mocks/scenario", params={"mode": "customer-case"}).json()["scenario"]
    assert set(scenario) == {"id", "title", "level"}  # the hidden facts and the rubric stay on the server
    body = {
        "mode": "customer-case",
        "started": "2026-11-26T10:00:00",
        "scenario_id": scenario["id"],
        "messages": [{"role": "user", "content": "Hello"}, {"role": "assistant", "content": FEEDBACK}],
    }
    assert client.put("/api/mocks/m1", json=body).json()["verdict"] == "lean no"
    saved = client.get("/api/mocks/m1").json()
    assert saved["scenario_id"] == scenario["id"] and len(saved["gaps"]) == 2
    assert client.get("/api/mocks/scenario", params={"mode": "customer-case"}).json()["scenario"]["id"] != scenario["id"]

    today = client.get("/api/today").json()
    assert [g["key"] for g in today["gaps"][0]["gaps"]] == ["gap:m1/0", "gap:m1/1"]
    client.post("/api/progress", json={"section": "checklists", "key": "gap:m1/0", "value": True})
    assert [g["key"] for g in client.get("/api/review").json()["gaps"][0]["gaps"]] == ["gap:m1/1"]


def test_mock_gaps_leave_out_ticked_gaps_and_mocks_without_gaps():
    mocks = [
        {"id": "a", "mode": "debugging", "started": "2026-11-20", "gaps": ["x", "y"]},
        {"id": "b", "mode": "debugging", "started": "2026-11-21"},
    ]
    progress = P.normalise({"checklists": {"gap:a/0": True, "gap:a/1": True}})
    assert mock_gaps(mocks, progress) == []
    assert len(mock_gaps(mocks, P.normalise({}))[0]["gaps"]) == 2


# ---------- the Today page ----------


def test_today_gives_scheduled_cards_the_cap_and_the_weekly_practice(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    empty = client.get("/api/today").json()
    assert empty["concepts"] == [] and empty["queue"]["drills"] == []
    assert empty["weekly"]["id"].startswith("14-weekly-customer-practice/01-") and not empty["weekly"]["done_this_week"]

    long_ago = (date.today() - timedelta(days=30)).isoformat()
    done = [lesson.id for lesson in CONTENT.lessons.values() if CONTENT.card_ids().get(lesson.id)][:8]
    for lesson_id in done:
        client.post("/api/progress", json={"section": "lessons", "key": lesson_id, "value": long_ago})
    today = client.get("/api/today").json()
    assert len(today["concepts"]) == P.DAILY_CONCEPTS  # 8 lessons of cards, cut to the cap
    assert today["queue"]["waiting_concepts"] > 0
    assert {c["type"] for c in today["concepts"]} == {"card"}
    client.post("/api/srs", json={"item_id": today["concepts"][0]["key"], "quality": 4})
    after = client.get("/api/today").json()
    assert len(after["concepts"]) == P.DAILY_CONCEPTS - 1 and after["queue"]["done_concepts"] == 1

    weekly_id = empty["weekly"]["id"]
    client.post("/api/progress", json={"section": "lessons", "key": weekly_id, "value": date.today().isoformat()})
    weekly = client.get("/api/today").json()["weekly"]
    assert weekly["done_this_week"] and weekly["id"] != weekly_id  # one each week: the next waits


def test_weekly_track_is_marked_and_is_last():
    weekly = [t for t in CONTENT.tracks if t.weekly]
    assert [t.id for t in weekly] == ["14-weekly-customer-practice"] and CONTENT.tracks[-1] is weekly[0]
    assert all(lesson.minutes <= 15 for lesson in weekly[0].lessons) and len(weekly[0].lessons) >= 12
    assert next(t for t in CONTENT.curriculum() if t["id"] == weekly[0].id)["weekly"] is True


# ---------- model answers ----------


def test_written_block_parses_a_model_answer():
    text = ":::written Task\nDo it.\n--- rubric ---\n- A point\n--- model ---\nA good answer.\n\n```py\nx = 1\n```\n:::\n"
    block = parse_lesson(text, "t/l")["blocks"][0]
    assert block["rubric"] == "- A point" and block["model"].startswith("A good answer.") and "x = 1" in block["model"]


def test_every_written_task_has_a_rubric_and_a_model_answer():
    for block in CONTENT.all_exercises("written"):
        assert block.get("rubric"), block["id"]
        assert len(block.get("model") or "") > 150, block["id"]


def test_first_result_in_a_lesson_is_not_a_review_done_today():
    """Three exercises passed in a lesson are not "3 drills done": the due drill still shows today."""
    progress = _due(0, 1)
    for i in range(3):  # passed in a lesson today: each gets its first review date
        progress["srs"][f"a/b#ex-new-{i}"] = P.review(None, 4, TODAY)
    progress["srs"]["a/b#q-1/0"] = P.review(None, 1, TODAY)  # a quiz question answered in a lesson
    queue = P.daily_queue(progress, TODAY)
    assert (queue["done_concepts"], queue["done_drills"]) == (0, 0)
    assert len(queue["drills"]) == 1 and queue["waiting_drills"] == 0
    # The next result of the same item is a review, and counts.
    again = P.review({**progress["srs"]["a/b#q-1/0"], "last": "2026-01-01"}, 4, TODAY)
    assert "first" not in again
    progress["srs"]["a/b#q-1/0"] = again
    assert P.daily_queue(progress, TODAY)["done_concepts"] == 1
