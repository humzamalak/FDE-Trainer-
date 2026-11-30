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
    page.wait_for_timeout(500)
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
