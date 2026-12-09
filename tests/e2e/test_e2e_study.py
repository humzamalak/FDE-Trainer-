"""End-to-end tests of the study loop without the AI: lessons, exercises, quizzes, flashcards,
the playground, Drill, Review, Today, the dashboard numbers and the sidebar.

The tests share one server and its saved progress, and run in the order of this file: the first
tests need an empty progress file, later tests build on what earlier ones saved. Run the whole file.

Run:  python -m pytest tests/e2e/test_e2e_study.py
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from datetime import date, timedelta

import pytest

pytest.importorskip("playwright.sync_api")

START_1 = "00-start-here/01-how-to-use-this-app"
START_2 = "00-start-here/02-setup-your-tools"
VALUES = "01-python-from-zero/01-values-and-variables"
FIRST_PROGRAM = f"{START_2}#ex-your-first-program"
MONTHLY = f"{VALUES}#ex-monthly-cost"
EVEN_ODD = f"{VALUES}#ex-even-or-odd-and-remainders"
QUIZ = f"{VALUES}#q-1"
CARDS = f"card:{VALUES}#cards-values-and-types"

MONTHLY_SOLUTION = "hourly_cost = 0.192\nhours_per_month = 730\ninstances = 4\nmonthly_cost = round(hourly_cost * hours_per_month * instances, 2)\n"
EVEN_ODD_SOLUTION = "n = 17\nis_even = n % 2 == 0\nfull_boxes = n // 5\nleft_over = n % 5\n"
FIRST_PROGRAM_SOLUTION = 'greeting = "Hello, FDE"\nprint(greeting)\n'


# ---------- helpers ----------


def saved(server) -> dict:
    return json.loads((server["data"] / "progress.json").read_text())


def wait_saved(page, server, ready) -> dict:
    """The saved progress, once ready(progress) is true (the page saves after it shows a result).
    It waits through the page, not with time.sleep: the `page` fixture passes every request through
    a Python handler, and that handler only runs while Playwright is waiting."""
    progress: dict = {}
    for _ in range(150):
        try:
            progress = saved(server)
            if ready(progress):
                return progress
        except (KeyError, OSError):  # not saved yet, or the server is replacing the file right now
            pass
        page.wait_for_timeout(100)
    raise AssertionError(f"progress.json did not reach the expected state: {json.dumps(progress)[:1500]}")


def open_lesson(page, server, lesson_id: str, title: str):
    page.goto(f"{server['url']}/#/lesson/{lesson_id}")
    page.locator("article h1", has_text=title).wait_for()


def open_dashboard(page, server):
    """The dashboard, drawn from what is on disk now (the page reads the progress once, at start)."""
    page.goto(server["url"] + "/#/")
    page.reload()
    page.locator(".track-card").first.wait_for()
    return page.locator(".stat-grid").first


def open_review(page, server):
    page.goto(server["url"] + "/#/review")
    page.locator("h1", has_text="Review queue").wait_for()
    # The last line of the page: the queue is drawn.
    page.locator("#main .inner", has_text=re.compile("in total|Nothing to review")).wait_for()


def open_today(page, server):
    page.goto(server["url"] + "/#/today")
    page.locator("h1", has_text="Today").wait_for()
    page.locator(".step-card").nth(2).wait_for()
    return page.locator(".step-card")


def block(page, title: str):
    """The card of the exercise, checklist or written task with this title."""
    return page.locator(".block-card").filter(has=page.locator(".block-head", has_text=title))


def set_code(card, code: str):
    card.locator(".CodeMirror").first.evaluate("(node, code) => node.CodeMirror.setValue(code)", code)


def get_code(card) -> str:
    return card.locator(".CodeMirror").first.evaluate("(node) => node.CodeMirror.getValue()")


def run_finished(card):
    """The output box of a card, once its run has ended."""
    out = card.locator(".output.show:not([data-running])")
    out.wait_for(timeout=180000)
    return out


def day(offset: int = 0) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def as_if_time_passed(edit_progress, change):
    """Change the saved progress. The revision goes up, so a browser copy from before does not win."""

    def apply(progress):
        change(progress)
        progress["rev"] = int(progress.get("rev") or 0) + 1

    edit_progress(apply)


@contextmanager
def own_page(browser, server, **options):
    """A page in a new browser context (a new browser profile). JavaScript errors fail the test."""
    context = browser.new_context(**{"viewport": {"width": 1280, "height": 900}, **options})
    context.set_default_timeout(60000)
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    try:
        yield pg
        assert not errors, f"JavaScript errors: {errors}"
    finally:
        context.close()


# ---------- a fresh install: nothing done yet ----------


def test_fresh_start_every_page_says_what_to_do(page, server):
    tiles = page.locator(".stat-grid").first.inner_text()
    assert re.search(r"LESSONS DONE\s+0 / \d+", tiles)
    assert "Nothing due. Pass exercises and answer quizzes to add items." in tiles
    assert re.search(r"STUDY STREAK\s+0 days", tiles) and re.search(r"QUIZ ACCURACY\s+–", tiles)

    page.get_by_role("link", name="Start today's session").click()
    steps = open_today(page, server)
    assert "Studied today: 0 min" in page.locator("#main .inner > p").first.inner_text()
    assert "Nothing is due. Items arrive when you complete lessons and answer quizzes." in steps.nth(0).inner_text()
    assert "No exercise is due." in steps.nth(1).inner_text()
    assert "How to use this app" in steps.nth(2).inner_text()
    assert steps.nth(0).locator(".flashcard, .quiz-q").count() == 0

    open_review(page, server)
    assert (
        "Nothing to review. Well done. Do a Drill, or answer more quizzes in the lessons." in page.locator("#main").inner_text()
    )

    page.goto(server["url"] + "/#/drill")
    page.locator(".block-card").wait_for()
    text = page.locator("#main").inner_text()
    assert "You have not studied a lesson yet." in text and "Or choose a track below to try its exercises now." in text
    assert page.locator(".timer").inner_text() == "20:00"  # an exercise is offered all the same

    page.goto(server["url"] + "/#/today")
    page.get_by_role("link", name="Open the lesson").click()
    page.locator("article h1", has_text="How to use this app").wait_for()


def test_drill_due_with_nothing_due_says_so(page, server):
    page.goto(server["url"] + "/#/drill/due")
    page.locator("#main .block-card, #main .card").first.wait_for()
    page.locator("#main", has_text="in this choice").or_(page.locator("#main", has_text="Nothing is due")).wait_for()
    assert "Nothing is due today" in page.locator("#main").inner_text()
    page.locator(".block-card").wait_for()  # the normal drill is offered below the message
    assert page.locator(".timer").inner_text() == "20:00"


def test_unknown_lesson_shows_a_message_and_the_app_keeps_working(page, server):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/99-no-such-lesson")
    # The dashboard can have a notice of its own (the AI tutor is off), so wait for this one by its text.
    notice = page.locator("#main .notice", has_text="Lesson not found")
    notice.wait_for()
    assert page.get_by_role("button", name="Try again").is_visible()
    assert page.locator("#sidebar .track").count() >= 10  # the rest of the app is still there

    page.locator(".app-nav a", has_text="Today").click()
    page.locator("h1", has_text="Today").wait_for()
    page.go_back()
    notice.wait_for()
    assert "Lesson not found" in notice.inner_text()
    page.go_forward()
    page.locator("h1", has_text="Today").wait_for()


# ---------- exercises ----------


def test_exercise_run_check_errors_reset_and_finish_in_review(page, server):
    open_lesson(page, server, VALUES, "Values, variables and types")
    card = block(page, "Even or odd, and remainders")
    other = block(page, "Monthly cost")
    starter = get_code(card)
    other_starter = get_code(other)
    assert "is_even = None" in starter and "monthly_cost = 0" in other_starter

    # Run: the printed output, no checks, no verdict, nothing saved.
    set_code(card, "n = 17\nprint('hello', n)\n")
    card.get_by_role("button", name="Run", exact=True).click()
    out = card.locator(".output")
    out.get_by_text("hello 17").wait_for()
    assert "checks passed" not in out.inner_text() and out.locator(".test").count() == 0
    assert card.locator(".pass-banner").count() == 0
    assert EVEN_ODD not in saved(server)["exercises"]

    # Check with a wrong answer: each check has its own line; the wrong one says expected and got.
    wrong = "n = 17\nis_even = False\nfull_boxes = 4\nleft_over = 2\nprint('checking')\n"
    set_code(card, wrong)
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.bad", has_text="Not yet. Read the first ✗ line").wait_for()
    assert out.locator(".test.ok").count() == 2 and out.locator(".test.bad").count() == 1
    assert "✓ assert is_even is False" in out.inner_text()
    failed = out.locator(".test.bad").inner_text()
    assert "✗ assert full_boxes == 3" in failed and "expected 3, got 4" in failed
    assert "checking" in out.inner_text() and "2 / 3 checks passed" in out.inner_text()
    progress = wait_saved(page, server, lambda p: p["exercises"][EVEN_ODD]["code"] == wrong)
    assert progress["exercises"][EVEN_ODD]["passed"] is False and EVEN_ODD not in progress["srs"]

    # A syntax error and a runtime error: the kind of error and the line.
    set_code(card, "n = 17\nis_even = = False\n")
    card.get_by_role("button", name="Check").click()
    out.locator(".test.bad", has_text="SyntaxError on line 2").wait_for()
    assert "is_even = = False" in out.inner_text() and "checks passed" not in out.inner_text()
    assert "pass-banner bad" in card.locator(".pass-banner").get_attribute("class")
    broken = "n = 17\nfull_boxes = n // 0\n"
    set_code(card, broken)
    card.get_by_role("button", name="Check").click()
    out.locator(".test.bad", has_text="ZeroDivisionError").wait_for()
    assert "line 2" in out.inner_text()
    wait_saved(page, server, lambda p: p["exercises"][EVEN_ODD]["code"] == broken)

    # Reset gives the starter back. The other exercise on the page never changed.
    card.get_by_role("button", name="Reset").click()
    assert get_code(card) == starter
    assert get_code(other) == other_starter and other.locator(".output.show").count() == 0

    # Tried and not passed: it waits in Review, and can be finished there.
    open_review(page, server)
    assert page.get_by_role("heading", name=re.compile(r"Exercises to finish \(1\)")).is_visible()
    assert page.locator("#main").get_by_text("From: Values, variables and types").is_visible()
    queued = block(page, "Even or odd, and remainders")
    set_code(queued, EVEN_ODD_SOLUTION)
    queued.get_by_role("button", name="Check").click()
    queued.locator(".pass-banner.ok", has_text="All checks pass. Well done.").wait_for()
    progress = wait_saved(page, server, lambda p: EVEN_ODD in p["srs"])
    assert progress["exercises"][EVEN_ODD] == {"passed": True, "code": EVEN_ODD_SOLUTION}
    page.reload()
    page.locator("#main .inner", has_text=re.compile("in total|Nothing to review")).wait_for()
    assert page.get_by_role("heading", name=re.compile("Exercises to finish")).count() == 0


def test_keyboard_run_then_pass_updates_sidebar_dashboard_and_streak(page, server, edit_progress):
    open_lesson(page, server, VALUES, "Values, variables and types")
    badge = page.locator(f'#sidebar a[href="#/lesson/{VALUES}"] .part')
    assert badge.inner_text() == "1/2"
    card = block(page, "Monthly cost")

    # Type in the editor, Ctrl+Enter runs (no checks), Esc leaves the editor for the first button.
    card.locator(".CodeMirror").click()
    page.keyboard.press("Control+End")
    page.keyboard.type("\nprint('typed by hand')")
    page.keyboard.press("Control+Enter")
    card.locator(".output").get_by_text("typed by hand").wait_for()
    assert card.locator(".pass-banner").count() == 0
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.textContent") == "Run"
    assert page.evaluate("!document.activeElement.closest('.CodeMirror')")

    set_code(card, MONTHLY_SOLUTION)
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok", has_text="All checks pass. Well done.").wait_for()
    assert "3 / 3 checks passed" in card.locator(".output").inner_text()
    assert card.locator(".state").inner_text() == "✓ passed"
    progress = wait_saved(page, server, lambda p: MONTHLY in p["srs"])
    assert progress["exercises"][MONTHLY] == {"passed": True, "code": MONTHLY_SOLUTION}
    review = progress["srs"][MONTHLY]
    assert review["quality"] == 4 and review["interval"] == 1  # no help used: "good", back tomorrow
    assert date.fromisoformat(review["due"]) == date.fromisoformat(review["last"]) + timedelta(days=1)
    badge.get_by_text("2/2").wait_for()  # the sidebar follows without a reload

    tiles = open_dashboard(page, server).inner_text()
    assert re.search(r"EXERCISES PASSED\s+2 / \d+", tiles)
    assert re.search(r"STUDY STREAK\s+1 day\s+1 study days in total", tiles)
    python = page.locator(".track-card").filter(has_text="1. Python from zero")
    assert re.search(r"0/\d+ lessons · 2/\d+ exercises", python.locator(".track-head").inner_text())
    python.locator(".track-head").click()
    assert "2 passed" in python.locator(".lesson-list li").first.inner_text()

    def two_more_days(progress):
        progress["activity"][day(-1)] = 3
        progress["activity"][day(-2)] = 1
        progress["activity"][day(-4)] = 2  # not in a row with the others

    as_if_time_passed(edit_progress, two_more_days)
    tiles = open_dashboard(page, server).inner_text()
    assert re.search(r"STUDY STREAK\s+3 days\s+4 study days in total", tiles)


def test_huge_output_and_code_that_never_ends_do_not_freeze_the_page(page, server):
    open_lesson(page, server, START_2, "Set up your tools")
    card = block(page, "Your first program")
    out = card.locator(".output")

    set_code(card, "for i in range(400000):\n    print('line', i)\n")
    card.get_by_role("button", name="Run", exact=True).click()
    out.get_by_text("line 0").wait_for()
    assert len(out.inner_text()) <= 21000  # the page gets a part of the output, not 5 MB of it

    set_code(card, "greeting = 'Hello, FDE'\nwhile True:\n    pass\n")
    card.get_by_role("button", name="Check").click()
    out.get_by_text(re.compile("Loading Python|Running")).wait_for()
    # While the code runs, the page still answers.
    python = page.locator("#sidebar .track").filter(has_text="1. Python from zero")
    python.locator(".track-title").click()
    assert python.locator("li a").first.is_visible()
    out.get_by_text("Time limit (8s) reached. Do you have an infinite loop?").wait_for()
    card.locator(".pass-banner.bad").wait_for()

    # The stuck code was stopped: the next Check works.
    set_code(card, FIRST_PROGRAM_SOLUTION)
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok", has_text="All checks pass. Well done.").wait_for()
    assert "Hello, FDE" in out.inner_text() and "1 / 1 checks passed" in out.inner_text()
    progress = wait_saved(page, server, lambda p: FIRST_PROGRAM in p["srs"])
    assert progress["exercises"][FIRST_PROGRAM] == {"passed": True, "code": FIRST_PROGRAM_SOLUTION}


def test_today_does_not_call_exercises_passed_in_a_lesson_drills(page, server):
    done = saved(server)
    assert all(done["exercises"][key]["passed"] for key in (EVEN_ODD, MONTHLY, FIRST_PROGRAM))  # passed in lessons and Review
    steps = open_today(page, server)
    assert "No exercise is due." in steps.nth(1).inner_text()  # no drill was due, no drill was done


# ---------- examples in a lesson ----------


def test_example_uses_the_examples_before_it_and_reset_restores_it(page, server):
    open_lesson(page, server, VALUES, "Values, variables and types")
    example = page.locator(".try-card").nth(1)  # "Arithmetic": it uses names from the first example
    original = get_code(example)
    assert original.startswith("total = instance_count * hourly_cost")
    set_code(example, "print(round(instance_count * hourly_cost, 3), region)")
    example.get_by_role("button", name="Run", exact=True).click()
    assert run_finished(example).inner_text().strip() == "0.576 eu-west-2"
    example.get_by_role("button", name="Reset").click()
    assert get_code(example) == original


def test_every_example_of_an_early_lesson_runs_as_written(page, server):
    open_lesson(page, server, "01-python-from-zero/03-conditions", "Conditions")
    examples = page.locator(".try-card")
    assert examples.count() >= 3
    for i in range(examples.count()):
        examples.nth(i).get_by_role("button", name="Run", exact=True).click()
        out = run_finished(examples.nth(i))
        assert out.locator(".test.bad").count() == 0, f"example {i + 1}: {out.inner_text()}"


def test_pandas_examples_run(page, server):
    open_lesson(page, server, "01-python-from-zero/17-pandas", "pandas")
    cleaning = page.locator(".try-card").filter(has_text="drop_duplicates")
    cleaning.get_by_role("button", name="Run", exact=True).click()
    out = run_finished(cleaning)
    assert out.locator(".test.bad").count() == 0, out.inner_text()


def test_javascript_example_shows_only_its_own_output(page, server):
    open_lesson(page, server, "09-javascript-basics/01-javascript-for-python-people", "JavaScript for Python people")
    second = page.locator(".try-card").nth(1)
    second.get_by_role("button", name="Run", exact=True).click()
    assert run_finished(second).inner_text().strip() == "1420 ec2"


# ---------- quizzes ----------


def test_quiz_answers_are_saved_and_come_back_in_review(page, server, edit_progress):
    open_lesson(page, server, VALUES, "Values, variables and types")
    first, second = page.locator(".quiz-q").nth(0), page.locator(".quiz-q").nth(1)
    option = lambda box, text: box.locator(".btn.opt", has_text=re.compile(f"^{re.escape(text)}$"))  # noqa: E731

    option(first, "int").click()  # wrong
    first.locator(".explain", has_text="✗ Not correct. The quotes make it text.").wait_for()
    assert "wrong" in option(first, "int").get_attribute("class") and "right" in option(first, "str").get_attribute("class")
    option(second, "3").click()  # right
    second.locator(".explain", has_text="✓ Correct. // is floor division").wait_for()
    assert "right" in option(second, "3").get_attribute("class")
    assert second.locator(".btn.opt.wrong").count() == 0
    progress = wait_saved(page, server, lambda p: f"{QUIZ}/1" in p["srs"])
    assert progress["quizzes"] == {f"{QUIZ}/0": False, f"{QUIZ}/1": True}
    assert progress["srs"][f"{QUIZ}/0"]["interval"] == 1 and progress["srs"][f"{QUIZ}/0"]["quality"] == 1

    page.reload()
    page.locator(".quiz-q").nth(2).wait_for()
    assert first.locator(".explain").inner_text() == "You got this wrong before. Try again."
    assert second.locator(".explain").inner_text() == "You answered this correctly before."
    assert re.search(r"QUIZ ACCURACY\s+50%", open_dashboard(page, server).inner_text())

    # The next day both questions are due. Review asks first, then shows the options.
    def next_day(progress):
        for q in (0, 1):
            progress["srs"][f"{QUIZ}/{q}"].update(due=day(-1), last=day(-2))

    as_if_time_passed(edit_progress, next_day)
    open_review(page, server)
    assert page.get_by_role("heading", name=re.compile(r"Due for spaced repetition \(2\)")).is_visible()
    type_q = page.locator(".card.quiz-q").filter(has_text="What is the type of")
    floor_q = page.locator(".card.quiz-q").filter(has_text="What is 7 // 2")
    assert "From: Values, variables and types" in type_q.inner_text()
    assert type_q.locator(".btn.opt").first.is_hidden()
    type_q.get_by_role("button", name="I have my answer").click()
    option(type_q, "str").click()
    type_q.locator(".explain", has_text="✓ Correct.").wait_for()
    assert type_q.locator(".btn.opt").first.is_disabled()
    floor_q.get_by_role("button", name="I have my answer").click()
    option(floor_q, "1").click()
    floor_q.locator(".explain", has_text="✗ Not correct. It comes back tomorrow.").wait_for()
    progress = wait_saved(page, server, lambda p: p["srs"][f"{QUIZ}/1"]["last"] >= day(-1) and p["quizzes"][f"{QUIZ}/1"] is False)
    assert progress["quizzes"] == {f"{QUIZ}/0": True, f"{QUIZ}/1": False}
    assert progress["srs"][f"{QUIZ}/0"]["due"] > progress["srs"][f"{QUIZ}/0"]["last"] >= day(-1)
    assert progress["srs"][f"{QUIZ}/1"]["interval"] == 1

    page.reload()  # answered: both left the queue
    page.locator("#main .inner", has_text=re.compile("in total|Nothing to review")).wait_for()
    assert page.locator(".card.quiz-q").count() == 0


def test_dashboard_link_to_wrong_answers_shows_them(page, server):
    open_lesson(page, server, VALUES, "Values, variables and types")
    third = page.locator(".quiz-q").nth(2)
    third.locator(".btn.opt", has_text="Creates a constant").click()
    third.locator(".explain", has_text="✗ Not correct.").wait_for()
    wait_saved(page, server, lambda p: f"{QUIZ}/2" in p["srs"])
    open_dashboard(page, server)
    page.locator("a.link-tile", has_text=re.compile(r"Review \d+ wrong answers? →")).click()
    page.locator("h1", has_text="Review queue").wait_for()
    page.locator("#main .inner", has_text=re.compile("in total|Nothing to review")).wait_for()
    assert page.locator("#main").get_by_text("What does").count() > 0


# ---------- flashcards ----------


def test_flashcards_flip_rate_and_a_forgotten_card_comes_back(page, server, edit_progress):
    open_lesson(page, server, VALUES, "Values, variables and types")
    cards = page.locator(".flashcard")
    assert cards.count() == 8
    forgot, easy = cards.nth(0), cards.nth(1)
    assert forgot.locator(".card-back").is_hidden() and forgot.get_by_role("button", name="Again").is_hidden()
    forgot.get_by_role("button", name="Show answer").click()
    assert "3.5" in forgot.locator(".card-back").inner_text()
    forgot.get_by_role("button", name="Again").click()
    forgot.get_by_text("It comes back tomorrow.").wait_for()
    easy.get_by_role("button", name="Show answer").click()
    easy.get_by_role("button", name="Easy").click()
    easy.get_by_text("Scheduled for review.").wait_for()
    progress = wait_saved(page, server, lambda p: f"{CARDS}/1" in p["srs"])
    again, good = progress["srs"][f"{CARDS}/0"], progress["srs"][f"{CARDS}/1"]
    assert (again["quality"], again["reps"], again["interval"]) == (1, 0, 1)
    assert (good["quality"], good["reps"], good["interval"]) == (5, 1, 1)
    for item in (again, good):
        assert date.fromisoformat(item["due"]) == date.fromisoformat(item["last"]) + timedelta(days=1)
    assert f"{CARDS}/2" not in progress["srs"]  # a card you did not rate has no date yet

    # Tomorrow: the forgotten card is in Review and in Today.
    as_if_time_passed(edit_progress, lambda p: p["srs"][f"{CARDS}/0"].update(due=day(-1), last=day(-2)))
    open_review(page, server)
    assert page.get_by_role("heading", name=re.compile(r"Due for spaced repetition \(1\)")).is_visible()
    due = page.locator(".card", has=page.locator(".flashcard"))
    assert due.count() == 1 and "From: Values, variables and types" in due.inner_text() and "7 // 2" in due.inner_text()

    steps = open_today(page, server)
    assert "(1 left)" in steps.nth(0).locator("h2").inner_text()
    card = steps.nth(0).locator(".flashcard")
    assert card.count() == 1
    card.get_by_role("button", name="Show answer").click()
    card.get_by_role("button", name="Good").click()
    card.get_by_text("Scheduled for review.").wait_for()
    assert "(done)" in steps.nth(0).locator("h2").inner_text()
    progress = wait_saved(page, server, lambda p: p["srs"][f"{CARDS}/0"]["reps"] == 1)
    assert progress["srs"][f"{CARDS}/0"]["due"] > progress["srs"][f"{CARDS}/0"]["last"] >= day(-1)
    page.reload()
    steps = open_today(page, server)
    assert re.search(r"Done: \d+ items? reviewed today\.", steps.nth(0).inner_text())
    assert steps.nth(0).locator(".flashcard").count() == 0


# ---------- lessons: complete, next, undo ----------


def test_mark_complete_next_lesson_numbers_new_browser_and_undo(page, browser, server):
    open_lesson(page, server, START_1, "How to use this app")
    done = page.locator(".lesson-nav button")
    assert done.inner_text() == "Mark lesson complete"
    done.click()
    still_open = page.locator(".open-items")
    still_open.get_by_text("Still open:").wait_for()
    assert "2 quiz questions" in still_open.inner_text()
    assert START_1 not in saved(server)["lessons"]
    still_open.get_by_role("button", name="Mark complete anyway").click()
    page.locator(".lesson-nav button", has_text="✓ Completed (click to undo)").wait_for()
    wait_saved(page, server, lambda p: START_1 in p["lessons"])
    link = page.locator(f'#sidebar a[href="#/lesson/{START_1}"]')
    assert link.locator(".tick").inner_text() == "✓"
    assert "1/2" in page.locator("#sidebar .track").filter(has_text="0. Start here").locator(".track-title").inner_text()

    page.locator(".lesson-nav a", has_text="Set up your tools →").click()
    page.locator("article h1", has_text="Set up your tools").wait_for()
    assert page.url.endswith(f"#/lesson/{START_2}")
    wait_saved(page, server, lambda p: p["last_lesson"] == START_2)

    def check_dashboard(pg):
        tiles = pg.locator(".stat-grid").first.inner_text()
        assert re.search(r"LESSONS DONE\s+1 / \d+", tiles)
        assert "Continue: Set up your tools" in pg.locator(".hero h2").inner_text()
        go_on = pg.locator(".hero .toolbar a", has_text="Open the lesson")
        assert go_on.get_attribute("href") == f"#/lesson/{START_2}"
        track = pg.locator(".track-card").filter(has_text="0. Start here")
        assert "1/2 lessons · 1/1 exercises" in track.locator(".track-head").inner_text()
        assert track.locator("a.btn.primary").inner_text() == "Continue: Set up your tools"
        track.locator(".track-head").click()
        assert track.locator(".lesson-list a.done").count() == 1
        assert track.locator(".lesson-list a.done .tick").inner_text() == "✓"

    open_dashboard(page, server)
    check_dashboard(page)
    steps = open_today(page, server)
    assert "done-step" in steps.nth(2).get_attribute("class")
    assert steps.nth(2).get_by_role("link", name="Next lesson (optional)").get_attribute("href") == f"#/lesson/{START_2}"

    # A new browser profile has no copy of its own: the numbers come from the file on disk.
    with own_page(browser, server) as other:
        other.goto(server["url"] + "/#/")
        other.locator(".track-card").first.wait_for()
        check_dashboard(other)
        other.goto(f"{server['url']}/#/lesson/{VALUES}")
        monthly = block(other, "Monthly cost")
        monthly.wait_for()
        assert monthly.locator(".state").inner_text() == "✓ passed" and get_code(monthly) == MONTHLY_SOLUTION

    # Undo.
    open_lesson(page, server, START_1, "How to use this app")
    done = page.locator(".lesson-nav button")
    assert done.inner_text() == "✓ Completed (click to undo)"
    done.click()
    page.locator(".lesson-nav button", has_text="Mark lesson complete").wait_for()
    wait_saved(page, server, lambda p: START_1 not in p["lessons"])
    assert link.locator(".tick").inner_text() == ""
    assert re.search(r"LESSONS DONE\s+0 / \d+", open_dashboard(page, server).inner_text())


# ---------- drill ----------


def test_drill_timer_pass_fail_next_skip_and_empty_choice(page, server):
    page.goto(server["url"] + "/#/drill")
    scope = page.locator("select.select")
    scope.wait_for()
    page.locator(".block-card").wait_for()
    assert scope.input_value() == "studied"  # exercises were passed in two lessons
    assert "You have not studied a lesson yet" not in page.locator("#main").inner_text()

    scope.select_option("track:00-start-here")  # this track has one exercise
    card = block(page, "Your first program")
    card.wait_for()
    timer = page.locator(".timer")
    result = page.locator("#main [role=status]", has_text=re.compile("Solved in|not solved"))
    next_button = page.get_by_role("button", name="Next exercise")
    assert "1 exercise in this choice" in page.locator("#main").inner_text()
    assert timer.inner_text() == "20:00" and page.get_by_text("starts when you type").is_visible()
    starter = get_code(card)
    assert "greeting =" not in starter  # from memory: not the code saved in the lesson

    set_code(card, starter + "greeting = 'Hello'\n")  # the first change starts the clock
    page.wait_for_function("() => /^19:5\\d$/.test(document.querySelector('.timer').textContent)")
    assert page.get_by_text("starts when you type").count() == 0
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.bad", has_text="Not yet").wait_for()
    assert next_button.is_hidden() and result.count() == 0  # a failed Check does not end the attempt

    set_code(card, FIRST_PROGRAM_SOLUTION)
    card.get_by_role("button", name="Check").click()
    result.get_by_text(re.compile(r"Solved in 0 min \d+ s — easy\. Next review: in 1 day \(\d{4}-\d\d-\d\d\)\.")).wait_for()
    assert next_button.is_visible()
    progress = wait_saved(page, server, lambda p: p["exercises"][FIRST_PROGRAM]["passed"])
    assert progress["exercises"][FIRST_PROGRAM]["code"] == FIRST_PROGRAM_SOLUTION  # the lesson's code is kept

    next_button.click()
    page.locator(".timer", has_text="20:00").wait_for()
    card.wait_for()
    assert next_button.is_hidden() and get_code(card) == starter
    page.get_by_role("button", name="I could not solve it").click()
    result.get_by_text(re.compile(r"Marked as not solved\..* Next review: in 1 day")).wait_for()
    assert "pass-banner bad" in result.get_attribute("class") and next_button.is_visible()
    progress = wait_saved(page, server, lambda p: p["srs"][FIRST_PROGRAM]["quality"] == 1)
    assert progress["srs"][FIRST_PROGRAM]["reps"] == 0 and progress["srs"][FIRST_PROGRAM]["due"] == day(1)
    assert progress["exercises"][FIRST_PROGRAM]["passed"] is True  # giving up in a drill does not undo the pass

    scope.select_option("track:14-weekly-customer-practice")
    page.get_by_text("This choice has no coding exercises. Choose another track").wait_for()
    assert page.locator(".block-card").count() == 0

    scope.select_option("track:01-python-from-zero")
    head = page.locator(".block-card .block-head")
    head.wait_for()
    shown = head.inner_text()
    page.get_by_role("button", name="Skip").click()
    page.wait_for_function(
        "(old) => { const h = document.querySelector('.block-card .block-head'); return h && h.innerText !== old; }", arg=shown
    )
    assert page.locator(".timer").inner_text() == "20:00"


def test_due_exercise_goes_from_today_to_drill_and_a_clean_pass_clears_the_solution_mark(page, server, edit_progress):
    def next_day(progress):
        progress["exercises"][MONTHLY]["assisted"] = True  # as if it was passed with the solution open
        progress["srs"][MONTHLY].update(due=day(-1), last=day(-2))
        for other in (EVEN_ODD, FIRST_PROGRAM):  # reviewed yesterday, so today's limit of 2 drills is not used up
            progress["srs"][other]["last"] = day(-1)

    as_if_time_passed(edit_progress, next_day)
    tiles = open_dashboard(page, server)
    assert re.search(r"DUE FOR REVIEW TODAY\s+1\s+1 exercise · 0 concepts", tiles.inner_text())
    assert page.locator(".stat-grid a", has_text="Drill 1 due").get_attribute("href") == "#/drill/due"

    steps = open_today(page, server)
    assert "1 exercise due today" in steps.nth(1).inner_text()
    steps.nth(1).get_by_role("link", name="Start the drill").click()
    card = block(page, "Monthly cost")
    card.wait_for()
    assert page.url.endswith("#/drill/due")
    scope = page.locator("select.select")
    assert scope.input_value() == "due" and scope.locator("option").first.inner_text() == "Due today (1)"
    assert card.locator(".state").inner_text() == "✓ passed with the solution open"
    assert "monthly_cost = 0" in get_code(card)

    set_code(card, MONTHLY_SOLUTION.replace("instances = 4", "instances = 2 + 2"))
    card.get_by_role("button", name="Check").click()
    page.locator("#main [role=status]", has_text=re.compile(r"Solved in 0 min \d+ s — easy\. Next review: in 6 days")).wait_for()
    assert card.locator(".state").inner_text() == "✓ passed"
    progress = wait_saved(page, server, lambda p: p["srs"][MONTHLY]["interval"] == 6)
    assert progress["exercises"][MONTHLY] == {"passed": True, "code": MONTHLY_SOLUTION}
    assert progress["srs"][MONTHLY]["due"] == day(6)

    open_lesson(page, server, VALUES, "Values, variables and types")
    assert block(page, "Monthly cost").locator(".state").inner_text() == "✓ passed"
    steps = open_today(page, server)
    assert "Done: 1 drill today." in steps.nth(1).inner_text()


# ---------- playground ----------


def test_playground_runs_python_javascript_and_sql_and_keeps_each_code(page, server):
    page.goto(server["url"] + "/#/playground")
    editor = page.locator("#main .inner")
    language = page.get_by_label("Language")
    run = page.get_by_role("button", name="Run (Ctrl+Enter)")
    out = page.locator(".output")
    editor.locator(".CodeMirror").wait_for()
    assert language.input_value() == "python" and out.inner_text() == "Output appears here."

    editor.locator(".CodeMirror").click()
    page.keyboard.press("Control+Enter")
    out.get_by_text("sorted: [1, 3, 5, 8]").wait_for()
    assert "total: 17" in out.inner_text()
    page.keyboard.press("Escape")
    assert page.evaluate("document.activeElement.textContent") == "Run (Ctrl+Enter)"
    python_code = "x = 1\nprint('before the error')\nprint(x / 0)\n"
    set_code(editor, python_code)
    run.click()
    out.locator(".test.bad", has_text="ZeroDivisionError: division by zero").wait_for()
    assert "before the error" in out.inner_text() and "line 3" in out.inner_text()

    language.select_option("js")
    assert get_code(editor).startswith("// Playground: JavaScript")
    run.click()
    out.get_by_text("sorted: [1,3,5,8]").wait_for()
    js_code = "const user = {};\nconsole.log('start');\nconsole.log(user.address.city);\n"
    set_code(editor, js_code)
    run.click()
    out.locator(".test.bad", has_text="TypeError: Cannot read properties of undefined (reading 'city')").wait_for()
    assert "start" in out.inner_text()

    language.select_option("sql")
    assert get_code(editor).startswith("-- Playground: SQLite")
    run.click()
    out.locator(".result-table").wait_for()
    assert out.locator("th").all_inner_texts() == ["user", "gpus"]
    assert out.locator("tbody tr").all_inner_texts() == ["bo\t8", "ana\t3"]
    set_code(editor, "SELEC 1;")
    run.click()
    out.locator(".test.bad", has_text='SQL error: near "SELEC": syntax error').wait_for()
    assert out.locator(".result-table").count() == 0

    # Each language keeps its own code, also after a reload.
    language.select_option("python")
    assert get_code(editor) == python_code
    language.select_option("js")
    assert get_code(editor) == js_code
    page.reload()
    page.locator("h1", has_text="Playground").wait_for()
    assert language.input_value() == "js" and get_code(editor) == js_code
    language.select_option("sql")
    assert get_code(editor) == "SELEC 1;"


def test_playground_keeps_code_you_did_not_run(page, server):
    page.goto(server["url"] + "/#/playground")
    editor = page.locator("#main .inner")
    editor.locator(".CodeMirror").click()
    page.keyboard.press("Control+End")
    page.keyboard.type("\nprint('my unsaved idea')")
    typed = get_code(editor)
    page.locator(".app-nav a", has_text="Today").click()
    page.locator("h1", has_text="Today").wait_for()
    page.go_back()
    page.locator("h1", has_text="Playground").wait_for()
    assert get_code(editor) == typed


# ---------- deep links, Back and Forward ----------


def test_reload_keeps_the_page_and_back_forward_work(page, server):
    pages = [
        (f"lesson/{VALUES}", "Values, variables and types"),
        ("drill", "Timed drill"),
        ("review", "Review queue"),
        ("today", "Today"),
        ("playground", "Playground"),
    ]
    for address, heading in pages:
        page.goto(f"{server['url']}/#/{address}")
        page.locator("#main h1", has_text=heading).wait_for()
        page.reload()
        page.locator("#main h1", has_text=heading).wait_for()
        assert page.url.endswith(f"#/{address}")
        page.wait_for_function("(title) => document.title === title", arg=f"{heading} · FDE Trainer")
    assert page.locator(f'#sidebar a[href="#/lesson/{VALUES}"]').is_hidden()  # not on a lesson: the track is folded

    for heading in ("Today", "Review queue", "Timed drill", "Values, variables and types"):
        page.go_back()
        page.locator("#main h1", has_text=heading).wait_for()
    assert page.url.endswith(f"#/lesson/{VALUES}")
    assert "active" in page.locator(f'#sidebar a[href="#/lesson/{VALUES}"]').get_attribute("class")
    page.go_forward()
    page.locator("#main h1", has_text="Timed drill").wait_for()
    page.go_forward()
    page.locator("#main h1", has_text="Review queue").wait_for()
    assert page.locator(".app-nav a[aria-current=page]").inner_text() == "Review"


# ---------- study time ----------


def test_study_time_counts_active_minutes_only(browser, server):
    before = sum(saved(server)["time"]["days"].values())
    total = lambda p: sum(p["time"]["days"].values()) - before  # noqa: E731
    lesson = "01-python-from-zero/02-strings"
    with own_page(browser, server) as pg:
        pg.clock.install()
        pg.goto(f"{server['url']}/#/lesson/{lesson}")
        pg.locator("article h1", has_text="Strings").wait_for()
        pg.clock.run_for(61_000)  # one minute on the lesson
        progress = wait_saved(pg, server, lambda p: total(p) >= 60)
        assert total(progress) == 60 and progress["time"]["lessons"][lesson] == 60
        minutes = f"{round((before + 60) / 60)} min"  # earlier tests studied a little too

        pg.goto(server["url"] + "/#/")
        pg.locator(".track-card").first.wait_for()
        tiles = pg.locator(".stat-grid").first.inner_text()
        assert re.search(rf"STUDY TIME THIS WEEK\s+{minutes}", tiles) and f"today {minutes}" in tiles

        pg.clock.run_for(10 * 60_000)  # ten minutes with no key and no mouse: away from the desk
        pg.goto(server["url"] + "/#/today")
        pg.locator("h1", has_text="Today").wait_for()
        assert f"Studied today: {minutes}" in pg.locator("#main .inner > p").first.inner_text()
        assert total(saved(server)) == 60

        pg.mouse.move(200, 200)  # back at the desk
        pg.clock.run_for(61_000)
        progress = wait_saved(pg, server, lambda p: total(p) > 60)
        assert 120 <= total(progress) <= 180 and progress["time"]["lessons"][lesson] == 60


# ---------- phone ----------


def test_phone_width_lesson_fits_and_the_buttons_work(browser, server):
    with own_page(browser, server, viewport={"width": 375, "height": 812}) as pg:
        pg.goto(f"{server['url']}/#/lesson/01-python-from-zero/04-loops")
        card = block(pg, "Sum of even numbers")
        card.wait_for()
        sizes = pg.evaluate(
            """() => ({ page: document.documentElement.scrollWidth, main: document.querySelector('#main').scrollWidth,
                        window: window.innerWidth })"""
        )
        assert sizes["page"] <= sizes["window"] and sizes["main"] <= sizes["window"], sizes
        assert pg.locator("#sidebar").is_hidden()

        card.get_by_role("button", name="Check").scroll_into_view_if_needed()
        buttons = card.locator(".toolbar button")
        assert buttons.count() == 7
        for i in range(buttons.count()):
            box = buttons.nth(i).bounding_box()
            assert box and box["x"] >= 0 and box["x"] + box["width"] <= 375 and box["height"] >= 24, (i, box)
        box = card.locator(".CodeMirror").bounding_box()
        assert box and box["x"] >= 0 and box["x"] + box["width"] <= 375

        card.get_by_role("button", name="Check").click()
        card.locator(".pass-banner.bad", has_text="Not yet").wait_for()
        out = card.locator(".output").bounding_box()
        assert out and out["x"] + out["width"] <= 375
        card.get_by_role("button", name="Show solution").click()
        assert card.get_by_role("button", name="Hide solution").is_visible()
        assert pg.evaluate("document.documentElement.scrollWidth") <= 375

        pg.locator("#menuToggle").click()
        pg.locator("#sidebar").get_by_role("link", name="Lists and tuples").click()
        pg.locator("article h1", has_text="Lists and tuples").wait_for()
        assert pg.locator("#sidebar").is_hidden()  # the menu closes after a choice


# ---------- one lesson of each kind ----------


def test_sql_javascript_maths_portfolio_and_written_lessons_render(page, server):
    open_lesson(page, server, "08-sql-for-data/01-select-and-filter", "SELECT")
    query = page.locator(".try-card").nth(1)  # it reads the table that the first example creates
    assert query.locator(".tag").text_content() == "Try it (SQL)"
    query.get_by_role("button", name="Run", exact=True).click()
    table = run_finished(query).locator(".result-table")
    assert table.locator("th").all_inner_texts() == ["user", "gpus", "hours"] and table.locator("tbody tr").count() == 2
    assert page.locator(".block-card .tag", has_text="SQL exercise").count() == 4
    assert block(page, "Long GPU jobs").get_by_text("Tables and data for this exercise").is_visible()

    open_lesson(page, server, "09-javascript-basics/01-javascript-for-python-people", "JavaScript for Python people")
    first = page.locator(".try-card").first
    first.get_by_role("button", name="Run", exact=True).click()
    assert run_finished(first).inner_text().strip() == '["gpu-01","gpu-03"]\nBusiest: gpu-01'
    assert page.locator(".block-card .tag", has_text="JavaScript exercise").count() == 4

    open_lesson(page, server, "02-maths-for-fde/01-big-o-and-logarithms", "Big-O")
    assert page.locator("article .katex").count() >= 10 and page.locator("article .katex-display").count() >= 1
    assert page.locator("article .katex-error").count() == 0
    assert "$$" not in page.locator("article").inner_text()

    lesson = "12-portfolio-projects/02-project-1-document-assistant"
    open_lesson(page, server, lesson, "Project 1")
    milestones = block(page, "Milestones: minimum version")
    assert milestones.locator(".state").inner_text() == "0 / 6"
    milestones.get_by_label(re.compile("^M2")).check()
    milestones.locator(".state", has_text="1 / 6").wait_for()
    key = f"{lesson}#cl-milestones-minimum-version/1"
    wait_saved(page, server, lambda p: p["checklists"].get(key) is True)
    page.reload()
    milestones.locator(".state", has_text="1 / 6").wait_for()
    assert milestones.get_by_label(re.compile("^M2")).is_checked()
    milestones.get_by_label(re.compile("^M2")).uncheck()
    milestones.locator(".state", has_text="0 / 6").wait_for()
    wait_saved(page, server, lambda p: key not in p["checklists"])

    open_lesson(page, server, "06-customer-skills/01-discovery-and-the-case-round", "Discovery")
    case = block(page, "Practice case: the overwhelmed IT desk")
    assert case.locator("textarea").is_visible()
    assert case.get_by_role("button", name="Submit for grading").is_disabled()  # the AI is off
    assert "The AI practice tools are off." in page.locator(".practice").inner_text()
    assert page.locator(".flashcard").count() >= 3 and page.locator(".quiz-q").count() >= 1


def test_maths_lesson_shows_no_raw_formula_code(page, server):
    open_lesson(page, server, "02-maths-for-fde/05-estimation", "Estimation")
    assert page.locator("article .katex").count() >= 5
    assert "\\times" not in page.locator("article").inner_text().replace("\n", " ")


# ---------- many items due at once ----------


def test_today_stops_at_the_daily_limit_and_review_shows_everything(page, server, edit_progress):
    lessons = [
        "02-strings",
        "03-conditions",
        "04-loops",
        "05-lists",
        "06-dicts-and-sets",
        "07-functions",
        "08-errors-and-debugging",
        "09-files-json-csv",
    ]

    def long_ago(progress):
        for name in lessons:  # completed long ago: every flashcard of these lessons is due
            progress["lessons"][f"01-python-from-zero/{name}"] = "2024-01-08T09:00:00"

    as_if_time_passed(edit_progress, long_ago)
    open_review(page, server)
    due = page.locator("#main .flashcard").count()
    assert due > 30
    assert page.get_by_role("heading", name=re.compile(rf"Due for spaced repetition \({due}\)")).is_visible()

    steps = open_today(page, server)
    shown = steps.nth(0).locator(".flashcard, .quiz-q").count()
    assert 0 < shown <= 30
    assert f"({shown} left)" in steps.nth(0).locator("h2").inner_text()
    waiting = steps.nth(0).get_by_text(re.compile(r"\d+ more items? wait for tomorrow \(daily limit: 30\)")).inner_text()
    assert int(waiting.split()[0]) == due - shown
    assert steps.nth(0).get_by_role("link", name="Review").get_attribute("href") == "#/review"
    assert "done-step" not in steps.nth(2).get_attribute("class")  # no lesson was completed today
    # What went wrong today is named, with the lesson to read again.
    weak = page.locator(".weak-list")
    assert "Values, variables and types" in weak.inner_text() and "quiz answer wrong" in weak.inner_text()

    tiles = open_dashboard(page, server).inner_text()
    assert re.search(rf"LESSONS DONE\s+{len(lessons)} / \d+", tiles)
    assert re.search(rf"DUE FOR REVIEW TODAY\s+{due}\s+0 exercises · {due} concepts · open Today", tiles)
    python = page.locator("#sidebar .track").filter(has_text="1. Python from zero")
    assert f"{len(lessons)}/17" in python.locator(".track-title").inner_text()


def test_very_long_output_is_cut_and_says_so(page, server):
    page.goto(server["url"] + "/#/playground")
    editor = page.locator("#main .inner")
    editor.locator(".CodeMirror").wait_for()
    out = editor.locator(".output")
    run = page.get_by_role("button", name="Run (Ctrl+Enter)")
    set_code(editor, "print('x' * 30000)\n")
    run.click()
    out.filter(has_text="output cut: only the first 20,000 characters are shown").wait_for(timeout=180000)
    assert out.inner_text().count("x") == 20000

    page.get_by_label("Language").select_option("js")
    set_code(editor, "console.log('z'.repeat(30000));\n")
    run.click()
    out.filter(has_text="output cut: only the first 20,000 characters are shown").wait_for()
    assert out.inner_text().count("z") == 20000

    set_code(editor, "console.log('short');\n")
    run.click()
    out.filter(has_text="short").wait_for()
    assert "output cut" not in out.inner_text()


def test_dashboard_shows_study_time_of_this_visit_without_a_reload(page, server):
    page.clock.install()
    page.goto(f"{server['url']}/#/lesson/{VALUES}")
    page.reload()  # the fixture loaded the app before the clock was replaced: the timer must start with the new clock
    page.locator("article h1").wait_for()
    before = page.evaluate(
        "async (id) => (await (await fetch('/api/progress', { headers: { 'X-FDE-Token': "
        "document.querySelector('meta[name=\"fde-token\"]').content } })).json()).time?.lessons?.[id] || 0",
        VALUES,
    )
    page.mouse.move(200, 200)  # the timer counts only while you use the page
    with page.expect_response(lambda r: r.url.endswith("/api/time")) as sent:
        page.clock.run_for(70_000)  # a report goes out after one minute of study
    assert sent.value.json()["time"]["lessons"][VALUES] == before + 60
    page.locator(".app-nav a", has_text="Dashboard").click()  # no reload
    row = page.locator(f'.lesson-list a[href="#/lesson/{VALUES}"]')
    row.first.wait_for(state="attached")
    assert f"{round((before + 60) / 60)} min studied" in row.first.text_content()
