"""End-to-end tests of every feature that uses the AI, with the AI's replies faked in the browser.

The server in these tests has no API key, so the AI is off. A test turns it "on" by changing the
answer of /api/curriculum in the browser, and fakes the replies of /api/tutor and /api/generate.
No test calls a real AI or the internet.

Tests in this file share one server and its saved data. Each test uses its own lesson (its own
tutor chat) or its own mock type, so the order does not matter.

A test marked xfail(strict=True) shows a bug in the app: it fails today and must be fixed in the app.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import sys
import time
import urllib.request

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

PY = "01-python-from-zero"
WRITTEN_1 = "14-weekly-customer-practice/01-what-problem-are-we-solving"
WRITTEN_2 = "14-weekly-customer-practice/02-say-it-back"
ANSWER = "First I ask what happens today, who does the work, how often, and what a good result looks like for them. " * 2

FAKE_VOICE = """
window.__said = [];
Object.defineProperty(window, "speechSynthesis", { value: {
  getVoices: () => [{ name: "Test voice", lang: "en-GB", localService: true }],
  speak: (u) => window.__said.push(u.text), cancel: () => {}, addEventListener: () => {},
} });
window.SpeechSynthesisUtterance = function (text) { this.text = text; };
"""


# ---------- helpers ----------


def _ai_on(route):
    """As if an AI backend were set up: the real answer of the server, with the tutor marked as ready."""
    request = urllib.request.Request(route.request.url, headers=route.request.headers)
    with urllib.request.urlopen(request, timeout=30) as res:
        body = json.loads(res.read())
    route.fulfill(json={**body, "tutor_ready": True, "tutor_help": ""})


@contextlib.contextmanager
def ai_page(browser, server, init_script=None):
    """A page with the AI switched on (in the browser only). Like the `page` fixture of conftest.py:
    every request that does not go to the app is blocked, and a JavaScript error or a blocked request
    fails the test. It starts on the playground: the dashboard takes two seconds longer to load."""
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.set_default_timeout(60000)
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
    pg.route("**/api/curriculum", _ai_on)
    if init_script:
        pg.add_init_script(init_script)
    pg.goto(server["url"] + "/#/playground")
    pg.wait_for_selector("#main .CodeMirror")
    try:
        yield pg
        assert not errors, f"JavaScript errors: {errors}"
        assert not blocked, f"The app tried to load from the internet: {blocked}"
    finally:
        context.close()


@pytest.fixture
def ai(browser, server):
    with ai_page(browser, server) as pg:
        yield pg


def fake_tutor(page, reply):
    """Answer every /api/tutor call with `reply` (a text, or a function of the request body).
    Returns the list of request bodies the page sent."""
    sent: list[dict] = []

    def handle(route):
        body = route.request.post_data_json
        sent.append(body)
        text = reply(body) if callable(reply) else reply
        route.fulfill(status=200, content_type="text/plain; charset=utf-8", body=text)

    page.route("**/api/tutor", handle)
    return sent


def last_text(body) -> str:
    return body["messages"][-1]["content"]


def _read_shared(path) -> bytes:
    """Read a file in a way that does not block the server. The server saves by putting a new file
    in the place of the old one; on Windows that fails ("Access is denied", and the save is lost)
    while any other program has the old file open in the normal way. So open it with FILE_SHARE_DELETE."""
    if sys.platform != "win32":
        return path.read_bytes()
    import ctypes
    import msvcrt
    from ctypes import wintypes

    create = ctypes.windll.kernel32.CreateFileW
    create.restype = wintypes.HANDLE
    create.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    # GENERIC_READ; share read + write + delete; OPEN_EXISTING; FILE_ATTRIBUTE_NORMAL
    handle = create(str(path), 0x80000000, 0x1 | 0x2 | 0x4, None, 3, 0x80, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(f"cannot open {path}")
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb") as f:
        return f.read()


def read_data(server, name, default=None):
    """One of the server's data files. The server replaces the file when it saves, so a read can fail for a moment."""
    path = server["data"] / name
    for _ in range(20):
        try:
            return json.loads(_read_shared(path).decode("utf-8")) if path.exists() else default
        except (OSError, json.JSONDecodeError):
            time.sleep(0.05)
    raise AssertionError(f"cannot read {name}")


def wait_data(page, server, name, ready, default=None):
    """The data file, once ready(data) is true (the page saves after it shows a result).
    It waits with the page, not with time.sleep: the requests of the page pass through the test's
    route handlers, which run only while the test is inside a Playwright call."""
    data = None
    for _ in range(100):
        data = read_data(server, name, default)
        try:
            if ready(data):
                return data
        except (KeyError, IndexError, TypeError):
            pass
        page.wait_for_timeout(100)
    raise AssertionError(f"{name} did not reach the expected state: {str(data)[:600]}")


def open_lesson(page, server, lesson_id, first_visit=True):
    """Open a lesson. On the first visit the page loads the saved chat of the lesson: wait for it."""
    url = f"{server['url']}/#/lesson/{lesson_id}"
    if first_visit:
        with page.expect_response(lambda r: "/api/chats/" in r.url):
            page.goto(url)
    else:
        page.goto(url)
    page.locator('article [data-point="mark-done"]').wait_for()


def open_tutor(page):
    if not page.locator("#tutor").is_visible():
        page.click("#tutorToggle")
    page.locator("#tutorInput").wait_for()


def ask(page, text):
    open_tutor(page)
    page.locator("#tutorInput").fill(text)
    page.locator("#tutorInput").press("Enter")


def replies(page):
    return page.locator("#tutorLog .msg.assistant")


def set_code(page, card_text, code):
    """Put code in the editor of the card that holds card_text."""
    page.evaluate(
        """([text, code]) => {
          const card = [...document.querySelectorAll('#main .block-card, #main .try-card')].find((c) => c.textContent.includes(text));
          card.querySelector('.CodeMirror').CodeMirror.setValue(code);
        }""",
        [card_text, code],
    )


def mocks_of(server, mode):
    return [m for m in (read_data(server, "mocks.json", {}) or {}).values() if m["mode"] == mode]


def run_mock(page, server, mode, verdict, answers=()):
    """Start a mock, send the answers, ask for feedback, and wait until the mock is saved with all its messages."""
    before = {m["id"] for m in mocks_of(server, mode)}
    page.get_by_role("button", name="Start", exact=True).click()
    log = page.locator("#main .chat-log")
    log.locator(".msg.assistant", has_text="Interviewer turn 1").wait_for()
    for i, answer in enumerate(answers):
        page.get_by_label("Your answer").fill(answer)
        if i % 2:
            page.get_by_role("button", name="Send", exact=True).click()
        else:
            page.get_by_label("Your answer").press("Enter")
        log.locator(".msg.assistant", has_text=f"Interviewer turn {2 * i + 3}").wait_for()
    page.get_by_role("button", name="Get feedback").click()
    log.locator(".msg.assistant", has_text=verdict).wait_for()
    total = 4 + 2 * len(answers)
    wait_data(
        page,
        server,
        "mocks.json",
        lambda d: any(m["id"] not in before and len(m["messages"]) == total for m in d.values() if m["mode"] == mode),
    )
    return next(m for m in mocks_of(server, mode) if m["id"] not in before)


def interviewer(verdict_for):
    """A fake interviewer: numbered turns, and the verdict of the round when feedback is asked for."""

    def reply(body):
        if last_text(body).startswith("FEEDBACK"):
            return verdict_for(body["mode"])
        return f"Interviewer turn {len(body['messages'])}"

    return reply


# ---------- the tutor panel ----------


def test_tutor_reply_is_markdown_and_the_chat_comes_back(ai, browser, server):
    """Ask in a lesson: the reply is drawn as Markdown with maths, and the chat is saved for a reload and for another browser."""
    lesson = f"{PY}/05-lists"
    sent = fake_tutor(
        ai,
        "Here is **the plan**:\n\n1. First step\n2. Second step\n\n```python\nprint('hi')\n```\n\nThe area is $x^2$ and it costs \\$5.",
    )
    open_lesson(ai, server, lesson)
    ask(ai, "How do lists work?")
    reply = replies(ai).last
    reply.locator("pre code", has_text="print('hi')").wait_for()
    assert reply.locator("strong").inner_text() == "the plan"
    assert reply.locator("ol li").count() == 2
    assert reply.locator(".katex").count() == 1
    text = reply.inner_text()
    assert "costs $5" in text and "**" not in text and "```" not in text
    assert ai.locator("#tutorLog .msg.user").last.inner_text().strip() == "How do lists work?"
    assert ai.locator("#tutorLesson").inner_text() == ai.locator("article h1").inner_text()
    assert ai.locator("#tutorInput").input_value() == ""

    assert sent[0]["mode"] == "tutor" and sent[0]["lesson_id"] == lesson
    assert sent[0]["messages"] == [{"role": "user", "content": "How do lists work?"}]
    saved = wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 2)
    assert [m["role"] for m in saved[lesson]] == ["user", "assistant"] and "the plan" in saved[lesson][1]["content"]

    # After a reload the chat is there again.
    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        ai.reload()
    ai.locator("article h1").wait_for()
    open_tutor(ai)
    replies(ai).locator("pre code", has_text="print('hi')").wait_for()
    assert ai.locator("#tutorLog .msg").count() == 2

    # Another browser (no AI there) also shows it: the chat is on the server.
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    other = context.new_page()
    with other.expect_response(lambda r: "/api/chats/" in r.url):
        other.goto(f"{server['url']}/#/lesson/{lesson}")
    other.locator("article h1").wait_for()
    other.click("#tutorToggle")
    other.locator("#tutorLog .msg.user", has_text="How do lists work?").wait_for()
    assert other.locator("#tutorLog .msg.assistant .katex").count() == 1
    context.close()


def test_each_lesson_has_its_own_chat_and_clear_empties_it(ai, server):
    first, second = f"{PY}/06-dicts-and-sets", f"{PY}/07-functions"
    sent = fake_tutor(ai, lambda body: f"Answer to {last_text(body)}")
    open_lesson(ai, server, first)
    ask(ai, "ALPHA")
    replies(ai).filter(has_text="Answer to ALPHA").wait_for()

    open_lesson(ai, server, second)  # the open tutor switches to the chat of this lesson
    ai.locator("#tutorLog", has_text="Ask anything about this lesson").wait_for()
    assert "ALPHA" not in ai.locator("#tutorLog").inner_text()
    ask(ai, "BETA")
    replies(ai).filter(has_text="Answer to BETA").wait_for()
    assert [s["lesson_id"] for s in sent] == [first, second]
    assert sent[1]["messages"] == [{"role": "user", "content": "BETA"}]  # nothing of the other lesson's chat
    wait_data(ai, server, "chats.json", lambda chats: len(chats[first]) == 2 and len(chats[second]) == 2)

    open_lesson(ai, server, first, first_visit=False)
    replies(ai).filter(has_text="Answer to ALPHA").wait_for()
    assert "BETA" not in ai.locator("#tutorLog").inner_text()

    ai.click("#tutorClear")
    assert ai.locator("#tutorLog .msg").count() == 0
    chats = wait_data(ai, server, "chats.json", lambda chats: first not in chats)
    assert len(chats[second]) == 2  # Clear empties one chat only
    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        ai.reload()
    ai.locator("article h1").wait_for()
    open_tutor(ai)
    ai.locator("#tutorLog", has_text="Ask anything about this lesson").wait_for()
    assert ai.locator("#tutorLog .msg").count() == 0


def test_enter_sends_shift_enter_is_a_new_line_and_empty_is_not_sent(ai, server):
    sent = fake_tutor(ai, "Reply one.")
    open_lesson(ai, server, f"{PY}/08-errors-and-debugging")
    open_tutor(ai)
    box = ai.locator("#tutorInput")
    box.click()
    box.type("line one")
    box.press("Shift+Enter")
    assert len(sent) == 0 and box.input_value() == "line one\n"
    box.type("line two")
    box.press("Enter")
    replies(ai).filter(has_text="Reply one.").wait_for()
    assert last_text(sent[0]) == "line one\nline two"
    assert box.input_value() == ""
    ai.locator("#tutorSend", has_text="Send").wait_for()

    # Nothing, or only spaces and new lines, is not a question.
    box.press("Enter")
    ai.click("#tutorSend")
    box.fill("  \n  ")
    box.press("Enter")
    ai.click("#tutorSend")
    assert len(sent) == 1
    assert ai.locator("#tutorLog .msg.user").count() == 1 and replies(ai).count() == 1


def _two_questions(ai, server, lesson):
    """Ask a question whose reply never comes, then a second one. Returns the request bodies."""
    sent: list[dict] = []

    def handle(route):
        sent.append(route.request.post_data_json)
        if len(sent) > 1:
            route.fulfill(status=200, content_type="text/plain; charset=utf-8", body="Second answer.")

    ai.route("**/api/tutor", handle)
    open_lesson(ai, server, lesson)
    ask(ai, "first question")
    ai.locator("#tutorSend", has_text="Stop").wait_for()
    ask(ai, "second question")
    replies(ai).filter(has_text="Second answer.").wait_for()
    ai.locator("#tutorSend", has_text="Send").wait_for()
    return sent


def test_second_question_while_the_first_is_still_streaming(ai, server):
    """A new question stops the old reply: the second answer arrives, and both questions are saved."""
    lesson = f"{PY}/09-files-json-csv"
    sent = _two_questions(ai, server, lesson)
    assert len(sent) == 2 and last_text(sent[1]) == "second question"
    assert [m["content"] for m in sent[1]["messages"] if m["role"] == "user"] == ["first question", "second question"]
    assert ai.locator("#tutorLog .msg.user").count() == 2 and replies(ai).count() == 2
    saved = wait_data(
        ai, server, "chats.json", lambda chats: len(chats[lesson]) == 4 and "Second answer." in chats[lesson][3]["content"]
    )
    assert "Stopped" in saved[lesson][1]["content"]


def test_stopped_first_reply_does_not_look_like_it_is_still_loading(ai, server):
    lesson = f"{PY}/10-classes"
    _two_questions(ai, server, lesson)
    wait_data(ai, server, "chats.json", lambda chats: "Stopped" in chats[lesson][1]["content"])
    ai.wait_for_timeout(200)  # any queued animation frame has run
    assert replies(ai).first.inner_text().strip() != "…"


def test_error_replies_and_network_failures_leave_the_tutor_usable(ai, server):
    """Error messages from the server, a lost connection and a server error are shown in words; the next question works."""
    steps = [
        ("**API error:** rate limit, try again in a minute.", "API error:"),
        ("**Monthly budget reached** (\\$5.00 of \\$5.00). Raise it in the .env file.", "Monthly budget reached"),
        ("**Local model error:** Ollama is not running.", "Local model error:"),
        ("abort", "Cannot reach the app server."),
        ("500", "Error 500."),
    ]
    sent: list[dict] = []

    def handle(route):
        sent.append(route.request.post_data_json)
        if len(sent) > len(steps):
            return route.fulfill(status=200, content_type="text/plain; charset=utf-8", body="A normal answer at last.")
        what = steps[len(sent) - 1][0]
        if what == "abort":
            return route.abort("connectionfailed")
        if what == "500":
            return route.fulfill(status=500, content_type="application/json", body='{"detail": "boom"}')
        return route.fulfill(status=200, content_type="text/plain; charset=utf-8", body=what)

    ai.route("**/api/tutor", handle)
    open_lesson(ai, server, f"{PY}/11-modules-packages-typing")
    for i, (_, shown) in enumerate(steps):
        ask(ai, f"question {i + 1}")
        reply = replies(ai).nth(i)
        reply.locator("strong", has_text=shown).wait_for()  # the reason, in bold
        ai.locator("#tutorSend", has_text="Send").wait_for()
        assert ai.locator("#tutorInput").is_enabled()
    assert "Is the terminal window still open?" in replies(ai).nth(3).inner_text()
    assert "The server had an error" in replies(ai).nth(4).inner_text()
    ask(ai, "one more")
    replies(ai).filter(has_text="A normal answer at last.").wait_for()
    assert len(sent) == 6 and last_text(sent[5]) == "one more"


def test_chat_is_not_lost_when_the_tutor_is_opened_before_the_saved_chat_arrives(ai, server):
    """Open the tutor a moment before the saved chat of the lesson has loaded: the saved chat must still show."""
    lesson = f"{PY}/13-http-and-apis"
    fake_tutor(ai, "The saved answer.")
    open_lesson(ai, server, lesson)
    ask(ai, "The saved question")
    replies(ai).filter(has_text="The saved answer.").wait_for()
    wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 2)

    held: list = []
    ai.route("**/api/chats/**", lambda route: held.append(route) if route.request.method == "GET" else route.continue_())
    ai.reload()
    ai.locator("article h1").wait_for()
    for _ in range(100):
        if held:
            break
        ai.wait_for_timeout(50)
    open_tutor(ai)  # the chat of this lesson has not arrived yet
    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        held[0].continue_()
    replies(ai).filter(has_text="The saved answer.").wait_for(timeout=3000)


# ---------- security: a reply is text from outside ----------

HOSTILE = (
    'Before the attack. <img src=x onerror="window.__xss=1"> <script>window.__xss=1</script> '
    '[click me](javascript:window.__xss=1) <a href="javascript:window.__xss=1">raw link</a> '
    '<iframe src="/api/health" onload="window.__xss=1"></iframe> <svg onload="window.__xss=1"></svg> After the attack.'
)
HOSTILE_LABEL = '<img src=x onerror="window.__xss=1">'


def _nothing_ran(page, box):
    assert box.locator("script, iframe, [onerror], [onload], a[href^='javascript']").count() == 0
    assert page.evaluate("window.__xss") is None


def test_hostile_reply_and_point_label_run_nothing(ai, server):
    lesson = f"{PY}/12-testing"
    fake_tutor(ai, lambda body: HOSTILE if "attack" in last_text(body) else f"Look [POINT:heading-1:{HOSTILE_LABEL}] there.")
    open_lesson(ai, server, lesson)
    ask(ai, 'attack <img src=x onerror="window.__xss=2"> me')  # your own message is drawn as Markdown too
    reply = replies(ai).last
    reply.get_by_text("After the attack.").wait_for()
    ai.wait_for_load_state("networkidle")  # the broken image has been tried
    log = ai.locator("#tutorLog")
    _nothing_ran(ai, log)
    text = reply.inner_text()
    assert "Before the attack." in text and "click me" in text and "raw link" in text

    ask(ai, "Where is it?")
    chip = replies(ai).last.locator(".point-chip")
    chip.wait_for()
    assert HOSTILE_LABEL in chip.inner_text() and chip.locator("img").count() == 0  # the label is text
    ai.locator(".buddy.show").wait_for()
    assert ai.locator(".buddy span").inner_text() == HOSTILE_LABEL and ai.locator(".buddy img").count() == 0
    _nothing_ran(ai, log)

    # The saved chat is drawn again after a reload: still nothing runs.
    wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 4)
    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        ai.reload()
    ai.locator("article h1").wait_for()
    open_tutor(ai)
    replies(ai).first.get_by_text("After the attack.").wait_for()
    ai.wait_for_load_state("networkidle")
    _nothing_ran(ai, log)


def test_reply_with_a_remote_image_makes_no_external_request(browser, server):
    lesson = f"{PY}/16-regular-expressions"
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    external: list[str] = []

    def guard(route):
        if route.request.url.startswith(server["url"]):
            return route.continue_()
        external.append(route.request.url)
        return route.abort()

    context.route("**/*", guard)
    pg = context.new_page()
    pg.route("**/api/curriculum", _ai_on)
    fake_tutor(pg, "Here is a chart: ![chart](https://tracker.example/pixel.png?notes=my-answer) Done.")
    try:
        with pg.expect_response(lambda r: "/api/chats/" in r.url):
            pg.goto(f"{server['url']}/#/lesson/{lesson}")
        pg.locator("article h1").wait_for()
        ask(pg, "Show me a chart")
        replies(pg).last.get_by_text("Done.").wait_for()
        pg.wait_for_timeout(500)  # time for the image request to start
        assert external == [], f"the page asked the internet for {external}"
    finally:
        pg.click("#tutorClear")  # do not leave this reply in the saved chats
        wait_data(pg, server, "chats.json", lambda chats: lesson not in (chats or {}), default={})
        context.close()


# ---------- exercise and example buttons that ask the tutor ----------


def test_exercise_and_example_buttons_send_the_code_and_the_last_result(ai, server):
    lesson = f"{PY}/04-loops"
    sent = fake_tutor(ai, lambda body: f"Tutor reply {len(body['messages'])}.")
    open_lesson(ai, server, lesson)
    card = ai.locator(".block-card").filter(has_text="Sum of even numbers")
    code = "def sum_even(nums):\n    return 0  # MY-MARK\n"
    set_code(ai, "Sum of even numbers", code)

    card.get_by_role("button", name="Explain my error").click()
    replies(ai).filter(has_text="Tutor reply 1.").wait_for()
    assert ai.locator("#tutor").is_visible()
    first = sent[0]
    assert first["mode"] == "tutor" and first["lesson_id"] == lesson
    assert last_text(first).startswith("Explain my error")
    assert "Exercise: Sum of even numbers" in first["context"] and "assert sum_even([1, 2, 3, 4]) == 6" in first["context"]
    assert f"My code:\n{code}" in first["context"] and first["context"].endswith("Last result:\nnot run yet")
    assert any(t["id"] == "check-button" for t in first["targets"])

    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.bad").wait_for(timeout=60000)
    card.get_by_role("button", name="Hint").click()  # this exercise has no written hint: the tutor gives one
    replies(ai).filter(has_text="Tutor reply 3.").wait_for()
    assert last_text(sent[1]).startswith("Give me one small hint") and sent[1]["mode"] == "tutor"
    result = sent[1]["context"].split("Last result:\n")[1]
    assert json.loads(result)["ok"] is False and "MY-MARK" in sent[1]["context"]

    card.get_by_role("button", name="Review my code").click()
    replies(ai).filter(has_text="Tutor reply 5.").wait_for()
    assert sent[2]["mode"] == "review" and last_text(sent[2]).startswith("Review my code")
    assert "MY-MARK" in sent[2]["context"] and '"ok": false' in sent[2]["context"]
    assert sent[2]["targets"] is None  # a review does not point at the page

    # A runnable example in the lesson text: the code as it is now goes with the question.
    example = "for i in range(3):\n    print(i)  # TRY-MARK"
    ai.evaluate("(code) => document.querySelector('#main .try-card .CodeMirror').CodeMirror.setValue(code)", example)
    try_card = ai.locator(".try-card").first
    try_card.get_by_role("button", name="Explain this").click()
    replies(ai).filter(has_text="Tutor reply 7.").wait_for()
    assert sent[3]["context"] == example and last_text(sent[3]).startswith("Explain this example line by line")
    try_card.get_by_role("button", name="Give me a challenge").click()
    replies(ai).filter(has_text="Tutor reply 9.").wait_for()
    assert sent[4]["context"] == example and last_text(sent[4]).startswith("Give me a small change")
    assert len(sent) == 5 and all(s["mode"] == "tutor" for s in sent[3:])


# ---------- generated exercises ----------

GOOD_EXERCISE = {
    "title": 'Double it <img src=x onerror="window.__xss=1">',
    "prompt": "Write `double(n)` that returns two times `n`. <script>window.__xss=1</script> "
    '[docs](javascript:window.__xss=1) <iframe src="/api/health"></iframe> Example: `double(2)` is `4`.',
    "starter": "def double(n):\n    pass\n",
    "tests": "assert double(2) == 4\nassert double(0) == 0\nassert double(-3) == -6",
    "solution": "def double(n):\n    return 2 * n\n",
    "hint": 'Multiply by two. <img src=x onerror="window.__xss=1">',
}


def practice_card(page):
    """The 'Unlimited exercises' card at the end of a Python lesson."""
    return page.locator(".practice .card").filter(has_text="Unlimited exercises")


def test_generated_exercise_is_checked_shown_solved_saved_and_deleted(ai, server):
    """New exercise: checked in the browser, shown (its text can run nothing), solved, there after a reload, and deleted."""
    lesson = f"{PY}/02-strings"
    asked: list[dict] = []

    def generate(route):
        asked.append(route.request.post_data_json)
        route.fulfill(json={"exercise": GOOD_EXERCISE})

    ai.route("**/api/generate", generate)
    open_lesson(ai, server, lesson)
    panel = practice_card(ai)
    panel.get_by_role("button", name="New exercise").click()
    panel.get_by_text("New exercise ready").wait_for(timeout=90000)
    assert asked == [{"lesson_id": lesson, "level": "same", "feedback": None}]
    assert GOOD_EXERCISE["title"] in panel.get_by_role("status").first.inner_text()

    card = panel.locator(".block-card")
    assert card.count() == 1 and card.locator(".tag").inner_text().lower() == "ai exercise"
    assert GOOD_EXERCISE["title"] in card.locator(".block-head").inner_text()  # the title is text, not HTML
    assert "returns two times" in card.inner_text() and "docs" in card.inner_text()
    card.get_by_role("button", name="Hint").click()
    assert card.locator(".explain").first.inner_text() == "Hint: " + GOOD_EXERCISE["hint"]
    ai.wait_for_load_state("networkidle")
    assert card.locator("img, script, iframe, [onerror], a[href^='javascript']").count() == 0
    assert ai.evaluate("window.__xss") is None

    saved = wait_data(ai, server, "generated.json", lambda d: len(d[lesson]) == 1)[lesson][0]
    assert saved["verified"] is True and saved["generated"] is True and saved["solution"] == GOOD_EXERCISE["solution"]

    # Solve it: the starter fails, the solution passes, and the pass is saved.
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.bad").wait_for(timeout=60000)
    set_code(ai, "returns two times", GOOD_EXERCISE["solution"])
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=60000)
    wait_data(ai, server, "progress.json", lambda p: p["exercises"][saved["id"]]["passed"] is True and saved["id"] in p["srs"])

    with ai.expect_response(lambda r: "/api/generated" in r.url):
        ai.reload()
    card = practice_card(ai).locator(".block-card")
    card.wait_for()
    assert "passed" in card.locator(".state").inner_text()
    assert ai.evaluate("window.__xss") is None

    card.get_by_role("button", name="Delete").click()
    card.wait_for(state="detached")
    wait_data(ai, server, "generated.json", lambda d: d[lesson] == [])
    wait_data(ai, server, "progress.json", lambda p: saved["id"] not in p["exercises"] and saved["id"] not in p["srs"])


def test_generated_exercise_that_fails_its_own_checks_is_never_shown(ai, server):
    """A solution that fails its tests, then a starter that already passes, then a bad solution again: no exercise, and a message."""
    lesson = f"{PY}/03-conditions"
    wrong = {**GOOD_EXERCISE, "title": "Broken one", "solution": "def double(n):\n    return n + 1\n"}
    no_work = {**GOOD_EXERCISE, "title": "Nothing to do", "starter": GOOD_EXERCISE["solution"]}
    asked: list[dict] = []

    def generate(route):
        asked.append(route.request.post_data_json)
        route.fulfill(json={"exercise": no_work if len(asked) == 2 else wrong})

    ai.route("**/api/generate", generate)
    open_lesson(ai, server, lesson)
    panel = practice_card(ai)
    panel.get_by_role("button", name="New exercise").click()
    assert panel.get_by_role("button", name="New exercise").is_disabled()  # no second request while it works
    panel.get_by_text("Could not make a working exercise this time. Try again, or try Easier.").wait_for(timeout=120000)
    assert len(asked) == 3 and asked[0]["feedback"] is None
    assert "the solution does not pass the tests" in asked[1]["feedback"]
    assert "the starter code already passes the tests" in asked[2]["feedback"]
    assert panel.locator(".block-card").count() == 0
    assert "Broken one" not in ai.locator("#main").inner_text() and "Nothing to do" not in ai.locator("#main").inner_text()
    assert not (read_data(server, "generated.json", {}) or {}).get(lesson)
    assert panel.get_by_role("button", name="New exercise").is_enabled()


def test_generate_shows_the_servers_error_and_sends_the_level(ai, server):
    lesson = f"{PY}/01-values-and-variables"
    answers = {
        "same": {"json": {"error": "API error: the model is overloaded"}},
        "easier": {"json": {"error": "Monthly budget reached ($5.00 of $5.00)."}},
        "harder": {"status": 500, "json": {"detail": "kaboom"}},
    }
    asked: list[dict] = []

    def generate(route):
        asked.append(route.request.post_data_json)
        route.fulfill(**answers[asked[-1]["level"]])

    ai.route("**/api/generate", generate)
    open_lesson(ai, server, lesson)
    panel = practice_card(ai)
    status = panel.get_by_role("status").first
    panel.get_by_role("button", name="New exercise").click()
    status.get_by_text("API error: the model is overloaded").wait_for()
    panel.get_by_role("button", name="Easier exercise").click()
    status.get_by_text("Monthly budget reached ($5.00 of $5.00).").wait_for()
    panel.get_by_role("button", name="Harder exercise").click()
    status.get_by_text("kaboom").wait_for()
    assert "The server had an error" in status.inner_text()
    assert [a["level"] for a in asked] == ["same", "easier", "harder"]
    assert all(a["lesson_id"] == lesson and a["feedback"] is None for a in asked)
    assert panel.locator(".block-card").count() == 0
    for name in ("New exercise", "Easier exercise", "Harder exercise"):
        assert panel.get_by_role("button", name=name).is_enabled()


# ---------- graded written tasks ----------


def written_card(page, title):
    return page.locator(".block-card").filter(has_text=title)


def test_written_task_score_is_saved_and_a_low_score_goes_to_review(ai, server):
    key = f"{WRITTEN_1}#wr-the-first-five-questions"
    grade = {"text": "Score: 8/10\n\n- **Open questions:** met.\n- Ask for a number next time."}
    sent = fake_tutor(ai, lambda body: grade["text"])
    open_lesson(ai, server, WRITTEN_1)
    card = written_card(ai, "The first five questions")
    submit = card.get_by_role("button", name="Submit for grading")

    submit.click()  # no answer yet: nothing is sent
    assert sent == [] and card.locator(".feedback.show").count() == 0

    card.locator("textarea").fill(ANSWER)
    submit.click()
    card.locator(".feedback", has_text="Score: 8/10").wait_for()
    assert card.locator(".feedback strong").inner_text() == "Open questions:"
    saved = wait_data(ai, server, "progress.json", lambda p: p["written"][key]["feedback"])["written"][key]
    assert saved == {"answer": ANSWER, "feedback": grade["text"]}
    body = sent[0]
    assert body["mode"] == "review" and body["lesson_id"] == WRITTEN_1
    assert "Task: The first five questions" in body["context"] and "Rubric:" in body["context"]
    assert last_text(body).startswith('Grade my answer. Start with a line "Score: N/10".') and last_text(body).endswith(ANSWER)
    expect(card.locator("details", has_text="Model answer")).to_be_visible()  # after your own answer, not before
    assert submit.is_enabled()

    ai.goto(server["url"] + "/#/review")
    ai.locator("h1", has_text="Review queue").wait_for()
    assert "The first five questions" not in ai.locator("#main").inner_text()  # 8/10 needs no review

    # A second, worse attempt replaces the grade, and the task shows in Review as low.
    grade["text"] = "Score: 3/10\n\nToo vague: no question about what happens today."
    open_lesson(ai, server, WRITTEN_1, first_visit=False)
    card = written_card(ai, "The first five questions")
    assert card.locator("textarea").input_value() == ANSWER
    card.locator("textarea").fill(ANSWER + " And then I stop.")
    card.get_by_role("button", name="Submit for grading").click()
    card.locator(".feedback", has_text="Score: 3/10").wait_for()
    assert "8/10" not in card.locator(".feedback").inner_text()
    saved = wait_data(ai, server, "progress.json", lambda p: p["written"][key]["feedback"].startswith("Score: 3/10"))["written"][
        key
    ]
    assert saved["answer"] == ANSWER + " And then I stop."

    ai.goto(server["url"] + "/#/review")
    ai.locator("h2", has_text="Written tasks below 7/10").wait_for()
    row = ai.locator("#main li", has_text="The first five questions")
    assert "3/10" in row.inner_text()
    assert row.locator("a").get_attribute("href") == f"#/lesson/{WRITTEN_1}"


def test_grade_with_single_line_breaks_keeps_one_line_per_rubric_item(ai, server):
    """A local model writes the grade with single line breaks: each line must stay its own line."""
    grade = "Score: 0/10\nAsks about the problem: Not met\nAsks how the work is done: Not met\n- Ask what happens today.\n- Ask for a number."
    fake_tutor(ai, lambda body: grade)
    open_lesson(ai, server, WRITTEN_1)
    card = written_card(ai, "The first five questions")
    card.locator("textarea").fill(ANSWER)
    card.get_by_role("button", name="Submit for grading").click()
    feedback = card.locator(".feedback")
    feedback.locator("li", has_text="Ask for a number.").wait_for()
    assert feedback.locator("p").first.inner_text() == "Score: 0/10"
    lines = feedback.locator("p").nth(1).inner_text().splitlines()
    assert lines == ["Asks about the problem: Not met", "Asks how the work is done: Not met"]
    assert feedback.locator("li").count() == 2
    ai.reload()  # the saved grade is drawn the same way
    written_card(ai, "The first five questions").locator(".feedback li").nth(1).wait_for()
    assert written_card(ai, "The first five questions").locator(".feedback p").first.inner_text() == "Score: 0/10"


def test_written_reply_without_a_score_is_kept_and_an_error_reply_is_not_saved(ai, server):
    key = f"{WRITTEN_2}#wr-summarise-a-long-answer"
    grade = {"text": "A fair summary. I cannot give it a number today."}
    fake_tutor(ai, lambda body: grade["text"])
    open_lesson(ai, server, WRITTEN_2)
    card = written_card(ai, "Summarise a long answer")
    card.locator("textarea").fill(ANSWER)
    card.get_by_role("button", name="Submit for grading").click()
    card.locator(".feedback", has_text="A fair summary.").wait_for()
    saved = wait_data(ai, server, "progress.json", lambda p: p["written"][key]["feedback"])["written"][key]
    assert saved == {"answer": ANSWER, "feedback": grade["text"]}
    ai.goto(server["url"] + "/#/review")
    ai.locator("h1", has_text="Review queue").wait_for()
    assert "Summarise a long answer" not in ai.locator("#main").inner_text()  # no score is not a low score

    # Later, the AI fails: the message shows, and the earlier feedback stays saved.
    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        ai.goto(f"{server['url']}/#/lesson/{WRITTEN_2}")
        ai.reload()
    card = written_card(ai, "Summarise a long answer")
    card.locator(".feedback", has_text="A fair summary.").wait_for()
    grade["text"] = "**Monthly budget reached** (\\$5.00 of \\$5.00). Raise MONTHLY_BUDGET_USD to go on."
    card.locator("textarea").fill(ANSWER + " A changed answer.")
    card.get_by_role("button", name="Submit for grading").click()
    card.locator(".feedback", has_text="Monthly budget reached").wait_for()
    card.locator(".feedback", has_text="Not saved: your earlier grade is kept.").wait_for()
    assert card.get_by_role("button", name="Submit for grading").is_enabled()
    assert read_data(server, "progress.json")["written"][key] == saved


def test_failed_regrade_in_the_same_visit_says_the_earlier_grade_is_kept(ai, server):
    lesson = "02-maths-for-fde/05-estimation"
    grade = {"text": "Score: 9/10\n\nClear and complete."}
    fake_tutor(ai, lambda body: grade["text"])
    open_lesson(ai, server, lesson)
    card = ai.locator(".block-card", has=ai.get_by_role("button", name="Submit for grading")).first
    card.locator("textarea").fill(ANSWER)
    card.get_by_role("button", name="Submit for grading").click()
    card.locator(".feedback", has_text="Score: 9/10").wait_for()
    wait_data(
        ai,
        server,
        "progress.json",
        lambda p: any(k.startswith(lesson) and v["feedback"].startswith("Score: 9/10") for k, v in p["written"].items()),
    )

    grade["text"] = "**API error:** overloaded."
    card.get_by_role("button", name="Submit for grading").click()
    card.locator(".feedback", has_text="API error:").wait_for()
    ai.wait_for_timeout(200)
    assert "earlier grade is kept" in card.locator(".feedback").inner_text()


def test_written_grade_that_could_not_be_saved_says_so(browser, server):
    lesson = "04-llm-engineering/01-llm-api-basics"
    with ai_page(browser, server) as page:
        fake_tutor(page, "Score: 8/10\n\nGood.")

        def progress(route):
            if route.request.method == "POST" and route.request.post_data_json.get("section") == "written":
                return route.fulfill(status=500, content_type="application/json", body='{"detail": "disk full"}')
            return route.continue_()

        page.route("**/api/progress", progress)
        open_lesson(page, server, lesson)
        card = page.locator(".block-card", has=page.get_by_role("button", name="Submit for grading")).first
        card.locator("textarea").fill(ANSWER)
        with page.expect_response(lambda r: r.url.endswith("/api/progress") and r.status == 500):
            card.get_by_role("button", name="Submit for grading").click()
        card.locator(".feedback", has_text="Score: 8/10").wait_for()
        page.wait_for_timeout(300)
        assert re.search(r"not saved|could not|server had an error", card.inner_text(), re.I)


def test_explain_it_in_your_own_words_is_graded_and_saved(ai, server):
    lesson = f"{PY}/14-async-python"
    key = f"{lesson}#explain"
    explanation = "Async code waits for slow things like the network without blocking the other tasks."
    sent = fake_tutor(ai, "Score: 6/10\n\nYou missed `await`.")
    open_lesson(ai, server, lesson)
    card = ai.locator(".practice .card").filter(has_text="Explain it back")
    box = card.get_by_label("Explain this lesson in your own words")
    card.get_by_role("button", name="Check my explanation").click()  # empty: nothing is sent
    assert sent == [] and card.locator(".feedback.show").count() == 0

    box.fill(explanation)
    card.get_by_role("button", name="Check my explanation").click()
    card.locator(".feedback", has_text="Score: 6/10").wait_for()
    assert card.locator(".feedback code").inner_text() == "await"
    saved = wait_data(ai, server, "progress.json", lambda p: p["written"][key]["feedback"])["written"][key]
    assert saved == {"answer": explanation, "feedback": "Score: 6/10\n\nYou missed `await`."}
    assert len(sent) == 1 and sent[0]["mode"] == "review" and sent[0]["lesson_id"] == lesson
    assert "explains the lesson in their own words" in sent[0]["context"]
    assert last_text(sent[0]).endswith(f"My explanation:\n{explanation}")

    with ai.expect_response(lambda r: "/api/chats/" in r.url):
        ai.reload()
    card = ai.locator(".practice .card").filter(has_text="Explain it back")
    card.locator(".feedback", has_text="Score: 6/10").wait_for()
    assert card.get_by_label("Explain this lesson in your own words").input_value() == explanation


# ---------- mock interviews ----------


def readiness(page, server):
    """The readiness card of the mock menu: (score in percent, {type: passes in the last 3})."""
    page.goto(server["url"] + "/#/mock")
    card = page.locator(".card", has_text="INTERVIEW READINESS")
    card.wait_for()
    rows = dict(re.findall(r"(.+?): (\d) / 3 passed", card.locator("ul").inner_text()))
    return int(card.locator(".stat").inner_text().rstrip("%")), {k.strip(): int(v) for k, v in rows.items()}


def test_two_mock_types_are_saved_with_verdicts_listed_and_change_readiness(ai, server):
    verdicts = {
        "behavioural": "**Ownership:** met.\nGAP: Give numbers in your results.\n\nVerdict: lean hire",
        "design-interviewer": "The design had no plan for failure.\n\nVerdict: no hire",
    }
    sent = fake_tutor(ai, interviewer(lambda mode: verdicts[mode]))
    score_before, rows_before = readiness(ai, server)

    ai.goto(server["url"] + "/#/mock/behavioural")
    one = run_mock(
        ai, server, "behavioural", "Verdict: lean hire", ["I owned the outage review.", "I told the customer the same day."]
    )
    assert ai.get_by_label("Your answer").is_disabled()  # the round is over
    assert one["verdict"] == "lean hire" and one["gaps"] == ["Give numbers in your results."]
    said = [m["content"] for m in one["messages"]]
    assert said[0].startswith("Hello. I am ready for the behavioural interview")
    assert said[1:6] == [
        "Interviewer turn 1",
        "I owned the outage review.",
        "Interviewer turn 3",
        "I told the customer the same day.",
        "Interviewer turn 5",
    ]
    assert said[6].startswith("FEEDBACK:") and said[7] == verdicts["behavioural"]
    assert all(s["mode"] == "behavioural" and s["context"] is None for s in sent)  # no editor: no code goes with it
    assert [len(s["messages"]) for s in sent] == [1, 3, 5, 7]

    ai.goto(server["url"] + "/#/mock/design-interviewer")
    two = run_mock(ai, server, "design-interviewer", "Verdict: no hire", ["I would put a queue in front.", "One region first."])
    assert two["verdict"] == "no hire" and two["id"] != one["id"]

    # Both are in the list of past mocks, and the readiness score went up by the one pass.
    score_after, rows_after = readiness(ai, server)
    assert rows_after["Behavioural"] == rows_before["Behavioural"] + 1
    assert rows_after["System design"] == rows_before["System design"]
    assert score_after > score_before
    history = ai.locator("table.history tbody tr")
    assert "lean hire" in history.filter(has_text="Behavioural").first.inner_text()
    row = history.filter(has_text="System design").first
    assert "no hire" in row.inner_text() and "8" in row.locator("td").nth(2).inner_text()

    # Open the saved transcript: the verdict and every message but the opening line.
    history.filter(has_text="Behavioural").first.get_by_role("link", name="Open").click()
    ai.locator("h1", has_text="Behavioural").wait_for()
    assert "Verdict: lean hire" in ai.locator("#main p", has_text="Verdict:").first.inner_text()
    transcript = ai.locator(".transcript .msg")
    assert transcript.count() == 7
    assert transcript.nth(1).inner_text().strip() == "I owned the outage review."
    assert "Give numbers in your results." in transcript.last.inner_text()


def test_coding_mock_has_an_editor_and_share_sends_the_code(ai, server):
    sent = fake_tutor(ai, interviewer(lambda mode: "Clean solution.\n\nVerdict: hire"))
    ai.goto(server["url"] + "/#/mock/coding-interviewer")
    ai.locator(".mock-editor .CodeMirror").wait_for()
    share = ai.get_by_role("button", name="Share code with interviewer")
    share.click()  # before Start: nothing is sent
    assert sent == [] and ai.locator("#main .msg").count() == 0

    ai.get_by_role("button", name="Start", exact=True).click()
    log = ai.locator("#main .chat-log")
    log.locator(".msg.assistant", has_text="Interviewer turn 1").wait_for()
    assert sent[0]["context"] is None and sent[0]["mode"] == "coding-interviewer"
    code = "def two_sum(nums, target):\n    return []  # SHARE-MARK\n"
    ai.evaluate("(code) => document.querySelector('.mock-editor .CodeMirror').CodeMirror.setValue(code)", code)
    share.click()
    log.locator(".msg.assistant", has_text="Interviewer turn 3").wait_for()
    assert sent[1]["context"] == f"Candidate's current code:\n{code}"
    assert last_text(sent[1]) == "Here is my current code. Please look at it."
    assert log.locator(".msg.user", has_text="Here is my current code").count() == 1

    ai.get_by_label("Your answer").fill("It is O(n) with a dictionary.")
    ai.get_by_label("Your answer").press("Enter")
    log.locator(".msg.assistant", has_text="Interviewer turn 5").wait_for()
    assert "SHARE-MARK" in sent[2]["context"]  # a typed answer also carries the code
    ai.get_by_role("button", name="Get feedback").click()
    log.locator(".msg.assistant", has_text="Verdict: hire").wait_for()
    assert "SHARE-MARK" in sent[3]["context"]
    saved = wait_data(
        ai, server, "mocks.json", lambda d: any(m["mode"] == "coding-interviewer" and m["verdict"] == "hire" for m in d.values())
    )
    assert sum(len(m["messages"]) == 8 for m in saved.values() if m["mode"] == "coding-interviewer") == 1
    share.click()  # after the feedback: the round is over
    assert len(sent) == 4


LOOP_ROUNDS = [
    ("coding-interviewer", "Live coding"),
    ("decomposition", "Decomposition"),
    ("customer-case", "Customer case"),
    ("deep-dive", "Project deep dive"),
    ("behavioural", "Behavioural"),
]


def test_loop_day_from_start_to_result(ai, server):
    """Start a loop day, do the five rounds in order, and read the result."""
    fake_tutor(
        ai,
        interviewer(
            lambda mode: "Verdict: strong hire" if mode == "coding-interviewer" else "Solid round.\n\nVerdict: lean hire"
        ),
    )
    # Start times are kept to the second, and a round counts when it started at or after the loop day:
    # wait until the clock has passed the start of the mocks of the tests before this one.
    newest = max((m["started"] for m in (read_data(server, "mocks.json", {}) or {}).values()), default="")
    ai.wait_for_function(
        "(newest) => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 19) > newest }",
        arg=newest,
    )  # the page saves the start on the local clock
    ai.goto(server["url"] + "/#/loop")
    ai.get_by_role("button", name="Start a loop day").click()
    table = ai.locator("table.history tbody")
    table.wait_for()
    assert table.locator("tr").count() == 5 and table.get_by_text("not started").count() == 5
    ai.get_by_text("0 of 5 rounds have a verdict.").wait_for()

    for done, (mode, title) in enumerate(LOOP_ROUNDS, start=1):
        row = ai.locator("table.history tbody tr").filter(has_text=title)
        row.get_by_role("link", name="Start").click()
        ai.locator("h2", has_text=title).wait_for()
        run_mock(ai, server, mode, "Verdict:")
        ai.locator("#main").get_by_role("link", name="← All mocks").wait_for()
        ai.goto(server["url"] + "/#/loop")
        row = ai.locator("table.history tbody tr").filter(has_text=title)
        row.get_by_role("link", name="Open").wait_for()
        assert "4 turns" in row.inner_text()
        assert ("strong hire" if mode == "coding-interviewer" else "lean hire") in row.inner_text()
        if done < 5:
            ai.get_by_text(f"{done} of 5 rounds have a verdict.").wait_for()

    result = ai.locator(".card", has_text="LOOP RESULT")
    result.wait_for()
    assert result.locator(".stat").inner_text() == "80%"  # (4 + 3 + 3 + 3 + 3) of 20 points
    assert "Likely offer." in result.inner_text()

    ai.reload()  # the loop day is remembered in this browser
    ai.locator(".card", has_text="LOOP RESULT").wait_for()
    ai.get_by_role("button", name="End this loop day").click()
    ai.get_by_role("button", name="Start a loop day").wait_for()
    assert ai.locator("table.history").count() == 0


def test_loop_day_with_five_lean_hires_does_not_name_zero_weak_rounds(ai, server):
    path = server["data"] / "mocks.json"
    seeded = {
        f"2999010100{i}000-{mode}": {
            "id": f"2999010100{i}000-{mode}",
            "mode": mode,
            "started": f"2999-01-01T00:{i}0:00",
            "messages": [{"role": "user", "content": "Hello."}, {"role": "assistant", "content": "Verdict: lean hire"}],
            "verdict": "lean hire",
            "scenario_id": None,
            "gaps": [],
        }
        for i, (mode, _) in enumerate(LOOP_ROUNDS, start=1)
    }
    path.write_text(json.dumps({**(read_data(server, "mocks.json", {}) or {}), **seeded}), encoding="utf-8")
    try:
        ai.evaluate("localStorage.setItem('fde-loop-day', JSON.stringify({ started: '2999-01-01T00:00:00' }))")
        ai.goto(server["url"] + "/#/loop")
        result = ai.locator(".card", has_text="LOOP RESULT")
        result.wait_for()
        assert result.locator(".stat").inner_text() == "75%"
        assert "Weak rounds: ." not in result.inner_text()
    finally:
        kept = {k: v for k, v in (read_data(server, "mocks.json", {}) or {}).items() if k not in seeded}
        path.write_text(json.dumps(kept), encoding="utf-8")


def test_interviewer_line_with_the_word_hire_is_not_a_verdict(ai, server):
    fake_tutor(ai, "I regret the decision to hire your firm. Why is the rollout three weeks late?")
    _, before = readiness(ai, server)
    ai.goto(server["url"] + "/#/mock/client-roleplay")
    ai.get_by_role("button", name="Start", exact=True).click()
    ai.locator("#main .msg.assistant", has_text="three weeks late").wait_for()
    wait_data(
        ai, server, "mocks.json", lambda d: any(m["mode"] == "client-roleplay" and len(m["messages"]) == 2 for m in d.values())
    )
    ai.once("dialog", lambda dialog: dialog.accept())  # leave the running mock
    _, after = readiness(ai, server)
    row = ai.locator("table.history tbody tr").filter(has_text="Hard client conversation").first
    assert "no verdict yet" in row.inner_text()
    assert after["Hard client conversation"] == before["Hard client conversation"]


def test_failed_feedback_can_be_asked_for_again(ai, server):
    def handle(route):
        if last_text(route.request.post_data_json).startswith("FEEDBACK"):
            return route.abort("connectionfailed")
        route.fulfill(status=200, content_type="text/plain; charset=utf-8", body="Here is a broken program.")

    ai.route("**/api/tutor", handle)
    ai.goto(server["url"] + "/#/mock/debugging")
    ai.get_by_role("button", name="Start", exact=True).click()
    ai.locator("#main .msg.assistant", has_text="broken program").wait_for()
    ai.get_by_role("button", name="Get feedback").click()
    ai.locator("#main .msg.assistant", has_text="Cannot reach the app server").wait_for()
    wait_data(ai, server, "mocks.json", lambda d: any(m["mode"] == "debugging" and len(m["messages"]) == 4 for m in d.values()))
    assert ai.get_by_role("button", name="Get feedback").is_enabled()


# ---------- the AI is off ----------


def test_with_the_ai_off_every_ai_button_is_off_or_says_why(page, server):
    open_lesson(page, server, f"{PY}/02-strings")
    panel = page.locator(".practice")
    assert "The AI practice tools are off." in panel.locator(".notice").first.inner_text()
    assert "Anthropic API key in Settings" in panel.locator(".notice").first.inner_text()
    for name in ("New exercise", "Easier exercise", "Harder exercise", "Start quiz", "Make flashcards", "Check my explanation"):
        assert panel.get_by_role("button", name=name).is_disabled(), name

    # An exercise button still opens the tutor, which says that it is not set up.
    page.locator(".block-card").filter(has_text="Parse a log line").get_by_role("button", name="Explain my error").click()
    page.locator("#tutorLog .notice", has_text="Tutor not set up.").wait_for()
    replies(page).filter(has_text="No API key found").wait_for()
    page.locator("#tutorSend", has_text="Send").wait_for()

    open_lesson(page, server, WRITTEN_1)
    assert written_card(page, "The first five questions").get_by_role("button", name="Submit for grading").is_disabled()
    assert page.locator(".practice").get_by_role("button", name="New scenario").is_disabled()

    page.goto(server["url"] + "/#/loop")
    assert page.get_by_role("button", name="Start a loop day").is_disabled()
    page.goto(server["url"] + "/#/mock")
    page.locator(".notice", has_text="Mock interviews need the AI tutor.").wait_for()
    page.goto(server["url"] + "/#/mock/coding-interviewer")
    start = page.get_by_role("button", name="Start", exact=True)
    assert start.is_disabled() and "Settings" in start.get_attribute("title")
    assert page.get_by_role("button", name="Get feedback").is_disabled()
    page.get_by_role("button", name="Share code with interviewer").click()
    assert page.locator("#main .msg").count() == 0
    page.locator(".room-note").get_by_role("link", name="Set it up in Settings").click()
    page.get_by_role("button", name="Save key").wait_for()  # the Settings page, where the key goes


def test_ai_off_notices_in_a_lesson_and_the_tutor_lead_to_settings(page, server):
    open_lesson(page, server, f"{PY}/03-conditions")
    open_tutor(page)
    page.locator("#tutorLog .notice", has_text="Tutor not set up.").wait_for()
    assert page.locator(".practice .notice").first.locator('a[href="#/settings"]').count() == 1
    assert page.locator("#tutorLog .notice").locator('a[href="#/settings"]').count() == 1


# ---------- read aloud ----------


def test_read_aloud_switch_is_remembered_and_speaks_plain_words(browser, server):
    with ai_page(browser, server, init_script=FAKE_VOICE) as page:
        lesson = f"{PY}/15-messy-real-data"
        answer = {"text": "Silent answer."}
        fake_tutor(page, lambda body: answer["text"])
        open_lesson(page, server, lesson)
        open_tutor(page)
        speaker = page.locator("#tutorSpeak")
        assert speaker.is_visible() and speaker.get_attribute("aria-pressed") == "false"

        ask(page, "one")  # the switch is off: nothing is read
        replies(page).filter(has_text="Silent answer.").wait_for()
        wait_data(page, server, "chats.json", lambda chats: len(chats[lesson]) == 2)
        assert page.evaluate("window.__said") == []

        speaker.click()
        assert speaker.get_attribute("aria-pressed") == "true" and "Test voice" in speaker.get_attribute("title")
        with page.expect_response(lambda r: "/api/chats/" in r.url):
            page.reload()
        page.locator("article h1").wait_for()
        open_tutor(page)
        assert page.locator("#tutorSpeak").get_attribute("aria-pressed") == "true"  # remembered

        answer["text"] = (
            "A **filter** keeps rows [POINT:heading-1:this part].\n\n```python\nrows = [r for r in rows if r]\n```\n\n"
            "- Drop empty rows\n- Keep `None` out\n\nRead [the guide](https://docs.example/clean) first."
        )
        ask(page, "two")
        replies(page).last.locator("pre code").wait_for()
        page.wait_for_function("() => window.__said.length >= 3")
        said = " ".join(page.evaluate("window.__said"))
        assert said == "A filter keeps rows. The code is in the chat. Drop empty rows Keep None out Read the guide first."

        answer["text"] = "**API error:** overloaded."  # an error message is not read aloud
        count = len(page.evaluate("window.__said"))
        ask(page, "three")
        replies(page).last.locator("strong", has_text="API error:").wait_for()
        wait_data(page, server, "chats.json", lambda chats: len(chats[lesson]) == 6)
        assert len(page.evaluate("window.__said")) == count

        page.locator("#tutorSpeak").click()
        assert page.locator("#tutorSpeak").get_attribute("aria-pressed") == "false"
        answer["text"] = "Quiet again."
        ask(page, "four")
        replies(page).filter(has_text="Quiet again.").wait_for()
        wait_data(page, server, "chats.json", lambda chats: len(chats[lesson]) == 8)
        assert len(page.evaluate("window.__said")) == count


# ---------- two tabs on one chat, and saves that fail ----------


def test_two_tabs_on_the_same_lesson_keep_both_tabs_messages(ai, server):
    lesson = "02-maths-for-fde/01-big-o-and-logarithms"
    other = ai.context.new_page()
    other.route("**/api/curriculum", _ai_on)
    for tab in (ai, other):
        fake_tutor(tab, lambda body: f"Reply to: {last_text(body)}")
        open_lesson(tab, server, lesson)  # both tabs load the (empty) chat before either one asks
    ask(ai, "from tab one")
    replies(ai).filter(has_text="Reply to: from tab one").wait_for()
    wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 2)

    ask(other, "from tab two")
    replies(other).filter(has_text="Reply to: from tab two").wait_for()
    saved = wait_data(other, server, "chats.json", lambda chats: len(chats[lesson]) == 4)
    assert [m["content"] for m in saved[lesson] if m["role"] == "user"] == ["from tab one", "from tab two"]
    assert other.locator("#tutorLog .msg.user").all_inner_texts() == ["from tab one", "from tab two"]

    # Back in the first tab, the next question goes after the other tab's messages.
    ask(ai, "tab one again")
    replies(ai).filter(has_text="Reply to: tab one again").wait_for()
    saved = wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 6)
    assert [m["content"] for m in saved[lesson] if m["role"] == "user"] == ["from tab one", "from tab two", "tab one again"]


def test_chat_that_could_not_be_saved_says_so_and_can_be_saved_later(ai, server):
    lesson = "02-maths-for-fde/02-binary-powers-and-counting"
    fake_tutor(ai, "An answer worth keeping.")
    open_lesson(ai, server, lesson)
    ai.route("**/api/chats/**", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    ask(ai, "keep this")
    notice = ai.locator("#tutorLog .save-failed")
    notice.wait_for()
    assert "This chat is not saved" in notice.inner_text()
    assert replies(ai).filter(has_text="An answer worth keeping.").count() == 1  # the reply itself stays
    assert lesson not in (read_data(server, "chats.json", {}) or {})

    ai.unroute("**/api/chats/**")
    notice.get_by_role("button", name="Save it now").click()
    notice.wait_for(state="detached")
    saved = wait_data(ai, server, "chats.json", lambda chats: len(chats[lesson]) == 2)
    assert saved[lesson][1]["content"] == "An answer worth keeping."


def test_mock_that_could_not_be_saved_says_so_and_the_next_message_saves_it(ai, server):
    fake_tutor(ai, interviewer(lambda mode: "Fine.\n\nVerdict: lean hire"))
    before = {m["id"] for m in mocks_of(server, "client-roleplay")}
    ai.goto(server["url"] + "/#/mock/client-roleplay")
    ai.route("**/api/mocks/*", lambda route: route.abort() if route.request.method == "PUT" else route.continue_())
    ai.get_by_role("button", name="Start", exact=True).click()
    log = ai.locator("#main .chat-log")
    log.locator(".msg.assistant", has_text="Interviewer turn 1").wait_for()
    notice = ai.locator("#main .save-failed")
    notice.wait_for()
    assert notice.inner_text().startswith("Not saved")
    assert not {m["id"] for m in mocks_of(server, "client-roleplay")} - before

    ai.unroute("**/api/mocks/*")
    ai.get_by_label("Your answer").fill("I understand the delay is a problem for you.")
    ai.get_by_label("Your answer").press("Enter")
    log.locator(".msg.assistant", has_text="Interviewer turn 3").wait_for()
    notice.wait_for(state="detached")
    wait_data(
        ai,
        server,
        "mocks.json",
        lambda d: any(m["id"] not in before and len(m["messages"]) == 4 for m in d.values() if m["mode"] == "client-roleplay"),
    )
