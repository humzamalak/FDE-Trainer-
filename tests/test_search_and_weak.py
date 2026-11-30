"""Lesson search (Ctrl+K), weak spots on the Today page, and the exercise IDs in the curriculum."""

from pathlib import Path

from fastapi.testclient import TestClient

import server.app as app_module
from server import config
from server.content import Content
from server.search import LessonSearch, stem, words
from server.stats import weak_topics

ROOT = Path(__file__).resolve().parent.parent
CONTENT = Content(ROOT / "content")
SEARCH = LessonSearch(CONTENT)
client = TestClient(app_module.app, headers={"X-FDE-Token": config.API_TOKEN})


def titles(query: str) -> list[str]:
    return [r["title"] for r in SEARCH.search(query)]


def test_stem_and_words():
    assert stem("dictionaries") == "dictionary"
    assert stem("classes") == "class" and stem("class") == "class"
    assert stem("joins") == "join" and stem("status") == "status"
    assert words("The SQL JOINs") == ["sql", "join"]


def test_search_finds_the_lesson_by_its_title_first():
    assert titles("dictionary")[0] == "Dictionaries and sets"
    assert titles("classes")[0] == "Classes and dataclasses"
    assert titles("sql join")[0] == "JOINs"


def test_search_finds_words_in_the_text_and_half_typed_words():
    assert "Vectors, dot products and embeddings" in titles("cosine")
    assert titles("regula")[0] == "Regular expressions"  # the last word may be half typed


def test_search_gives_a_snippet_and_the_track():
    result = SEARCH.search("cosine")[0]
    assert "cosine" in result["snippet"].lower() and result["track"]


def test_empty_or_unknown_query_finds_nothing():
    assert SEARCH.search("") == [] and SEARCH.search("   ") == [] and SEARCH.search("zzqxw") == []


def test_search_endpoint():
    res = client.get("/api/search", params={"q": "pandas"})
    assert res.status_code == 200
    assert res.json()["results"][0]["title"] == "pandas for customer data"
    assert client.get("/api/search").json() == {"results": []}


def test_weak_topics_rank_lessons_by_trouble():
    loops = "01-python-from-zero/04-loops"
    strings = "01-python-from-zero/02-strings"
    progress = {
        "exercises": {
            f"{loops}#ex-sum-of-even-numbers": {"passed": False, "code": "x"},
            f"{loops}#ex-count-the-vowels": {"passed": True, "assisted": True},
            f"{strings}#ex-a": {"passed": True},  # a clean pass is not a weakness
        },
        "quizzes": {f"{strings}#q-1/0": False, f"{strings}#q-1/1": True},
        "srs": {f"card:{strings}#cards-1/0": {"last": "2026-11-20", "quality": 1}},
        "written": {},
    }
    weak = weak_topics(progress, CONTENT)
    assert [w["lesson_id"] for w in weak] == [loops, strings]  # 3 + 2 = 5 points against 2 + 1 = 3
    assert weak[0]["reasons"] == ["1 exercise not passed yet", "1 passed only with the solution open"]
    assert "1 forgotten in a review" in weak[1]["reasons"]


def test_weak_topics_ignore_untouched_and_unknown_lessons():
    assert weak_topics({}, CONTENT) == []
    assert weak_topics({"exercises": {"no-such/lesson#ex-x": {"passed": False}}}, CONTENT) == []


def test_curriculum_lists_each_lessons_exercises():
    tracks = client.get("/api/curriculum").json()["tracks"]
    lesson = next(x for t in tracks for x in t["lessons"] if x["id"] == "01-python-from-zero/04-loops")
    assert "01-python-from-zero/04-loops#ex-sum-of-even-numbers" in lesson["exercises"]


def test_today_has_weak_spots():
    assert "weak" in client.get("/api/today").json()
