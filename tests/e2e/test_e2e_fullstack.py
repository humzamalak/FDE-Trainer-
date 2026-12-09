"""Full-stack tests of every AI feature: browser -> app server -> a fake model -> back.

The other AI tests fake the app's own /api/tutor answers in the browser, so the server code between
the page and the model (prompts, history, streaming, JSON checks, verdicts, usage) is not in them.
Here nothing in the browser is faked: the app server calls a fake model (tests/e2e/fake_ai.py)
over HTTP, as Ollama or as the Claude API. Every test runs with three set-ups:
  local  - every feature on a local model (Ollama)
  api    - every feature on the Claude API
  mixed  - tutor and new exercises local, grading and mocks on the API (a common choice)

No real model and no internet are used. The user's own data/ folder and .env are not touched.
"""

from __future__ import annotations

import json
import re
import time

import pytest

pytest.importorskip("playwright.sync_api")
from fake_ai import EXERCISE, MODEL, FakeAI  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

PY = "01-python-from-zero"
WRITTEN = "14-weekly-customer-practice/01-what-problem-are-we-solving"
ANSWER = "First I ask what happens today, who does the work, how often, and what a good result looks like for them. " * 2

SETUPS = {
    "local": {"AI_BACKEND": "local"},
    "api": {"AI_BACKEND": "api"},
    "mixed": {
        "AI_BACKEND": "api",
        "AI_BACKEND_TUTOR": "local",
        "AI_BACKEND_GENERATE": "local",
        "AI_BACKEND_GRADING": "api",
        "AI_BACKEND_MOCK": "api",
    },
}
BACKEND = {  # setup -> feature -> the backend the fake model must see
    "local": dict.fromkeys(("tutor", "grading", "mock", "generate"), "local"),
    "api": dict.fromkeys(("tutor", "grading", "mock", "generate"), "api"),
    "mixed": {"tutor": "local", "generate": "local", "grading": "api", "mock": "api"},
}


# One fake model for the whole file. It must run before the app starts, so the app gets its address.
FAKE = FakeAI().start()
COMMON = {
    "LOCAL_BASE_URL": FAKE.url,
    "LOCAL_MODEL": MODEL,
    "ANTHROPIC_API_KEY": "sk-ant-api03-fake-key-for-tests",
    "ANTHROPIC_BASE_URL": FAKE.url,
    "MONTHLY_BUDGET_USD": "0",
}
pytestmark = pytest.mark.parametrize(
    "server", [{**COMMON, **env, "FDE_TEST_SETUP": name} for name, env in SETUPS.items()], ids=list(SETUPS), indirect=True
)


@pytest.fixture(scope="module")
def fake():
    yield FAKE


@pytest.fixture
def app(server):
    return {**server, "setup": server["env"]["FDE_TEST_SETUP"]}


@pytest.fixture
def page(browser, app, fake):
    fake.reset()
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.set_default_timeout(60000)
    blocked: list[str] = []

    def guard(route):
        if route.request.url.startswith(app["url"]):
            return route.continue_()
        blocked.append(route.request.url)
        return route.abort()

    context.route("**/*", guard)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(app["url"] + "/#/playground")
    pg.wait_for_selector("#main .CodeMirror")
    yield pg
    context.close()
    assert not errors, f"JavaScript errors: {errors}"
    assert not blocked, f"The app tried to load from the internet: {blocked}"
    log = app["log"].read_text(errors="replace")
    # On Windows, asyncio logs a harmless traceback when the browser closes a connection
    # (proactor_events _call_connection_lost, WinError 10054). It is not an error of the app.
    server_errors = [t for t in log.split("Traceback (most recent call last):")[1:] if "_call_connection_lost" not in t]
    assert not server_errors, "The server had an error:\nTraceback" + server_errors[0][:3000]


def read_data(app, name, default=None):
    path = app["data"] / name
    for _ in range(20):
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
        except (OSError, json.JSONDecodeError):
            time.sleep(0.05)
    raise AssertionError(f"cannot read {name}")


def wait_data(page, app, name, ready, default=None):
    data = None
    for _ in range(150):
        data = read_data(app, name, default)
        try:
            if ready(data):
                return data
        except (KeyError, IndexError, TypeError):
            pass
        page.wait_for_timeout(100)
    raise AssertionError(f"{name} did not reach the expected state: {str(data)[:600]}")


def open_lesson(page, app, lesson_id):
    with page.expect_response(lambda r: "/api/chats/" in r.url):
        page.goto(f"{app['url']}/#/lesson/{lesson_id}")
    page.locator('article [data-point="mark-done"]').wait_for()


def ask(page, text):
    if not page.locator("#tutor").is_visible():
        page.click("#tutorToggle")
    page.locator("#tutorInput").fill(text)
    page.locator("#tutorInput").press("Enter")


def replies(page):
    return page.locator("#tutorLog .msg.assistant")


def requests_for(fake, backend):
    return [r for r in fake.requests if r.backend == backend]


# ---------- the tutor ----------


def test_tutor_answer_comes_from_the_model_with_the_lesson_and_the_history(page, app, fake):
    lesson = f"{PY}/05-lists"
    open_lesson(page, app, lesson)
    ask(page, "How do lists work?")
    first = replies(page).last
    first.locator("li", has_text="two").wait_for()
    assert "Fake reply 1" in first.inner_text() and first.locator("em").count() == 1  # Markdown, drawn
    ask(page, "And how do I add an item?")
    expect(replies(page)).to_have_count(2)
    expect(replies(page).last).to_contain_text("Fake reply 2", timeout=60000)

    assert len(fake.requests) == 2
    one, two = fake.requests
    assert {one.backend, two.backend} == {BACKEND[app["setup"]]["tutor"]}
    assert "Lists" in one.system  # the lesson is in the prompt
    assert one.last == "How do lists work?"
    assert [m["role"] for m in two.messages] == ["user", "assistant", "user"]
    assert two.messages[1]["content"].startswith("Fake reply 1")

    chats = wait_data(page, app, "chats.json", lambda d: len(d[lesson]) == 4)
    assert chats[lesson][2]["content"] == "And how do I add an item?"
    with page.expect_response(lambda r: "/api/chats/" in r.url):
        page.reload()  # the chat comes back
    page.locator('article [data-point="mark-done"]').wait_for()
    if not page.locator("#tutor").is_visible():
        page.click("#tutorToggle")
    replies(page).filter(has_text="Fake reply 2").wait_for()
    usage = read_data(app, "usage.json", {})
    assert usage, "the calls were not counted in usage.json"


def test_tutor_when_the_model_is_down_says_so_and_works_again_after(page, app, fake):
    open_lesson(page, app, f"{PY}/04-loops")
    fake.down = True
    ask(page, "What is a loop?")
    error = replies(page).last
    expect(error).to_contain_text(re.compile("error", re.I))
    fake.down = False
    ask(page, "What is a loop, again?")
    replies(page).filter(has_text="Fake reply").wait_for()
    assert page.locator("#tutorInput").is_enabled()


def test_tutor_stop_ends_a_slow_reply_and_the_next_question_works(page, app, fake):
    open_lesson(page, app, f"{PY}/08-errors-and-debugging")
    fake.delay = 0.3
    fake.reply = lambda req: "word " * 200 if "long" in req.last else "Short answer."
    ask(page, "Give me a long answer")
    replies(page).last.filter(has_text="word").wait_for()
    page.get_by_role("button", name="Stop").click()
    page.wait_for_timeout(500)
    text = replies(page).last.inner_text()
    assert text.count("word") < 200
    fake.delay = 0
    ask(page, "Now a short one")
    replies(page).filter(has_text="Short answer.").wait_for()


# ---------- graded written task ----------


def test_written_task_is_graded_by_the_model_against_the_rubric(page, app, fake):
    key = f"{WRITTEN}#wr-the-first-five-questions"
    open_lesson(page, app, WRITTEN)
    card = page.locator(".block-card").filter(has_text="The first five questions")
    card.locator("textarea").fill(ANSWER)
    card.get_by_role("button", name="Submit for grading").click()
    # The grade streams in: wait for its last line, not only its first.
    card.locator(".feedback li", has_text="Ask for a number next time.").wait_for()
    assert card.locator(".feedback li").count() == 2 and "Score: 7/10" in card.locator(".feedback").inner_text()
    saved = wait_data(page, app, "progress.json", lambda p: p["written"][key]["feedback"])["written"][key]
    assert saved["answer"] == ANSWER and saved["feedback"].startswith("Score: 7/10")

    req = fake.requests[-1]
    assert req.backend == BACKEND[app["setup"]]["grading"]
    assert "Rubric" in req.system or "Rubric" in req.last
    assert req.last.endswith(ANSWER.strip()) or ANSWER.strip() in req.last


# ---------- new exercise ----------


def test_new_exercise_is_made_by_the_model_checked_shown_and_solved(page, app, fake):
    lesson = f"{PY}/02-strings"
    open_lesson(page, app, lesson)
    panel = page.locator(".practice .card").filter(has_text="Unlimited exercises")
    panel.get_by_role("button", name="New exercise").click()
    panel.get_by_text("New exercise ready").wait_for(timeout=120000)
    card = panel.locator(".block-card")
    assert EXERCISE["title"] in card.locator(".block-head").inner_text()
    req = fake.requests[-1]
    assert req.backend == BACKEND[app["setup"]]["generate"] and req.json_schema is not None
    saved = wait_data(page, app, "generated.json", lambda d: len(d[lesson]) == 1)[lesson][0]
    assert saved["solution"] == EXERCISE["solution"] and saved["verified"] is True

    page.evaluate(
        "(code) => document.querySelector('.practice .block-card .CodeMirror').CodeMirror.setValue(code)", EXERCISE["solution"]
    )
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=60000)
    wait_data(page, app, "progress.json", lambda p: p["exercises"][saved["id"]]["passed"] is True)


def test_new_exercise_when_the_model_writes_bad_json_asks_again_then_says_so(page, app, fake):
    lesson = f"{PY}/03-conditions"
    fake.reply = lambda req: "Sure! Here is your exercise: {not json" if req.json_schema is not None else "x"
    open_lesson(page, app, lesson)
    panel = page.locator(".practice .card").filter(has_text="Unlimited exercises")
    panel.get_by_role("button", name="New exercise").click()
    status = panel.get_by_role("status").first
    expect(status).to_contain_text(re.compile("could not|error|not valid", re.I), timeout=120000)
    assert panel.locator(".block-card").count() == 0
    assert panel.get_by_role("button", name="New exercise").is_enabled()
    assert not (read_data(app, "generated.json", {}) or {}).get(lesson)


# ---------- mock interviews ----------


def test_mock_interview_uses_a_bank_scenario_and_the_verdict_and_gaps_are_read(page, app, fake):
    page.goto(app["url"] + "/#/mock/behavioural")
    page.get_by_role("button", name="Start", exact=True).click()
    log = page.locator("#main .chat-log")
    log.locator(".msg.assistant", has_text="Fake reply 1").wait_for()
    first = fake.requests[-1]
    assert first.backend == BACKEND[app["setup"]]["mock"]
    assert "Use this scenario and no other" in first.system

    for i, answer in enumerate(["I owned the outage review.", "I told the customer the same day."]):
        page.get_by_label("Your answer").fill(answer)
        page.get_by_label("Your answer").press("Enter")
        log.locator(".msg.assistant", has_text=f"Fake reply {i + 2}").wait_for()
    page.get_by_role("button", name="Get feedback").click()
    log.locator(".msg.assistant", has_text="Verdict: lean hire").wait_for()
    assert fake.requests[-1].system == first.system  # the same scenario all the way through

    mocks = wait_data(page, app, "mocks.json", lambda d: any(m["verdict"] == "lean hire" for m in d.values()))
    mock = next(m for m in mocks.values() if m["mode"] == "behavioural")
    assert mock["gaps"] == ["Test the edge cases first."] and mock["scenario_id"]
    assert len(mock["messages"]) == 8
    page.goto(app["url"] + "/#/mock")
    history = page.locator("table.history tbody tr").filter(has_text="Behavioural").first
    expect(history).to_contain_text("lean hire")


def test_long_mock_still_sends_the_problem_statement(page, app, fake):
    """After many turns the interviewer must still see its first message (the problem)."""
    count = iter(range(1, 100))
    fake.reply = lambda req: (
        "PROBLEM: design a rate limiter for a bank API. " + "Detail. " * 80
        if len(req.messages) == 1
        else f"Turn {next(count)}. " + "More words. " * 60
    )
    page.goto(app["url"] + "/#/mock/design-interviewer")
    page.get_by_role("button", name="Start", exact=True).click()
    log = page.locator("#main .chat-log")
    log.locator(".msg.assistant", has_text="PROBLEM:").wait_for()
    for i in range(14):
        page.get_by_label("Your answer").fill(f"Answer {i}: " + "I would add a token bucket per client. " * 8)
        page.get_by_label("Your answer").press("Enter")
        log.locator(".msg.assistant", has_text=f"Turn {i + 1}.").wait_for()
    last = fake.requests[-1]
    seen = last.system + "\n".join(m["content"] for m in last.messages)
    assert "PROBLEM: design a rate limiter" in seen
    assert "Answer 13:" in last.last  # and the newest answer
    assert last.messages[0]["role"] == "user" and last.messages[-1]["role"] == "user"
    roles = [m["role"] for m in last.messages]
    assert all(a != b for a, b in zip(roles, roles[1:], strict=False)), f"roles must alternate: {roles}"


# ---------- settings and usage ----------


def test_settings_shows_every_feature_ready_and_the_local_model(page, app, fake):
    page.goto(app["url"] + "/#/settings")
    page.locator("h1", has_text="Settings").wait_for()
    main = page.locator("#main")
    expect(main).not_to_contain_text("Add an Anthropic API key in Settings")
    expect(main).not_to_contain_text("Choose a local model in Settings")
    if app["setup"] != "api":
        expect(main).to_contain_text(MODEL)
    # The AI buttons in a lesson are on.
    open_lesson(page, app, f"{PY}/01-values-and-variables")
    panel = page.locator(".practice .card").filter(has_text="Unlimited exercises")
    assert panel.get_by_role("button", name="New exercise").is_enabled()


def test_model_that_stops_in_the_middle_of_a_reply_gives_a_clear_error(page, app, fake):
    """The model server crashes half way through a reply (for example out of graphics memory)."""
    open_lesson(page, app, f"{PY}/09-files-json-csv")
    fake.cut = True
    ask(page, "Tell me about files, at length please")
    reply = replies(page).last
    expect(reply).to_contain_text(re.compile("error", re.I))
    fake.cut = False
    ask(page, "Try again")
    replies(page).filter(has_text="Fake reply").last.wait_for()
