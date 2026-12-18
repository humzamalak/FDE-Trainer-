"""End-to-end tests for things that go wrong, and things users do that developers forget.

The server stops or restarts, damaged data files, two tabs, odd addresses, the keyboard, small
screens, a blocked localStorage, long and non-Latin input, the token and the colour schemes.

Most tests use the shared `server` of conftest.py. Tests that stop the server or damage its data
files use `scratch`: a second copy of the app, started here, that can be wiped and restarted.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from conftest import _wait_progress  # noqa: E402  (tests/e2e/conftest.py)

ROOT = Path(__file__).resolve().parents[2]

STRINGS = "01-python-from-zero/02-strings"
CONDITIONS = "01-python-from-zero/03-conditions"
LOOPS = "01-python-from-zero/04-loops"
LISTS = "01-python-from-zero/05-lists"
DICTS = "01-python-from-zero/06-dicts-and-sets"
FUNCTIONS = "01-python-from-zero/07-functions"
CHECKLIST_LESSON = "07-interview-ready/04-project-deep-dive"
LOOPS_EXERCISE = LOOPS + "#ex-sum-of-even-numbers"

# The top-level pages: address -> the heading the user sees.
PAGES = {
    "#/": "Zero to interview-ready",
    "#/today": "Today",
    "#/playground": "Playground",
    "#/drill": "Timed drill",
    "#/drill/due": "Timed drill",
    "#/review": "Review queue",
    "#/mock": "Mock interviews",
    "#/jobs": "Job search tracker",
    "#/settings": "Settings and data",
    "#/placement": "Placement test",
}


# ---------- a second server that a test may stop, restart and damage ----------


class App:
    """One copy of the app on its own port and data folder, started the same way as conftest.py does."""

    def __init__(self, data: Path):
        self.data = data
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.proc: subprocess.Popen | None = None
        self.log = None

    def start(self) -> None:
        env = {
            **os.environ,
            "FDE_DATA_DIR": str(self.data),
            "ANTHROPIC_API_KEY": "",
            "AI_BACKEND": "api",
            "CLICKY_AUTOSTART": "off",
            "CLICKY_PATH": str(self.data / "no-clicky"),  # never your own Clicky's settings
            "LOCAL_MODEL": "",  # and no Ollama started for the local model
            "FDE_ENV_FILE": str(self.data / "test.env"),
            "FDE_PROFILE_FILE": str(self.data / "profile.md"),
        }
        for name in ("AI_BACKEND_TUTOR", "AI_BACKEND_GRADING", "AI_BACKEND_MOCK", "AI_BACKEND_GENERATE"):
            env[name] = ""
        self.log = (self.data / "server.log").open("ab")
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=ROOT,
            env=env,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        for _ in range(150):
            try:
                urllib.request.urlopen(f"{self.url}/api/health", timeout=1)
                return
            except OSError:
                time.sleep(0.1)
        self.stop()
        pytest.fail("the scratch server did not start: " + (self.data / "server.log").read_text(errors="replace"))

    def stop(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            self.proc.wait(timeout=10)
            self.proc = None
        if self.log is not None:
            self.log.close()
            self.log = None

    def wipe(self) -> None:
        """Empty the data folder (the server reads its files on every request)."""
        for path in self.data.iterdir():
            if path.name != "server.log":
                path.unlink()

    def fresh(self) -> App:
        """Running, with no data."""
        self.wipe()
        if self.proc is None:
            self.start()
        return self


@pytest.fixture(scope="module")
def scratch(tmp_path_factory):
    app = App(tmp_path_factory.mktemp("scratch"))
    try:
        app.start()
        yield app
    finally:
        app.stop()


# ---------- helpers ----------


@contextmanager
def visit(browser, url, path="/#/", ready=".track-card", init_script=None, before=None, **options):
    """Open the app in a new browser context. Gives (page, errors): errors is the list of JavaScript
    errors of the page, also promise rejections that nothing caught. Requests to other hosts are blocked."""
    options.setdefault("viewport", {"width": 1280, "height": 900})
    context = browser.new_context(**options)
    context.set_default_timeout(20000)
    context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url) else route.abort())
    if init_script:
        context.add_init_script(init_script)
    # Requests on their way. A save that is still running when the test ends would write its
    # data back after the next test has emptied the data folder.
    running: set = set()
    context.on("request", lambda r: running.add(r) if "/api/" in r.url else None)
    context.on("requestfinished", lambda r: running.discard(r))
    context.on("requestfailed", lambda r: running.discard(r))
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    if before:
        before(pg)
    try:
        pg.goto(url + path)
        if ready:
            pg.wait_for_selector(ready)
        yield pg, errors
    finally:
        for _ in range(60):
            if not running or pg.is_closed():
                break
            pg.wait_for_timeout(50)  # lets Playwright deliver the "finished" events
        context.close()


def go(pg, address, heading=None):
    """Change the #/ address in the open page, as a click on a link does, and wait for the heading."""
    pg.evaluate("h => { location.hash = h; }", address)
    if heading:
        pg.locator("#main h1", has_text=heading).first.wait_for()


def arrive(pg, address) -> str:
    """Go to a top-level page and return what the user gets: its heading, or the text of the error notice."""
    go(pg, address)
    pg.wait_for_function(
        "want => !!document.querySelector('#main .notice.route-error, #main > .inner > .notice:first-child')"
        " || document.querySelector('#main h1')?.textContent === want",
        arg=PAGES[address],
    )
    heading = pg.locator("#main h1")
    return heading.inner_text() if heading.count() else main_text(pg)


def open_lesson(pg, lesson_id):
    go(pg, f"#/lesson/{lesson_id}")
    # The lesson list marks the open lesson in the same step that draws its text.
    pg.wait_for_function(
        "id => document.querySelector('#sidebar a.active')?.getAttribute('href') === '#/lesson/' + id"
        " && !!document.querySelector('article .lesson-nav')",
        arg=lesson_id,
    )


def done_button(pg):
    return pg.locator(".lesson-nav button")


def mark_complete(pg):
    """Click "Mark lesson complete", and "Mark complete anyway" when the lesson still has open items."""
    done_button(pg).click()
    anyway = pg.get_by_role("button", name="Mark complete anyway")
    anyway.or_(pg.locator(".lesson-nav button", has_text="Completed")).first.wait_for()
    if anyway.count():
        anyway.click()
    pg.locator(".lesson-nav button", has_text="Completed").wait_for()


def add_application(pg):
    """Click "Add application" in the job tracker and wait for the new, empty row: the last one.
    The page is drawn again with the rows the server has, so rows from another tab can appear too."""
    rows = pg.locator("#main tbody tr:not(.empty-row)")
    before = rows.count()
    pg.get_by_role("button", name="Add application").click()
    pg.wait_for_function("n => document.querySelectorAll('#main tbody tr:not(.empty-row)').length > n", arg=before)


def read_progress(data: Path) -> dict:
    return json.loads((data / "progress.json").read_text(encoding="utf-8"))


def token_of(pg) -> str:
    return pg.evaluate("document.querySelector('meta[name=\"fde-token\"]').content")


def main_text(pg) -> str:
    return pg.locator("#main").inner_text()


# Every /api call of the page waits 250 ms first, so a page change is "slow". window.__busy()
# is true while a call is on its way or ended less than 400 ms ago.
SLOW_API = """
(() => {
  const real = window.fetch.bind(window);
  let pending = 0, last = 0;
  window.fetch = async (...args) => {
    const url = String(args[0] && args[0].url ? args[0].url : args[0]);
    if (!url.includes('/api/')) return real(...args);
    pending += 1;
    try { await new Promise((r) => setTimeout(r, 250)); return await real(...args); }
    finally { pending -= 1; last = performance.now(); }
  };
  window.__busy = () => pending > 0 || performance.now() - last < 400;
})();
"""


# ---------- the server stops, restarts, or is not there at start ----------


def test_server_stops_and_restarts_page_says_so_and_progress_is_kept(browser, scratch):
    scratch.fresh()
    with visit(browser, scratch.url) as (pg, errors):
        open_lesson(pg, STRINGS)
        mark_complete(pg)
        _wait_progress({"data": scratch.data}, lambda p: STRINGS in p["lessons"])

        scratch.stop()
        pg.locator(".topbar nav a", has_text="Today").click()
        pg.locator("#main .notice", has_text="Cannot reach the app server").wait_for()
        assert "start.cmd" in main_text(pg)  # it says what to do
        assert pg.get_by_role("button", name="Try again").is_visible()

        scratch.start()  # a new start has a new token: the open page is out of date
        pg.get_by_role("button", name="Try again").click()
        pg.locator("#main .notice", has_text="Reload the page").wait_for()

        pg.reload()
        pg.locator("#main h1", has_text="Today").wait_for()
        open_lesson(pg, STRINGS)
        assert "Completed" in done_button(pg).inner_text()
        assert STRINGS in read_progress(scratch.data)["lessons"]
        assert not errors


def test_page_change_while_the_network_is_down_recovers_without_reload(browser, server):
    with visit(browser, server["url"]) as (pg, errors):
        pg.route("**/api/**", lambda route: route.abort())
        pg.locator(".topbar nav a", has_text="Review").click()
        pg.locator("#main .notice", has_text="Cannot reach the app server").wait_for()
        pg.unroute("**/api/**")
        pg.get_by_role("button", name="Try again").click()
        pg.locator("#main h1", has_text="Review queue").wait_for()
        assert pg.title() == "Review queue · FDE Trainer"
        assert not errors


def test_start_up_error_retries_by_itself_and_with_the_button(browser, server):
    def no_api(pg):
        pg.route("**/api/curriculum", lambda route: route.abort())

    # The server comes back: the page tries again by itself (after 2 seconds), no click needed.
    with visit(browser, server["url"], ready=None, before=no_api) as (pg, errors):
        pg.locator("#main h1", has_text="The app server is not answering").wait_for()
        assert "Cannot reach the app server" in main_text(pg)
        assert "Trying again in" in main_text(pg)
        pg.unroute("**/api/curriculum")
        pg.wait_for_selector(".track-card", timeout=10000)
        pg.locator(".topbar nav a", has_text="Today").click()  # the page was wired after the late start
        pg.locator("#main h1", has_text="Today").wait_for()
        assert not errors

    with visit(browser, server["url"], ready=None, before=no_api) as (pg, errors):
        pg.get_by_role("button", name="Try now").click()  # still down: the error stays, the page is not blank
        pg.locator("#main h1", has_text="The app server is not answering").wait_for()
        pg.unroute("**/api/curriculum")
        pg.get_by_role("button", name="Try now").click()
        pg.wait_for_selector(".track-card")
        assert pg.locator("#main h1").count() == 1
        assert not errors


def test_slow_server_at_start_shows_loading_then_the_dashboard(browser, server):
    with visit(browser, server["url"], ready=None, init_script=SLOW_API) as (pg, errors):
        assert "Loading" in main_text(pg)
        pg.wait_for_selector(".track-card")
        assert not errors


def test_job_tracker_says_when_a_change_was_not_saved(browser, server):
    with visit(browser, server["url"], "/#/jobs", ready="#main h1") as (pg, errors):
        add_application(pg)
        pg.route("**/api/progress", lambda route: route.abort())
        company = pg.get_by_label("Company").last
        company.fill("Not Saved Ltd")
        company.press("Tab")
        pg.wait_for_function(
            "() => /cannot reach|not saved|could not|failed/i.test(document.querySelector('#main').innerText)", timeout=3000
        )
        assert not errors


def test_checklist_tick_that_was_not_saved_is_not_shown_as_saved(browser, server):
    with visit(browser, server["url"]) as (pg, errors):
        open_lesson(pg, CHECKLIST_LESSON)
        box = pg.locator(".checklist input[type=checkbox]").nth(2)
        pg.route("**/api/progress", lambda route: route.abort())
        box.check()
        pg.wait_for_function(
            "() => !document.querySelectorAll('.checklist input')[2].checked"
            " || /cannot reach|not saved|could not|failed/i.test(document.querySelector('#main').innerText)",
            timeout=3000,
        )
        assert not errors


def test_mark_complete_says_when_it_was_not_saved(browser, server):
    with visit(browser, server["url"]) as (pg, errors):
        open_lesson(pg, FUNCTIONS)
        pg.route("**/api/progress", lambda route: route.abort())
        done_button(pg).click()
        anyway = pg.get_by_role("button", name="Mark complete anyway")
        if anyway.count():
            anyway.click()
        pg.wait_for_function(
            "() => /cannot reach|not saved|could not|failed/i.test(document.querySelector('#main').innerText)", timeout=3000
        )
        assert not errors


# ---------- two tabs, two browsers, and the browser copy of the progress ----------


def test_two_tabs_mark_different_lessons_and_both_are_kept(browser, server):
    with visit(browser, server["url"]) as (a, errors_a):
        b = a.context.new_page()
        errors_b: list[str] = []
        b.on("pageerror", lambda e: errors_b.append(str(e)))
        b.goto(server["url"] + "/#/")
        b.wait_for_selector(".track-card")
        open_lesson(b, LISTS)  # tab B loads its progress before tab A changes anything
        open_lesson(a, CONDITIONS)
        mark_complete(a)
        _wait_progress(server, lambda p: CONDITIONS in p["lessons"])
        mark_complete(b)
        progress = _wait_progress(server, lambda p: LISTS in p["lessons"])
        assert CONDITIONS in progress["lessons"]
        for tab in (a, b):
            tab.reload()
            tab.locator(".lesson-nav button", has_text="Completed").wait_for()
            ticks = tab.locator("#sidebar a", has_text="✓")
            assert ticks.filter(has_text="Conditions").count() == 1
            assert ticks.filter(has_text="Lists").count() == 1
        assert not errors_a and not errors_b


def test_two_tabs_add_job_applications_and_both_are_kept(browser, server):
    with visit(browser, server["url"], "/#/jobs", ready="#main h1") as (a, _):
        b = a.context.new_page()
        b.goto(server["url"] + "/#/jobs")
        b.locator("#main h1", has_text="Job search tracker").wait_for()
        for tab, name in ((a, "Tab A Ltd"), (b, "Tab B Ltd")):
            add_application(tab)
            company = tab.get_by_label("Company").last
            company.fill(name)
            company.press("Tab")
            _wait_progress(server, lambda p, name=name: any(r.get("company") == name for r in p["applications"]))
        companies = [r.get("company") for r in read_progress(server["data"])["applications"]]
        assert "Tab A Ltd" in companies and "Tab B Ltd" in companies


def test_older_browser_copy_does_not_undo_newer_work_and_a_newer_copy_restores_a_lost_file(browser, server):
    with visit(browser, server["url"]) as (first, errors):
        open_lesson(first, DICTS)
        mark_complete(first)
        _wait_progress(server, lambda p: DICTS in p["lessons"])
        # A second browser loads now: its copy says the lesson is complete.
        with visit(browser, server["url"]) as (second, errors2):
            assert second.evaluate("JSON.parse(localStorage.getItem('fde-trainer-progress')).lessons")[DICTS]
            done_button(first).click()  # undo in the first browser
            _wait_progress(server, lambda p: DICTS not in p["lessons"])
            second.reload()  # the second browser sends its older copy
            second.wait_for_selector(".track-card")
            open_lesson(second, DICTS)
            assert done_button(second).inner_text() == "Mark lesson complete"
            assert DICTS not in read_progress(server["data"])["lessons"]
            assert not errors2

        # The file is lost: the browser copy, which is not older, brings the progress back.
        mark_complete(first)
        before = _wait_progress(server, lambda p: DICTS in p["lessons"])
        (server["data"] / "progress.json").unlink()
        first.reload()
        first.locator(".lesson-nav button", has_text="Completed").wait_for()
        after = _wait_progress(server, lambda p: DICTS in p["lessons"])
        assert after["lessons"] == before["lessons"]
        assert after["applications"] == before["applications"]
        assert not errors


# ---------- damaged data files ----------

TRUNCATED = b'{"lessons": {"01-python-from-zero/02-strings": "2026-01-05T10:00:00"}, "exercises": {'
A_LIST = json.dumps([{"lessons": {STRINGS: "2026-01-05T10:00:00"}}]).encode()
NOT_TEXT = b"\xff\xfe\x00\x00progress\x9d\x81 not text at all"
WRONG_TYPES = json.dumps(
    {"lessons": {STRINGS: "2026-01-05T10:00:00"}, "srs": {LOOPS_EXERCISE: "tomorrow"}, "exercises": {LOOPS_EXERCISE: "yes"}}
).encode()


def kept_somewhere(data: Path, original: bytes) -> bool:
    """True when some file in the data folder still has the exact bytes of the damaged file."""
    return any(p.read_bytes() == original for p in data.iterdir() if p.is_file())


def set_aside(data: Path, name: str) -> list[str]:
    """The copies the app made of a damaged file: <name>.damaged-<date>-<time>.json."""
    stem = name.removesuffix(".json")
    return sorted(p.name for p in data.iterdir() if p.name.startswith(stem + ".damaged-") and p.suffix == ".json")


@pytest.mark.parametrize(
    ("content", "damaged"),
    [
        pytest.param(TRUNCATED, True, id="cut-off-json"),
        pytest.param(b"", True, id="empty-file"),
        pytest.param(A_LIST, True, id="a-list"),
        pytest.param(NOT_TEXT, True, id="not-text"),
        pytest.param(WRONG_TYPES, False, id="wrong-types-inside"),  # a good file with bad entries: they are left out
    ],
)
def test_damaged_progress_file_app_starts_and_keeps_a_copy(browser, scratch, content, damaged):
    scratch.fresh()
    (scratch.data / "progress.json").write_bytes(content)
    with visit(browser, scratch.url, ready=None) as (pg, errors):
        pg.wait_for_selector(".track-card", timeout=8000)  # not the start-up error, not a blank page
        if damaged:  # the dashboard says that the file was set aside, and under which name
            copies = set_aside(scratch.data, "progress.json")
            assert len(copies) == 1
            notice = pg.locator("#main .notice", has_text="damaged data file")
            assert copies[0] in notice.inner_text()
            notice.get_by_role("button", name="OK").click()
            assert notice.count() == 0
        assert arrive(pg, "#/today") == "Today"
        go(pg, "#/jobs", "Job search tracker")
        add_application(pg)
        assert len(read_progress(scratch.data)["applications"]) == 1
        go(pg, "#/", "Zero to interview-ready")
        pg.wait_for_selector(".track-card")
        if damaged:  # said once; (the other case can still show the files of the tests before it)
            assert pg.locator("#main .notice", has_text="damaged data file").count() == 0
        assert not errors
    if damaged:
        assert set_aside(scratch.data, "progress.json") == copies  # one copy, made once
        assert kept_somewhere(scratch.data, content), sorted(p.name for p in scratch.data.iterdir())
    else:
        assert not set_aside(scratch.data, "progress.json")
        assert STRINGS in read_progress(scratch.data)["lessons"]  # the good part of the file is kept


def test_progress_file_with_unknown_keys_and_old_block_ids_is_read_and_kept(browser, scratch):
    scratch.fresh()
    old = {
        "lessons": {STRINGS: "2026-01-05T10:00:00"},
        "exercises": {LOOPS + "#exercise-0": {"passed": True, "code": "def sum_even(nums):\n    return 0\n"}},
        "from_a_newer_version": {"keep": ["me", 1]},
    }
    (scratch.data / "progress.json").write_text(json.dumps(old), encoding="utf-8")
    with visit(browser, scratch.url) as (pg, errors):
        assert pg.locator("#sidebar .track-title", has_text="Python from zero").locator(".muted").inner_text().startswith("1/")
        open_lesson(pg, LOOPS)
        card = pg.locator(".block-card").filter(has_text="Sum of even numbers")
        assert "return 0" in card.locator(".CodeMirror").first.evaluate("node => node.CodeMirror.getValue()")
        mark_complete(pg)
        progress = _wait_progress({"data": scratch.data}, lambda p: LOOPS in p["lessons"])
        assert progress["from_a_newer_version"] == {"keep": ["me", 1]}
        assert progress["exercises"][LOOPS_EXERCISE]["passed"] is True
        assert STRINGS in progress["lessons"]
        assert not errors


@pytest.mark.parametrize(
    ("name", "content"),
    [
        pytest.param("chats.json", b'{"general": [{"role": "user", "content": "hi"', id="chats-cut-off"),
        pytest.param("generated.json", b"{oops", id="generated-cut-off"),
        pytest.param("mocks.json", b"", id="mocks-empty"),
        pytest.param("usage.json", b"{oops", id="usage-cut-off"),
        pytest.param("chats.json", b"[1, 2]", id="chats-list"),
        pytest.param("generated.json", b"[1, 2]", id="generated-list"),
        pytest.param("mocks.json", b"[1, 2]", id="mocks-list"),
        pytest.param("usage.json", b"\xff\xfe[1, 2]", id="usage-not-text"),
        pytest.param("mocks.json", b'{"m1": 7, "m2": {"started": 5}}', id="mocks-wrong-types-inside"),
        pytest.param("generated.json", b'{"a/b": "x", "c/d": [1, {"title": "no id"}]}', id="generated-wrong-types-inside"),
    ],
)
def test_other_damaged_data_file_every_page_still_opens(browser, scratch, name, content):
    scratch.fresh()
    (scratch.data / name).write_bytes(content)
    with visit(browser, scratch.url, ready=None) as (pg, errors):
        pg.wait_for_selector(".track-card", timeout=8000)
        for address in ("#/today", "#/review", "#/mock"):
            assert arrive(pg, address) == PAGES[address]
        if name == "usage.json":  # only Settings and the tutor show the usage (Settings is slow: it looks for Ollama)
            assert arrive(pg, "#/settings") == PAGES["#/settings"]
            pg.get_by_role("button", name="Export all my data").wait_for()
            assert "server had an error" not in main_text(pg)
        pg.locator("#tutorToggle").click()
        pg.locator("#tutorLog", has_text="Tutor not set up").wait_for()
        pg.locator("#tutorClose").click()
        copies = set_aside(scratch.data, name)
        if content.startswith(b'{"m1"') or content.startswith(b'{"a/b"'):
            assert not copies  # a good file with bad entries is not set aside: the entries are left out
        else:
            assert len(copies) == 1
            assert kept_somewhere(scratch.data, content), sorted(p.name for p in scratch.data.iterdir())
            go(pg, "#/", "Zero to interview-ready")  # the dashboard says so
            assert copies[0] in pg.locator("#main .notice", has_text="damaged data file").inner_text()
        assert not errors


# ---------- every address ----------


def test_every_page_and_one_lesson_per_track_renders_with_its_title(page):
    for address, heading in PAGES.items():
        go(page, address, heading)
        page.wait_for_function("t => document.title === t", arg=f"{heading} · FDE Trainer")
        assert len(main_text(page)) > 40, address
    go(page, "#/")
    page.wait_for_selector(".track-card")
    firsts = page.evaluate(
        "[...document.querySelectorAll('#sidebar .track')].map(t => t.querySelector('a[href^=\"#/lesson/\"]').getAttribute('href'))"
    )
    assert len(firsts) >= 15
    for href in firsts:
        open_lesson(page, href.removeprefix("#/lesson/"))
        heading = page.locator("article h1").inner_text()
        page.wait_for_function("t => document.title === t", arg=f"{heading} · FDE Trainer")
        assert len(page.locator("article").inner_text()) > 200, href


GARBAGE = [
    ("#/nope", None),
    ("#/lesson/", "not found"),
    ("#/lesson/../../etc", "not found"),
    ("#/lesson/<script>window.__hacked = 1</script><img src=x onerror='window.__hacked = 1'>", "not found"),
    ("#/lesson/" + "a" * 5000, "not found"),
    ("#/lesson/ünïcödé/日本語/🚀", "not found"),
    ("#/mock/no-such-round", None),
    ("#/mock-view/no-such-mock", "not found"),
    ("#/%E0%A4%A/100%/ö", None),
]


def test_garbage_addresses_show_something_sensible(page):
    for address, expected in GARBAGE:
        go(page, "#/jobs", "Job search tracker")
        go(page, address)
        page.wait_for_function(
            "() => { const h = document.querySelector('#main h1'); "
            "return !!document.querySelector('#main .notice') || (h && h.textContent !== 'Job search tracker'); }"
        )
        text = main_text(page)
        assert len(text) > 10, address
        if expected:
            assert expected in text.lower(), (address[:60], text[:200])
        assert page.title().endswith("FDE Trainer"), address
        assert page.evaluate("window.__hacked") is None, address
        assert page.locator("#main script, #main img[src=x]").count() == 0, address


def test_lesson_address_with_a_stray_percent_sign_says_not_found(page):
    go(page, "#/lesson/100%-python")
    page.locator("#main .notice", has_text="Lesson not found").wait_for()  # the dashboard has other notices
    assert "URI malformed" not in main_text(page)
    assert page.get_by_role("button", name="Try again").is_visible()


def test_rapid_navigation_ends_on_the_last_page_only(browser, server):
    with visit(browser, server["url"], init_script=SLOW_API) as (pg, errors):
        for name in ("Today", "Drill", "Mock interviews", "Settings", "Today", "Review"):
            pg.locator(".topbar nav a", has_text=name).click()
        pg.locator("#main h1", has_text="Review queue").wait_for()
        pg.wait_for_function("() => !window.__busy()")
        assert pg.locator("#main h1").all_inner_texts() == ["Review queue"]
        assert pg.locator("#main > *").count() == 1
        assert pg.title() == "Review queue · FDE Trainer"
        assert pg.locator(".topbar nav a[aria-current=page]").inner_text() == "Review"

        # There and back again before the first answer arrives: the page is drawn once, not twice.
        for name in ("Today", "Review", "Today"):
            pg.locator(".topbar nav a", has_text=name).click()
        pg.locator("#main h1", has_text="Today").wait_for()
        pg.wait_for_function("() => !window.__busy()")
        assert pg.locator("#main h1").all_inner_texts() == ["Today"]
        assert pg.locator("#main > *").count() == 1
        assert not errors


def test_late_error_of_a_page_you_left_does_not_replace_the_new_page(browser, server):
    with visit(browser, server["url"], init_script=SLOW_API) as (pg, errors):
        go(pg, "#/lesson/no-such-lesson")  # slow, and it will fail
        pg.locator(".topbar nav a", has_text="Job search").click()  # drawn at once
        pg.locator("#main h1", has_text="Job search tracker").wait_for()
        pg.wait_for_function("() => !window.__busy()")
        assert pg.locator("#main h1").all_inner_texts() == ["Job search tracker"]
        assert not errors


# ---------- keyboard only ----------

FOCUS = """() => {
  const e = document.activeElement;
  const s = getComputedStyle(e);
  const box = e.getBoundingClientRect();
  return {
    tag: e.tagName, id: e.id, cls: String(e.className || ''),
    label: (e.getAttribute('aria-label') || e.innerText || e.value || '').trim().slice(0, 60),
    inMain: !!e.closest('#main'), inEditor: !!e.closest('.CodeMirror'),
    ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0,
    onScreen: box.width > 0 && box.height > 0 && box.right > 0 && box.bottom > 0,
  };
}"""


def test_tab_order_on_the_dashboard_and_focus_is_visible(page):
    page.evaluate("document.activeElement.blur()")
    seen = []
    for _ in range(14):
        page.keyboard.press("Tab")
        seen.append(page.evaluate(FOCUS))
    labels = [s["label"] for s in seen]
    assert labels[:10] == [
        "Skip to content",
        "FDE Trainer",
        "Dashboard",
        "Today",
        "Playground",
        "Drill",
        "Review",
        "Mock interviews",
        "Job search",
        "Settings",
    ]
    assert labels[10] == "Search lessons" and labels[11] == "Keyboard shortcuts"
    assert labels[12].startswith("Theme") and labels[13] == "Ask tutor"
    for _ in range(60):  # then the lesson list, then the page itself
        page.keyboard.press("Tab")
        seen.append(page.evaluate(FOCUS))
        if seen[-1]["inMain"]:
            break
    assert seen[-1]["inMain"], "Tab never reached the page content"
    hidden = [s for s in seen if not (s["ring"] and s["onScreen"])]
    assert not hidden, f"focus is not visible on: {hidden}"


def test_tab_reaches_mark_complete_on_a_lesson_and_esc_leaves_each_editor(page):
    open_lesson(page, LOOPS)
    page.locator("article h1").click()  # start at the top of the lesson text
    seen = []
    editors = 0
    for _ in range(300):
        page.keyboard.press("Tab")
        stop = page.evaluate(FOCUS)
        if stop["inEditor"]:
            editors += 1
            before = page.evaluate("document.activeElement.closest('.CodeMirror').CodeMirror.getValue()")
            page.keyboard.press("Escape")  # Tab would indent: Esc is the way out
            assert not page.evaluate(FOCUS)["inEditor"]
            card = "document.activeElement.closest('.block-card, .try-card')"
            assert page.evaluate(f"{card}.querySelector('.CodeMirror').CodeMirror.getValue()") == before
            continue
        seen.append(stop)
        if stop["label"] == "Mark lesson complete":
            break
    assert seen[-1]["label"] == "Mark lesson complete", f"not reached after {len(seen)} stops and {editors} editors"
    assert editors >= 4  # every exercise editor was entered and left
    labels = [s["label"] for s in seen]
    assert "Check" in labels and "Hint" in " ".join(labels)
    hidden = [s for s in seen if not (s["ring"] and s["onScreen"])]
    assert not hidden, f"focus is not visible on: {hidden[:5]}"


def test_skip_link_moves_focus_to_the_content_and_stays_on_the_lesson(page):
    open_lesson(page, LOOPS)
    page.reload()  # a page that was just loaded: the first Tab goes to the skip link
    page.locator("article .lesson-nav").wait_for()
    page.keyboard.press("Tab")
    assert page.evaluate(FOCUS)["label"] == "Skip to content"
    page.keyboard.press("Enter")
    page.wait_for_function("() => document.activeElement.id === 'main'")
    assert page.evaluate("location.hash") == "#/lesson/" + LOOPS  # the address did not change: no page change
    assert page.locator("#main h1").inner_text() == "Loops"
    page.keyboard.press("Tab")  # the next stop is in the lesson, not in the top bar
    assert page.evaluate(FOCUS)["inMain"]
    assert page.locator("article h1").inner_text() == "Loops"


def test_esc_closes_the_empty_search_box_and_the_shortcut_list(page):
    page.keyboard.press("Control+k")
    page.locator("dialog.search-dialog[open]").wait_for()
    assert page.evaluate(FOCUS)["label"] == "Search lessons"
    page.keyboard.press("Escape")
    page.locator("dialog.search-dialog").wait_for(state="hidden")
    assert page.locator(".track-card").count() > 0  # still on the dashboard
    page.wait_for_function("() => !document.activeElement.closest('dialog')")
    page.keyboard.press("?")
    page.locator("dialog.shortcuts[open]").wait_for()
    page.keyboard.press("Escape")
    page.locator("dialog.shortcuts").wait_for(state="hidden")


def test_esc_closes_the_search_box_after_typing(page):
    page.keyboard.press("Control+k")
    page.locator("dialog.search-dialog[open]").wait_for()
    assert "Esc to close" in page.locator("dialog.search-dialog").inner_text()
    page.keyboard.type("loops")
    page.locator("#searchResults li[role=option]").first.wait_for()
    page.keyboard.press("Escape")  # one press, not one to clear the words and one to close
    page.locator("dialog.search-dialog").wait_for(state="hidden", timeout=2000)
    assert page.locator(".track-card").count() > 0


def test_esc_closes_the_tutor_panel(page):
    tutor = page.locator("#tutor")
    page.locator("body").press("/")
    tutor.wait_for(state="visible")
    assert page.evaluate("document.activeElement.id") == "tutorInput"
    page.keyboard.press("Escape")
    tutor.wait_for(state="hidden", timeout=3000)
    assert page.evaluate("document.activeElement.id") == "tutorToggle"  # the focus is not left in the hidden panel

    # Another layer on top: Esc closes that layer, the tutor stays open.
    page.keyboard.press("Enter")
    tutor.wait_for(state="visible")
    page.keyboard.press("Control+k")
    page.locator("dialog.search-dialog[open]").wait_for()
    page.keyboard.press("Escape")
    page.locator("dialog.search-dialog").wait_for(state="hidden")
    assert tutor.is_visible()

    # In the code editor Esc leaves the editor; the next Esc, outside it, closes the tutor.
    go(page, "#/playground", "Playground")
    page.locator(".CodeMirror").click()
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.textContent") == "Run (Ctrl+Enter)"
    assert tutor.is_visible()
    page.keyboard.press("Escape")
    tutor.wait_for(state="hidden", timeout=3000)


def test_shortcuts_do_not_fire_while_typing(page):
    keys = "gt gs g? / [ ]"
    # an input
    go(page, "#/jobs", "Job search tracker")
    add_application(page)
    role = page.get_by_label("Role").last
    role.click()
    page.keyboard.type(keys)
    assert role.input_value() == keys
    # a select: letters choose an option, they do not change the page
    stage = page.get_by_label("Stage").last
    stage.focus()
    page.keyboard.press("g")
    page.keyboard.press("t")
    assert page.locator("#main h1").inner_text() == "Job search tracker"
    page.get_by_role("button", name="Delete").last.click()
    # the code editor
    go(page, "#/playground", "Playground")
    page.locator(".CodeMirror").click()
    page.keyboard.press("Control+End")
    page.keyboard.type(keys)
    assert page.evaluate("document.querySelector('.CodeMirror').CodeMirror.getValue()").endswith(keys)
    # the search box
    page.keyboard.press("Control+k")  # works from inside the editor
    page.locator("dialog.search-dialog[open]").wait_for()
    page.keyboard.type("gd")
    assert page.locator(".search-input").input_value() == "gd"
    page.keyboard.press("Escape")
    page.locator("dialog.search-dialog").wait_for(state="hidden")
    # the tutor's question box
    page.locator("#tutorToggle").click()
    page.locator("#tutorInput").click()
    page.keyboard.type(keys)
    assert page.locator("#tutorInput").input_value() == keys
    page.locator("#tutorClose").click()

    assert page.locator("#main h1").inner_text() == "Playground"
    assert page.evaluate("location.hash") == "#/playground"
    assert page.locator("dialog[open]").count() == 0


# ---------- small screens ----------

OVERFLOW = """() => {
  const doc = document.documentElement, main = document.querySelector('#main');
  return Math.max(doc.scrollWidth - doc.clientWidth, document.body.scrollWidth - doc.clientWidth, main.scrollWidth - main.clientWidth);
}"""


@pytest.mark.parametrize(("width", "height"), [pytest.param(375, 812, id="phone"), pytest.param(1024, 600, id="small-laptop")])
def test_small_screen_has_no_sideways_scroll_and_the_menu_works(browser, server, width, height):
    with visit(browser, server["url"], viewport={"width": width, "height": height}) as (pg, errors):
        wide = {}
        for address, heading in {**PAGES, "#/loop": "Full loop day"}.items():
            if address == "#/jobs":
                continue  # it has its own test below
            go(pg, address, heading)
            if address == "#/settings":
                pg.get_by_role("button", name="Export all my data").wait_for()
            if pg.evaluate(OVERFLOW) > 1:
                wide[address] = pg.evaluate(OVERFLOW)
        open_lesson(pg, LOOPS)
        if pg.evaluate(OVERFLOW) > 1:
            wide["lesson"] = pg.evaluate(OVERFLOW)
        assert not wide, f"pages wider than the screen (pixels): {wide}"

        if width < 1000:  # the lesson list is behind the ☰ button
            menu, side = pg.locator("#menuToggle"), pg.locator("#sidebar")
            assert not side.is_visible()
            menu.click()
            assert side.is_visible() and menu.get_attribute("aria-expanded") == "true"
            menu.click()
            assert not side.is_visible() and menu.get_attribute("aria-expanded") == "false"
            menu.click()
            side.locator(".side-nav a", has_text="Review").click()
            pg.locator("#main h1", has_text="Review queue").wait_for()
            assert not side.is_visible() and menu.get_attribute("aria-expanded") == "false"
            menu.click()
            side.locator(".track-title", has_text="Python from zero").click()
            side.locator("a", has_text="Strings").click()
            pg.locator("article h1", has_text="Strings").wait_for()
            assert not side.is_visible()
        else:
            assert pg.locator("#sidebar").is_visible() and pg.locator(".topbar nav").is_visible()
        assert not errors


@pytest.mark.parametrize(("width", "height"), [pytest.param(375, 812, id="phone"), pytest.param(1024, 600, id="small-laptop")])
def test_job_tracker_has_no_sideways_page_scroll(browser, scratch, width, height):
    scratch.fresh()
    with visit(browser, scratch.url, "/#/jobs", ready="#main h1", viewport={"width": width, "height": height}) as (pg, _):
        add_application(pg)
        assert pg.evaluate(OVERFLOW) <= 1  # the table scrolls inside its own box
        pg.evaluate("window.scrollTo(500, 0)")
        assert pg.evaluate("window.scrollX") == 0


# ---------- localStorage full or blocked ----------

STORAGE_FULL = """Storage.prototype.setItem = function () { throw new DOMException('The quota has been exceeded.', 'QuotaExceededError'); };"""
STORAGE_BLOCKED = """Object.defineProperty(window, 'localStorage', { get() { throw new DOMException('Access is denied.', 'SecurityError'); } });"""


@pytest.mark.parametrize("script", [pytest.param(STORAGE_FULL, id="full"), pytest.param(STORAGE_BLOCKED, id="blocked")])
def test_app_works_and_saves_to_the_server_without_local_storage(browser, scratch, script):
    scratch.fresh()
    with visit(browser, scratch.url, init_script=script) as (pg, errors):
        open_lesson(pg, STRINGS)
        mark_complete(pg)
        _wait_progress({"data": scratch.data}, lambda p: STRINGS in p["lessons"])
        pg.evaluate("document.querySelector('.block-card .CodeMirror').CodeMirror.setValue('# typed with no storage\\n')")
        go(pg, "#/jobs", "Job search tracker")
        add_application(pg)
        company = pg.get_by_label("Company")
        company.fill("No Storage Ltd")
        company.press("Tab")
        _wait_progress({"data": scratch.data}, lambda p: p["applications"][0].get("company") == "No Storage Ltd")
        go(pg, "#/playground", "Playground")
        pg.get_by_label("Language").select_option("sql")
        pg.wait_for_function("() => document.querySelector('.CodeMirror').CodeMirror.getValue().includes('SQLite')")
        go(pg, "#/today", "Today")
        go(pg, "#/settings", "Settings and data")
        pg.get_by_role("button", name="Export all my data").wait_for()
        pg.locator("#themeToggle").click()  # not kept, but it works now
        assert pg.evaluate("document.documentElement.dataset.theme") == "dark"
        pg.reload()
        pg.locator("#main h1", has_text="Settings and data").wait_for()
        open_lesson(pg, STRINGS)
        assert "Completed" in done_button(pg).inner_text()  # from the server: the browser kept nothing
        assert not errors


# ---------- Back, Forward, reload, a link in a new tab ----------


def test_back_forward_and_reload_across_ten_pages(browser, server):
    with visit(browser, server["url"]) as (pg, errors):
        trail = [
            ("#/today", "Today"),
            ("#/lesson/" + STRINGS, "Strings"),
            ("#/playground", "Playground"),
            ("#/drill", "Timed drill"),
            ("#/review", "Review queue"),
            ("#/lesson/" + LOOPS, "Loops"),
            ("#/mock", "Mock interviews"),
            ("#/jobs", "Job search tracker"),
            ("#/settings", "Settings and data"),
            ("#/placement", "Placement test"),
        ]
        for address, heading in trail:
            go(pg, address, heading)
        for address, heading in reversed(trail[:-1]):
            pg.go_back()
            pg.locator("#main h1", has_text=heading).wait_for()
            assert pg.evaluate("location.hash") == address
            pg.reload()
            pg.locator("#main h1", has_text=heading).wait_for()
            pg.wait_for_function("t => document.title === t", arg=f"{heading} · FDE Trainer")
        for address, heading in trail[1:]:
            pg.go_forward()
            pg.locator("#main h1", has_text=heading).wait_for()
            assert pg.evaluate("location.hash") == address
        # A lesson link opened in a new tab.
        tab = pg.context.new_page()
        tab.on("pageerror", lambda e: errors.append(str(e)))
        tab.goto(server["url"] + "/#/lesson/" + LOOPS)
        tab.locator("article h1", has_text="Loops").wait_for()
        assert tab.title() == "Loops · FDE Trainer"
        assert tab.locator("#sidebar a.active").inner_text().strip().endswith("Loops")
        assert not errors


# ---------- long, emoji and right-to-left input ----------

MIXED = "شركة الاختبار 🚀 חברה 👩🏽‍💻 Ünïcödé <b>&amp;</b> \"quotes\" 'single' \\ 100%"
LONG = "".join(f"line {i:05d} · données 数据 🚀 {'x' * 20}\n" for i in range(4200))  # more than 200 kB as UTF-8


def test_job_tracker_keeps_long_emoji_and_right_to_left_text_exactly(page, server):
    notes = LONG.replace("\n", " | ")  # a one-line text box
    assert len(notes.encode()) > 200_000
    go(page, "#/jobs", "Job search tracker")
    add_application(page)
    company = page.get_by_label("Company").last
    company.fill(MIXED)
    company.press("Tab")
    box = page.get_by_label("Notes (salary range, contacts, feedback)").last
    box.fill(notes)
    box.press("Tab")
    progress = _wait_progress(server, lambda p: any(r.get("notes") == notes for r in p["applications"]))
    row = next(r for r in progress["applications"] if r.get("notes") == notes)
    assert row["company"] == MIXED
    page.reload()
    page.locator("#main h1", has_text="Job search tracker").wait_for()
    assert page.get_by_label("Company").last.input_value() == MIXED
    assert page.get_by_label("Notes (salary range, contacts, feedback)").last.input_value() == notes
    assert "<b>" in page.get_by_label("Company").last.input_value() and page.locator("#main td b").count() == 0
    page.get_by_role("button", name="Delete").last.click()  # keep the shared progress small for the other tests
    _wait_progress(server, lambda p: all(r.get("notes") != notes for r in p["applications"]))


def test_a_200_kb_paste_into_an_editor_is_kept_as_a_draft(page):
    open_lesson(page, CONDITIONS)
    assert len(LONG.encode()) > 200_000
    page.locator(".block-card .CodeMirror").first.wait_for()
    page.evaluate(
        "text => { const cm = document.querySelector('.block-card .CodeMirror').CodeMirror;"
        " cm.execCommand('selectAll'); cm.replaceSelection(text, 'end', 'paste'); }",
        LONG,
    )
    page.wait_for_function("text => Object.keys(localStorage).some(k => localStorage.getItem(k) === text)", arg=LONG)
    page.reload()
    page.locator(".block-card .CodeMirror").first.wait_for()
    assert page.evaluate("document.querySelector('.block-card .CodeMirror').CodeMirror.getValue()") == LONG
    assert page.evaluate(OVERFLOW) <= 1  # the long lines scroll inside the editor, not the page


def test_profile_keeps_emoji_and_right_to_left_text_exactly(page, server):
    text = f"- Role: {MIXED}\n- هدف: مهندس 🚀\n- Goal: FDE 👩🏽‍💻"
    go(page, "#/settings", "Settings and data")
    box = page.get_by_label("About you")
    box.fill(text)
    page.locator("#profile").get_by_role("button", name="Save").click()
    path = server["data"] / "profile.md"
    page.locator("#profile .save-status", has_text="Saved.").wait_for()
    assert path.read_text(encoding="utf-8") == text + "\n"
    page.reload()
    page.locator("#main h1", has_text="Settings and data").wait_for()
    assert page.get_by_label("About you").input_value().rstrip("\n") == text  # the file ends with a new line


# ---------- security, from the browser side ----------

API_GETS = [
    "/api/health",
    "/api/curriculum",
    "/api/progress",
    "/api/stats",
    "/api/today",
    "/api/review",
    "/api/placement",
    "/api/settings",
    "/api/usage",
    "/api/export",
    "/api/mocks",
    "/api/generated",
    "/api/clicky",
    "/api/voice",
    "/api/srs/due",
    "/api/search?q=loops",
    "/api/chats/general",
    "/api/lesson/" + LOOPS,
    "/api/lesson/no-such-lesson",
]


def test_api_refuses_a_page_without_the_token_and_clicky_refuses_every_page(page, server):
    before = read_progress(server["data"])
    status = page.evaluate(
        """async () => {
          const out = {};
          out.progress = (await fetch('/api/progress')).status;
          out.wrong = (await fetch('/api/progress', { headers: { 'X-FDE-Token': 'x'.repeat(32) } })).status;
          out.reset = (await fetch('/api/reset', { method: 'POST' })).status;
          out.save = (await fetch('/api/progress', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ section: 'lessons', key: 'x', value: 'y' }) })).status;
          out.export = (await fetch('/api/export')).status;
          out.settings = (await fetch('/api/settings')).status;
          out.health = (await fetch('/api/health')).status;
          out.clicky = (await fetch('/clicky/api/tags')).status;
          out.clickyPost = (await fetch('/clicky/api/chat', { method: 'POST', body: '{}' })).status;
          out.clickyNoCors = (await fetch('/clicky/api/tags', { mode: 'no-cors' })).status;
          return out;
        }"""
    )
    assert status == {
        "progress": 403,
        "wrong": 403,
        "reset": 403,
        "save": 403,
        "export": 403,
        "settings": 403,
        "health": 200,
        "clicky": 403,
        "clickyPost": 403,
        "clickyNoCors": 403,
    }
    after = read_progress(server["data"])
    assert after["lessons"] == before["lessons"] and "x" not in after["lessons"]
    assert not (server["data"] / "progress.backup.json").exists()  # nothing was reset


def test_wrong_host_header_is_refused(browser, server):
    context = browser.new_context(extra_http_headers={"Host": "evil.example"})
    try:
        for path in ("/", "/api/health", "/static/js/main.js", "/clicky/api/tags"):
            reply = context.request.get(server["url"] + path)
            assert reply.status == 400, path
            assert "fde-token" not in reply.text()
    finally:
        context.close()
    good = browser.new_context()
    try:
        assert good.request.get(server["url"] + "/api/health").status == 200  # the same call with the real host
    finally:
        good.close()


def test_only_the_index_page_carries_the_token_and_no_reply_leaks_the_api_key(browser, scratch):
    scratch.fresh()
    canary = "sk-ant-test-" + "CANARY0123456789abcdefghij"  # not a real key: made up for this test
    try:
        with visit(browser, scratch.url) as (pg, errors):
            token = token_of(pg)
            assert len(token) >= 24
            auth = {"X-FDE-Token": token}
            saved = pg.request.post(scratch.url + "/api/settings", headers=auth, data={"changes": {"ANTHROPIC_API_KEY": canary}})
            assert saved.ok and saved.json()["problems"] == {} and saved.json()["api_key_set"] is True
            assert canary in (scratch.data / "test.env").read_text(encoding="utf-8")  # it is on the server now

            index = pg.request.get(scratch.url + "/").text()
            assert token in index and canary not in index
            secrets = {
                value
                for name, value in os.environ.items()
                if len(value) >= 12 and any(word in name.upper() for word in ("KEY", "SECRET", "TOKEN", "PASSWORD"))
            }
            assert not [s for s in secrets if s in index]

            files = [p for p in (ROOT / "static").rglob("*") if p.is_file() and "vendor" not in p.parts]
            urls = ["/static/" + p.relative_to(ROOT / "static").as_posix() for p in files] + API_GETS
            assert len(urls) > 40
            for url in urls:
                reply = pg.request.get(scratch.url + url, headers=auth)
                body = reply.body().decode("utf-8", errors="replace")
                assert token not in body, url
                assert canary not in body, url
                assert token not in json.dumps(reply.headers), url
            go(pg, "#/settings", "Settings and data")
            pg.get_by_role("button", name="Export all my data").wait_for()
            assert canary not in pg.content()
            assert not errors
    finally:
        scratch.stop()  # the made-up key lives in this server's environment: start a clean one
        scratch.wipe()
        scratch.start()


# ---------- light and dark ----------

CONTRAST = """(selectors) => {
  const parse = (c) => { const m = c.match(/[\\d.]+/g).map(Number); return { r: m[0], g: m[1], b: m[2], a: m.length > 3 ? m[3] : 1 }; };
  const lum = ({ r, g, b }) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b); };
  const background = (node) => { for (let n = node; n; n = n.parentElement) { const c = parse(getComputedStyle(n).backgroundColor); if (c.a > 0.9) return c; }
    return { r: 255, g: 255, b: 255 }; };
  const out = {};
  for (const sel of selectors) {
    let worst = null;
    for (const node of document.querySelectorAll(sel)) {
      if (!node.textContent.trim()) continue;
      const a = lum(parse(getComputedStyle(node).color)), b = lum(background(node));
      const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
      if (worst === null || ratio < worst) worst = ratio;
    }
    out[sel] = worst;
  }
  return out;
}"""
EDITOR_PARTS = [".CodeMirror .cm-keyword", ".CodeMirror .cm-string", ".CodeMirror .cm-comment", ".CodeMirror .cm-variable"]
PAGE_PARTS = ["#main h1", "#main p.muted", ".topbar nav a", "#main .btn.primary", ".editor-hint"]
LESSON_PARTS = ["article p", "article pre code", "article pre code span", "article li", "#sidebar a"]


def _check_contrast(pg, where):
    go(pg, "#/playground", "Playground")
    pg.evaluate(
        "document.querySelector('.CodeMirror').CodeMirror.setValue('# a comment\\nfor item in \"some text\":\\n    total = item\\n')"
    )
    pg.locator(".CodeMirror .cm-keyword").first.wait_for()
    ratios = pg.evaluate(CONTRAST, EDITOR_PARTS + PAGE_PARTS)
    open_lesson(pg, LOOPS)
    ratios.update(pg.evaluate(CONTRAST, LESSON_PARTS))
    assert all(r is not None for r in ratios.values()), (where, ratios)
    low = {part: round(r, 2) for part, r in ratios.items() if r < 3}
    assert not low, f"{where}: contrast below 3:1 for {low}"


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_text_and_code_are_readable_in_both_colour_schemes_and_the_switch_is_kept(browser, server, scheme):
    other = "dark" if scheme == "light" else "light"
    with visit(browser, server["url"], color_scheme=scheme) as (pg, errors):
        assert pg.evaluate("document.documentElement.dataset.theme") is None  # the computer's look
        dark_now = pg.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(20, 20, 19)"
        assert dark_now == (scheme == "dark")
        _check_contrast(pg, f"computer {scheme}")

        pg.locator("#themeToggle").click()  # the first click gives the other look
        assert pg.evaluate("document.documentElement.dataset.theme") == other
        assert pg.locator("#themeToggle").get_attribute("aria-label") == f"Theme: {other}"
        _check_contrast(pg, f"computer {scheme}, switched to {other}")

        pg.reload()
        pg.locator("article h1").wait_for()
        assert pg.evaluate("document.documentElement.dataset.theme") == other
        assert pg.locator("#themeToggle").get_attribute("aria-label") == f"Theme: {other}"
        tab = pg.context.new_page()  # a new tab of the same browser has it too
        tab.goto(server["url"] + "/#/")
        tab.wait_for_selector(".track-card")
        assert tab.evaluate("document.documentElement.dataset.theme") == other
        assert not errors
