"""End-to-end tests in a real browser (Playwright + Chromium).

They start the app on a free port with a temporary data folder, and block every
request that does not go to the app, to prove the app works offline.

Run:  python -m playwright install chromium   (once)
      python -m pytest tests/e2e
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

playwright = pytest.importorskip("playwright.sync_api")
ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    data_dir = tmp_path_factory.mktemp("data")
    port = _free_port()
    env = {
        **os.environ,
        "FDE_DATA_DIR": str(data_dir),
        "ANTHROPIC_API_KEY": "",
        "AI_BACKEND": "api",
        "CLICKY_AUTOSTART": "off",
        "FDE_ENV_FILE": str(data_dir / "test.env"),
        "FDE_PROFILE_FILE": str(data_dir / "profile.md"),
    }
    for name in ("AI_BACKEND_TUTOR", "AI_BACKEND_GRADING", "AI_BACKEND_MOCK", "AI_BACKEND_GENERATE"):
        env[name] = ""  # your own .env must not change what the tests see
    # Log to a file, not a pipe: nobody reads a pipe while the tests run, and once its
    # buffer fills (quickly on Windows) uvicorn blocks on its next access-log line.
    log_path = data_dir / "server.log"
    log = log_path.open("wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(f"{url}/api/health", timeout=1)
            break
        except OSError:
            time.sleep(0.1)
    else:
        proc.kill()
        log.close()
        pytest.fail("server did not start: " + log_path.read_text(errors="replace"))
    yield {"url": url, "data": data_dir}
    proc.terminate()
    proc.wait(timeout=10)
    log.close()


@pytest.fixture(scope="module")
def browser():
    with playwright.sync_playwright() as p:
        chrome = shutil.which("google-chrome") or shutil.which("chromium")
        try:
            b = p.chromium.launch(args=["--no-sandbox"])
        except Exception:
            if not chrome:
                pytest.skip("No Chromium: run `python -m playwright install chromium`")
            b = p.chromium.launch(executable_path=chrome, args=["--no-sandbox"])
        yield b
        b.close()


@pytest.fixture
def page(browser, server):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.set_default_timeout(60000)  # Pyodide can take a while to start on a busy CI machine
    blocked: list[str] = []

    def guard(route):
        if route.request.url.startswith(server["url"]):
            return route.continue_()
        blocked.append(route.request.url)
        return route.abort()

    context.route("**/*", guard)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(server["url"] + "/#/")
    pg.wait_for_selector(".track-card")
    yield pg
    assert not errors, f"JavaScript errors: {errors}"
    assert not blocked, f"The app tried to load from the internet: {blocked}"
    context.close()


def test_dashboard_tiles_and_track_list(page):
    page.locator(".track-head", has_text="1. Python from zero").click()
    lessons = page.locator(".track-card").filter(has_text="1. Python from zero").locator(".lesson-list li")
    assert lessons.count() >= 15
    lessons.filter(has_text="Strings").locator("a").click()
    page.wait_for_selector("article h1")
    assert page.locator("article h1").inner_text() == "Strings"


def test_python_exercise_passes_and_is_saved(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/04-loops")
    card = page.locator(".block-card").filter(has_text="Sum of even numbers")
    card.wait_for()
    page.evaluate("""() => {
      const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes('Sum of even numbers'));
      card.querySelector('.CodeMirror').CodeMirror.setValue('def sum_even(nums):\\n    return sum(n for n in nums if n % 2 == 0)\\n');
    }""")
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=60000)
    # The banner shows before the two saves (the result, then the review date) reach the disk: wait for them.
    key = "01-python-from-zero/04-loops#ex-sum-of-even-numbers"
    progress: dict = {}
    for _ in range(50):
        progress = json.loads((server["data"] / "progress.json").read_text())
        if key in progress.get("srs", {}):
            break
        page.wait_for_timeout(200)
    assert progress["exercises"][key]["passed"] is True
    assert "01-python-from-zero/04-loops#ex-sum-of-even-numbers" in progress["srs"]  # scheduled for review


def test_infinite_loop_is_stopped(page, server):
    page.goto(server["url"] + "/#/playground")
    page.wait_for_selector(".CodeMirror")
    page.evaluate("document.querySelector('.CodeMirror').CodeMirror.setValue('while True:\\n    pass\\n')")
    page.get_by_role("button", name="Run (Ctrl+Enter)").click()
    page.locator(".output", has_text="Time limit").wait_for(timeout=60000)


def test_sql_and_js_exercises(page, server):
    page.goto(server["url"] + "/#/lesson/08-sql-for-data/01-select-and-filter")
    card = page.locator(".block-card").filter(has_text="Missing end time")
    card.wait_for()
    page.evaluate("""() => {
      const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes('Missing end time'));
      card.querySelector('.CodeMirror').CodeMirror.setValue('SELECT id FROM jobs WHERE ended IS NULL;');
    }""")
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=30000)

    page.goto(server["url"] + "/#/lesson/09-javascript-basics/01-javascript-for-python-people")
    card = page.locator(".block-card").filter(has_text="Safe nested read")
    card.wait_for()
    page.evaluate("""() => {
      const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes('Safe nested read'));
      card.querySelector('.CodeMirror').CodeMirror.setValue('function cityOf(user) { return user?.address?.city ?? "unknown"; }');
    }""")
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=30000)


def test_async_python_example_runs(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/14-async-python")
    first = page.locator(".try-card").first
    first.wait_for()
    first.get_by_role("button", name="Run").first.click()
    first.locator(".output", has_text="job-1 done").wait_for(timeout=60000)


def test_progress_restored_from_local_storage(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/02-strings")
    page.get_by_role("button", name="Mark lesson complete").click()
    page.get_by_role("button", name="Mark complete anyway").click()  # the exercises are still open
    _wait_progress(server, lambda p: "01-python-from-zero/02-strings" in p["lessons"])
    (server["data"] / "progress.json").unlink()
    page.reload()
    page.wait_for_selector("article h1")
    progress = json.loads((server["data"] / "progress.json").read_text())
    assert "01-python-from-zero/02-strings" in progress["lessons"]


def test_drill_due_and_settings_pages(page, server):
    page.goto(server["url"] + "/#/drill")
    page.wait_for_selector(".block-card")
    page.goto(server["url"] + "/#/settings")
    page.get_by_role("button", name="Export all my data").wait_for()
    page.goto(server["url"] + "/#/review")
    page.wait_for_selector("h1")
    page.goto(server["url"] + "/#/mock")
    page.get_by_text("Your past mocks").wait_for()
    page.get_by_role("button", name="Ask tutor").click()
    assert page.locator("#tutor").is_visible()
    page.locator("#tutorLog", has_text="Tutor not set up").wait_for()  # no API key in tests


def test_mobile_menu(browser, server):
    context = browser.new_context(viewport={"width": 390, "height": 800})
    pg = context.new_page()
    pg.goto(server["url"] + "/#/")
    pg.wait_for_selector(".track-card")
    assert not pg.locator("#sidebar").is_visible()
    pg.locator("#menuToggle").click()
    assert pg.locator("#sidebar").is_visible()
    context.close()


def test_checklist_and_flashcards_save(page, server):
    page.goto(server["url"] + "/#/lesson/12-portfolio-projects/01-choosing-your-projects")
    checklist = page.locator(".block-card").filter(has_text="Before you start each project")
    checklist.locator("input[type=checkbox]").first.check()
    checklist.locator(".state", has_text="1 / 5").wait_for()
    page.goto(server["url"] + "/#/lesson/10-decomposition/01-the-decomposition-method")
    card = page.locator(".flashcard").first
    card.get_by_role("button", name="Show answer").click()
    card.get_by_role("button", name="Good").click()
    card.get_by_text("Scheduled for review.").wait_for()
    progress = json.loads((server["data"] / "progress.json").read_text())
    assert progress["checklists"] == {"12-portfolio-projects/01-choosing-your-projects#cl-before-you-start-each-project/0": True}
    assert "card:10-decomposition/01-the-decomposition-method#cards-decomposition-basics/0" in progress["srs"]


def test_placement_plan_and_job_tracker(page, server):
    page.goto(server["url"] + "/#/placement")
    page.get_by_role("button", name="See my result").click()
    page.get_by_text("Start with:").wait_for()
    page.goto(server["url"] + "/#/")
    page.get_by_role("button", name="Save plan").click()
    page.get_by_text("STUDY PLAN ·").wait_for()  # the saved-plan card ("Your study plan" also matches "STUDY PLAN")
    page.get_by_text("Skill map").wait_for()
    page.goto(server["url"] + "/#/jobs")
    page.get_by_role("button", name="Add application").click()
    page.get_by_label("Company").fill("Acme")
    page.get_by_label("Company").press("Tab")
    page.get_by_text("Saved.").wait_for()
    progress = json.loads((server["data"] / "progress.json").read_text())
    assert progress["applications"][0]["company"] == "Acme"
    assert progress["plan"]["hours_per_week"] == 10
    assert progress["placement"]["start_track"]
    page.goto(server["url"] + "/#/loop")
    page.get_by_text("Full loop day").first.wait_for()


def test_pandas_exercise_runs_offline(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/17-pandas")
    card = page.locator(".block-card").filter(has_text="Usage per department")
    card.wait_for()
    page.evaluate("""() => {
      const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes('Usage per department'));
      const cm = card.querySelector('.CodeMirror').CodeMirror;
      cm.setValue(card.querySelector('.CodeMirror') && `import pandas as pd

def by_department(jobs, users):
    merged = jobs.merge(users, on="user", how="left")
    merged["department"] = merged["department"].fillna("unknown")
    totals = merged.groupby("department")["gpu_hours"].sum().round(1)
    return {d: float(h) for d, h in totals.items()}
`);
    }""")
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=180000)


def test_tutor_reply_stays_visible(page, server):
    """A reply that arrives in one quick chunk must stay on screen (a late animation frame used to wipe it)."""
    page.get_by_role("button", name="Ask tutor").click()
    page.locator("#tutorInput").fill("What is a list?")
    page.locator("#tutorInput").press("Enter")
    reply = page.locator("#tutorLog .msg.assistant").last
    reply.get_by_text("No API key found").wait_for()  # no key in tests: the server answers at once
    page.wait_for_timeout(500)  # let any queued animation frame run
    assert "No API key found" in reply.inner_text()


def test_run_after_a_stuck_run_still_finishes(page, server):
    """Two runs at once: the infinite loop hits its limit, and the run behind it still finishes."""
    page.goto(server["url"] + "/#/playground")
    page.wait_for_selector(".CodeMirror")
    stuck, after = page.evaluate(r"""async () => {
      const { runner } = await import('/static/js/runner.js');
      const results = await Promise.all([
        runner.python('while True:\n    pass', '', { timeoutMs: 3000 }),
        runner.python('print(6 * 7)', '', { timeoutMs: 60000 }),
      ]);
      return results.map((r) => [r.ok, r.error || '', r.stdout || '']);
    }""")
    assert "Time limit" in stuck[1]
    assert after[2].strip() == "42"


def test_tutor_points_at_the_page(page, server):
    """The page lists what can be pointed at; a [POINT:id:label] tag in the reply becomes a button and the cursor flies there."""
    asked: list[dict] = []

    def fake_tutor(route):
        asked.append(route.request.post_data_json)
        route.fulfill(
            status=200,
            content_type="text/plain; charset=utf-8",
            body="Look at this line [POINT:code-line-1:your first line]. Then `[POINT:code-line-1:x]` stays code. "
            "This one is not there [POINT:no-such-part:nothing]. Half a tag [POINT:code-li",
        )

    page.route("**/api/tutor", fake_tutor)
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/01-values-and-variables")
    card = page.locator(".block-card", has=page.locator(".CodeMirror")).first
    card.locator(".CodeMirror").click()
    card.get_by_role("button", name="Explain my error").click()

    reply = page.locator("#tutorLog .msg.assistant").last
    chips = reply.locator(".point-chip")
    chips.first.wait_for()
    targets = {t["id"]: t["what"] for t in asked[0]["targets"]}
    assert "code-line-1" in targets and "check-button" in targets and "mark-done" in targets and "heading-1" in targets
    assert chips.count() == 2 and "your first line" in chips.first.inner_text()
    assert "[POINT" in reply.locator("code").inner_text()  # a tag inside code is not touched
    assert "code-li" not in reply.inner_text().replace("code-line-1", "")  # the unfinished tag is hidden

    # The reply pointed by itself: the cursor is showing and the line has a ring.
    page.locator(".buddy.show").wait_for()
    assert page.locator(".buddy span").inner_text() == "your first line"
    assert card.locator(".CodeMirror-code > div.point-ring").count() == 1
    chips.nth(1).click()  # a part that is not on the page
    assert "gone" in chips.nth(1).get_attribute("class")


FAKE_VOICE_AND_MIC = """
window.__said = [];
Object.defineProperty(window, "speechSynthesis", { value: {
  getVoices: () => [{ name: "Test voice", lang: "en-GB", localService: true }, { name: "Cloud voice", lang: "en-GB", localService: false }],
  speak: (u) => window.__said.push(u.text), cancel: () => {}, addEventListener: () => {},
} });
window.SpeechSynthesisUtterance = function (text) { this.text = text; };
navigator.mediaDevices.getUserMedia = async () => {
  const ctx = new AudioContext();
  const tone = ctx.createOscillator();
  const out = ctx.createMediaStreamDestination();
  tone.connect(out); tone.start();
  return out.stream;
};
"""


def test_ask_by_voice_and_hear_the_reply(page, server):
    """Microphone -> 16 kHz WAV -> the words become a question marked as spoken -> the reply is read aloud as plain words."""
    seen: dict = {}

    def fake(route):
        url = route.request.url
        if url.endswith("/api/voice"):
            return route.fulfill(json={"ready": True, "problem": None, "model": "base.en", "downloaded": True})
        if url.endswith("/api/voice/transcribe"):
            seen["wav"] = route.request.post_data_buffer
            return route.fulfill(json={"text": "What is a loop?"})
        seen["tutor"] = route.request.post_data_json
        return route.fulfill(
            status=200,
            content_type="text/plain; charset=utf-8",
            body="A **loop** repeats code [POINT:heading-1:here]. It costs \\$0.\n\n```python\nfor x in y: pass\n```\nUse `for`.",
        )

    page.route("**/api/voice**", fake)
    page.route("**/api/tutor", fake)
    page.add_init_script(FAKE_VOICE_AND_MIC)
    page.reload()
    page.wait_for_selector(".track-card")
    page.get_by_role("button", name="Ask tutor").click()
    mic = page.locator("#tutorMic")
    mic.wait_for()
    assert "Test voice" in page.evaluate("import('/static/js/voice.js').then((m) => m.voiceName())")  # never the cloud voice
    mic.click()
    page.get_by_text("Listening").wait_for()
    page.wait_for_timeout(700)
    mic.click()
    page.locator("#tutorLog .msg.user", has_text="What is a loop?").wait_for()

    data = seen["wav"]
    assert data[:4] == b"RIFF" and data[8:12] == b"WAVE"
    assert int.from_bytes(data[24:28], "little") == 16000 and int.from_bytes(data[22:24], "little") == 1
    assert len(data) > 44 + 16000 * 2 * 0.3  # more than 0.3 seconds of sound
    assert seen["tutor"]["spoken"] is True
    page.wait_for_function("window.__said.length >= 2")
    said = " ".join(page.evaluate("window.__said"))
    assert said == "A loop repeats code. It costs $0. The code is in the chat. Use for."


# ---------- the daily session and honest scores ----------


def _edit_progress(server, change):
    """Change data/progress.json as if time had passed (the server reads the file on every request)."""
    path = server["data"] / "progress.json"
    progress = json.loads(path.read_text())
    change(progress)
    path.write_text(json.dumps(progress))


def _wait_progress(server, ready):
    """The progress file, once ready(progress) is true. The page shows a result first and saves
    after it, in one or two requests, so a test must not read the file at once."""
    path = server["data"] / "progress.json"
    for _ in range(100):
        progress = json.loads(path.read_text()) if path.exists() else {}
        try:
            if ready(progress):
                return progress
        except KeyError:
            pass
        time.sleep(0.1)
    raise AssertionError("progress.json did not reach the expected state")


def test_pass_with_the_solution_open_is_marked_and_comes_back(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/04-loops")
    card = page.locator(".block-card").filter(has_text="Count the vowels")
    card.wait_for()
    card.get_by_role("button", name="Show solution").click()
    page.evaluate("""() => {
      const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes('Count the vowels'));
      const solution = [...card.querySelectorAll('pre code')].pop().textContent;
      card.querySelector('.CodeMirror').CodeMirror.setValue(solution);
    }""")
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok", has_text="with the solution open").wait_for(timeout=60000)
    assert "passed with the solution open" in card.locator(".state").inner_text()
    key = "01-python-from-zero/04-loops#ex-count-the-vowels"
    progress = _wait_progress(server, lambda p: key in p["srs"])
    assert progress["exercises"][key] == {"passed": True, "code": progress["exercises"][key]["code"], "assisted": True}
    assert progress["srs"][key]["quality"] == 1 and progress["srs"][key]["interval"] == 1  # back tomorrow, as not solved


def test_today_page_gives_due_cards_and_a_recall_first_quiz(page, server):
    lesson = "10-decomposition/01-the-decomposition-method"
    quiz_key = f"{lesson}#q-1/0"
    start_day = time.strftime("%Y-%m-%d")  # a run that crosses midnight saves some reviews on each day

    def change(progress):
        progress["lessons"][lesson] = "2026-01-01T09:00:00"  # completed long ago: its cards are due
        progress["srs"][quiz_key] = {"reps": 1, "interval": 1, "ease": 2.5, "due": "2026-01-02", "last": "2026-01-01"}

    _edit_progress(server, change)
    page.goto(server["url"] + "/#/today")
    page.locator(".step-card").first.wait_for()
    assert page.locator(".step-card").count() == 4  # review, drill, lesson, weekly customer practice
    assert page.locator(".step-card").nth(3).get_by_role("link", name="Open the practice").count() == 1

    # A quiz question: the options stay hidden until you say you have an answer.
    quiz = page.locator(".quiz-q").first
    assert quiz.locator(".btn.opt").first.is_hidden()
    quiz.get_by_role("button", name="I have my answer").click()
    assert quiz.locator(".btn.opt").first.is_visible()
    quiz.locator(".btn.opt").first.click()
    quiz.locator(".explain", has_text="orrect").wait_for()

    # A flashcard of the completed lesson, which the learner never rated in the lesson.
    days = {start_day, time.strftime("%Y-%m-%d")}

    def reviewed_today():
        srs = json.loads((server["data"] / "progress.json").read_text())["srs"]
        return [k for k, v in srs.items() if k.startswith(f"card:{lesson}") and v.get("last") in days]

    before = len(reviewed_today())
    cards = page.locator(".flashcard")
    assert cards.count() >= 3
    cards.first.get_by_role("button", name="Show answer").click()
    cards.first.get_by_role("button", name="Good").click()
    cards.first.get_by_text("Scheduled for review.").wait_for()
    progress = _wait_progress(server, lambda p: p["srs"][quiz_key]["last"] in days and len(reviewed_today()) == before + 1)
    assert len(reviewed_today()) == before + 1 and progress["srs"][quiz_key]["last"] in days


def test_written_task_compares_with_a_model_answer_without_the_ai(page, server):
    page.goto(server["url"] + "/#/lesson/14-weekly-customer-practice/01-what-problem-are-we-solving")
    card = page.locator(".block-card").filter(has_text="The first five questions")
    card.wait_for()
    model = card.locator("details", has_text="Model answer")
    assert model.is_hidden()
    card.get_by_role("button", name="Compare with the model answer").click()
    card.locator(".feedback", has_text="Write your own answer first").wait_for()
    assert model.is_hidden()  # no model answer before your own answer
    card.locator("textarea").fill("1. What happens today that made you want an app? " * 3)
    card.get_by_role("button", name="Compare with the model answer").click()
    model.locator("text=Not one question is about the app").wait_for()
    card.get_by_role("button", name="7/10").click()
    card.locator(".feedback", has_text="Score: 7/10").wait_for()
    written_key = "14-weekly-customer-practice/01-what-problem-are-we-solving#wr-the-first-five-questions"
    saved = _wait_progress(server, lambda p: p["written"][written_key])["written"][written_key]
    assert saved["feedback"].startswith("Score: 7/10")


def test_mock_page_counts_all_eight_types_and_waits_for_start(page, server):
    page.goto(server["url"] + "/#/mock")
    page.locator(".mode-card").first.wait_for()
    readiness = page.locator(".card", has_text="INTERVIEW READINESS")
    readiness.wait_for()  # the card arrives after the list of past mocks loads
    assert readiness.locator("li").count() == 8
    assert readiness.locator("li", has_text="System design").count() == 1
    page.goto(server["url"] + "/#/mock/customer-case")
    page.get_by_role("button", name="Get feedback").wait_for()
    assert page.get_by_role("button", name="Get feedback").is_disabled()  # no feedback before the round starts


def test_mock_uses_a_bank_scenario_stops_and_saves_the_gaps(browser, server):
    """A whole mock with a fake interviewer: the page asks for a scenario, sends its id with every
    turn, locks the answer box when feedback is asked for, and the server saves verdict and gaps."""
    feedback = "Discovery: partly met.\nGAP: Ask for the success metric first.\nGAP: Summarise what you heard.\nVerdict: lean no"
    sent: list[dict] = []
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))

    def curriculum(route):
        body = route.fetch().json()
        route.fulfill(json={**body, "tutor_ready": True})  # as if an AI backend were set up

    def tutor(route):
        sent.append(route.request.post_data_json)
        last = sent[-1]["messages"][-1]["content"]
        route.fulfill(
            body=feedback if last.startswith("FEEDBACK") else "We have a backlog of 9,000 referral letters.",
            content_type="text/plain",
        )

    pg.route("**/api/curriculum", curriculum)
    pg.route("**/api/tutor", tutor)
    pg.goto(server["url"] + "/#/mock/customer-case")
    pg.get_by_role("button", name="Start", exact=True).click()
    pg.get_by_text("Scenario from the bank, level 1 of 3").wait_for()
    pg.locator(".msg.assistant", has_text="9,000 referral letters").wait_for()
    pg.get_by_label("Your answer").fill("What outcome do you want?")
    pg.get_by_role("button", name="Send", exact=True).click()
    pg.wait_for_function("document.querySelectorAll('.msg.assistant').length === 2")
    pg.get_by_role("button", name="Get feedback").click()
    pg.locator(".msg.assistant", has_text="Verdict: lean no").wait_for()
    assert pg.get_by_label("Your answer").is_disabled() and pg.get_by_role("button", name="Send", exact=True).is_disabled()
    assert {s["scenario_id"] for s in sent} == {"nhs-referral-backlog"} and len(sent) == 3
    assert not errors
    context.close()

    for _ in range(50):  # the page saves the mock after the reply
        mocks = json.loads((server["data"] / "mocks.json").read_text()) if (server["data"] / "mocks.json").exists() else {}
        mock = next((m for m in mocks.values() if m.get("verdict")), None)
        if mock:
            break
        time.sleep(0.1)
    assert mock and mock["verdict"] == "lean no" and mock["scenario_id"] == "nhs-referral-backlog"
    assert mock["gaps"] == ["Ask for the success metric first.", "Summarise what you heard."]


def test_solution_mark_stays_after_a_second_check_in_the_lesson(page, server):
    """After a reload the editor still holds the copied solution: a second Check must not clear the mark."""
    key = "01-python-from-zero/04-loops#ex-count-the-vowels"
    start = json.loads((server["data"] / "progress.json").read_text())
    assert start["exercises"][key].get("assisted") is True
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/04-loops")
    card = page.locator(".block-card").filter(has_text="Count the vowels")
    card.wait_for()
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok", has_text="with the solution open").wait_for(timeout=60000)
    saved = _wait_progress(server, lambda p: p["rev"] > start["rev"])  # the second Check was saved
    assert saved["exercises"][key].get("assisted") is True


def test_unchecked_code_is_kept_as_a_draft(page, server):
    """Code you typed but did not Check is still there after you leave the lesson and come back."""
    lesson = server["url"] + "/#/lesson/01-python-from-zero/04-loops"
    page.goto(lesson)
    page.locator(".block-card .CodeMirror").first.wait_for()
    page.evaluate("document.querySelector('.block-card .CodeMirror').CodeMirror.setValue('# my unchecked draft\\n')")
    page.wait_for_timeout(700)  # the draft is written 400 ms after the last change
    page.goto(server["url"] + "/#/today")
    page.locator("h1", has_text="Today").wait_for()
    page.goto(lesson)
    page.locator(".block-card .CodeMirror").first.wait_for()
    assert page.evaluate("document.querySelector('.block-card .CodeMirror').CodeMirror.getValue()") == "# my unchecked draft\n"
    assert (
        page.evaluate("document.querySelector('.block-card .CodeMirror textarea').getAttribute('aria-label')") == "Python editor"
    )


def test_navigation_shows_the_page_and_keyboard_shortcuts_work(page, server):
    page.goto(server["url"] + "/#/today")
    page.locator("h1", has_text="Today").wait_for()
    assert page.title() == "Today · FDE Trainer"
    assert page.locator(".topbar nav a[aria-current=page]").inner_text() == "Today"
    page.keyboard.press("g")
    page.keyboard.press("r")
    page.locator("h1", has_text="Review queue").wait_for()
    assert page.locator(".topbar nav a[aria-current=page]").inner_text() == "Review"
    page.keyboard.press("?")
    page.locator("dialog.shortcuts[open]").wait_for()
    page.keyboard.press("Escape")
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/01-values-and-variables")
    page.locator("article h1").wait_for()
    page.locator("body").click(position={"x": 5, "y": 300})  # focus out of any editor
    page.keyboard.press("]")
    page.wait_for_url("**/02-strings")
    page.click("#themeToggle")
    assert page.evaluate("document.documentElement.dataset.theme") in ("light", "dark")


def test_fresh_start_guide_does_not_mark_the_placement_test_done(browser, server):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = context.new_page()
    # A fresh install: the progress file has the empty default {} for "placement".
    pg.route("**/api/progress", lambda route: route.fulfill(json={**route.fetch().json(), "placement": {}}))
    pg.add_init_script("localStorage.clear()")
    pg.goto(server["url"] + "/#/")
    step = pg.locator(".start-steps li", has_text="Take the placement test")
    step.wait_for()
    assert "done" not in (step.get_attribute("class") or "")
    context.close()


def test_leaving_a_running_mock_asks_first(browser, server):
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    pg = context.new_page()
    pg.route("**/api/curriculum", lambda route: route.fulfill(json={**route.fetch().json(), "tutor_ready": True}))
    pg.route("**/api/tutor", lambda route: route.fulfill(body="Tell me about the customer.", content_type="text/plain"))
    pg.goto(server["url"] + "/#/mock/behavioural")
    pg.get_by_role("button", name="Start", exact=True).click()
    pg.locator(".msg.assistant", has_text="Tell me about").wait_for()
    asked: list[str] = []

    def answer(dialog):
        asked.append(dialog.message)
        dialog.dismiss()  # stay

    pg.once("dialog", answer)
    pg.locator(".topbar nav a", has_text="Today").click()
    pg.wait_for_timeout(300)
    assert asked and "still running" in asked[0]
    assert "/mock/behavioural" in pg.url and pg.locator(".msg.assistant").count() == 1
    context.close()


def test_ctrl_k_searches_lessons_and_opens_one(page, server):
    page.goto(server["url"] + "/#/today")
    page.locator("h1", has_text="Today").wait_for()
    page.keyboard.press("Control+k")
    page.get_by_role("combobox", name="Search lessons").fill("dictionary")
    page.locator(".search-results li.active", has_text="Dictionaries and sets").wait_for()
    page.keyboard.press("Enter")
    page.wait_for_url("**/06-dicts-and-sets")
    page.locator("article h1", has_text="Dictionaries and sets").wait_for()


def test_mark_complete_shows_what_is_still_open(page, server):
    lesson = "01-python-from-zero/06-dicts-and-sets"
    page.goto(server["url"] + f"/#/lesson/{lesson}")
    done = page.locator(".lesson-nav .btn.primary")
    done.click()
    page.locator(".open-items", has_text="Still open").wait_for()
    assert "exercise" in page.locator(".open-items").inner_text()
    progress = json.loads((server["data"] / "progress.json").read_text())
    assert lesson not in progress["lessons"]  # not marked yet
    page.get_by_role("button", name="Mark complete anyway").click()
    _wait_progress(server, lambda p: lesson in p["lessons"])
    done.click()  # undo, so other tests see the lesson as not done
    _wait_progress(server, lambda p: lesson not in p["lessons"])


def test_tutor_stop_button_stops_the_reply(page, server):
    page.route("**/api/tutor", lambda route: None)  # the reply never comes: only Stop ends it
    page.click("#tutorToggle")
    page.fill("#tutorInput", "Explain loops")
    page.keyboard.press("Enter")
    stop = page.locator("#tutorSend", has_text="Stop")
    stop.wait_for()
    stop.click()
    page.locator("#tutorLog .msg.assistant", has_text="Stopped").wait_for()
    assert page.locator("#tutorSend").inner_text() == "Send"


def test_sidebar_shows_partial_exercise_progress(page, server):
    lesson = "01-python-from-zero/04-loops"

    def change(progress):
        progress["lessons"].pop(lesson, None)
        progress["exercises"][f"{lesson}#ex-sum-of-even-numbers"] = {"passed": True, "code": "x"}

    _edit_progress(server, change)
    page.goto(server["url"] + f"/#/lesson/{lesson}")
    page.reload()  # the page reads progress once at start
    badge = page.locator(f'#sidebar a[href="#/lesson/{lesson}"] .part')
    badge.wait_for()
    assert badge.inner_text().startswith(("1/", "2/", "3/"))
