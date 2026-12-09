"""Every lesson in the browser: each exercise passes with its own solution, and each example runs.

tests/test_content.py checks the solutions with normal Python on the computer. The learner runs
them in the browser (Pyodide, sql.js, a JavaScript worker), where some things differ: for example
Pyodide has no time zone files, so zoneinfo failed there although it worked in normal Python.
This test runs what the learner runs, in the browser, with the internet blocked.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")

# Examples that show an error on purpose (the lesson explains it).
EXAMPLE_ERRORS_EXPECTED = {
    "01-python-from-zero/14-async-python",  # prints a caught ValueError('boom')
}
ERROR_WORDS = ("Traceback", "SyntaxError", "NameError", "TypeError", "ModuleNotFoundError", "no such table", "ReferenceError")


def _lesson_ids(page):
    return page.evaluate(
        """() => fetch('/api/curriculum', { headers: { 'X-FDE-Token': document.querySelector('meta[name=fde-token]').content } })
              .then((r) => r.json()).then((c) => c.tracks.flatMap((t) => t.lessons.map((l) => [l.id, l.title])))"""
    )


def test_every_exercise_passes_with_its_solution_and_every_example_runs_in_the_browser(page, server):
    lessons = _lesson_ids(page)
    assert len(lessons) >= 90
    problems: list[str] = []
    exercises = examples = 0
    for lesson, title in lessons:
        page.goto(f"{server['url']}/#/lesson/{lesson}")
        page.locator("#main h1", has_text=title).wait_for()  # this lesson, not the one before it
        page.locator('article [data-point="mark-done"]').wait_for()

        tries = page.locator("#main .try-card")
        for i in range(tries.count()):
            card = tries.nth(i)
            run = card.get_by_role("button", name="Run", exact=True)
            if run.count() == 0:
                continue
            run.first.click()
            output = card.locator(".output")
            page.wait_for_function("(el) => !el.dataset.running", arg=output.element_handle(), timeout=90000)
            examples += 1
            text = output.inner_text()
            if lesson not in EXAMPLE_ERRORS_EXPECTED and any(w in text for w in ERROR_WORDS):
                problems.append(f"{lesson} example {i + 1}: {text[:300]}")

        cards = page.locator("#main article .block-card")
        for i in range(cards.count()):
            card = cards.nth(i)
            if card.get_by_role("button", name="Check", exact=True).count() == 0:
                continue
            if card.get_by_role("button", name="Show solution").count() == 0:
                problems.append(f"{lesson} exercise {i + 1}: no solution")
                continue
            # The solution is the last code block of the card (hidden until "Show solution").
            code = card.evaluate(
                "(c) => { const p = [...c.querySelectorAll(':scope > .block-body > div:last-child pre code')]; return p.length ? p.at(-1).textContent : null }"
            )
            assert code is not None, f"{lesson} exercise {i + 1}: cannot read the solution"
            card.evaluate("(c, code) => c.querySelector('.CodeMirror').CodeMirror.setValue(code)", code)
            card.get_by_role("button", name="Check", exact=True).click()
            banner = card.locator(".pass-banner")
            banner.wait_for(timeout=90000)
            exercises += 1
            if "ok" not in (banner.get_attribute("class") or ""):
                title = card.locator(".block-head").inner_text()[:60]
                problems.append(f"{lesson} '{title}': fails with its own solution: {card.locator('.output').inner_text()[:400]}")
    assert exercises >= 190 and examples >= 90, (exercises, examples)
    assert not problems, "\n".join(problems)
