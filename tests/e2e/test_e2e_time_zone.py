"""Dates on the learner's own calendar, not in UTC.

The browser here is in New York at 23:30 on 9 December (04:30 on 10 December in UTC). Before the fix,
the page used the UTC date: the plan started "tomorrow", a lesson done tonight did not count as done
today, and mock interviews were listed 5 hours late.
"""

from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402


def _ai_on(route):
    """The server's answer, with the AI marked as set up (the replies are faked in the browser)."""
    body = route.fetch().json()
    route.fulfill(json={**body, "tutor_ready": True, "tutor_help": ""})


LOCAL_NOW = "2026-12-09T23:30:00-05:00"


@pytest.fixture
def ny(browser, server):
    context = browser.new_context(viewport={"width": 1280, "height": 900}, timezone_id="America/New_York")
    context.set_default_timeout(60000)
    context.route("**/*", lambda r: r.continue_() if r.request.url.startswith(server["url"]) else r.abort())
    pg = context.new_page()
    errors: list[str] = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.clock.set_fixed_time(LOCAL_NOW)
    pg.goto(server["url"] + "/#/")
    pg.wait_for_selector(".track-card")
    yield pg
    context.close()
    assert not errors, errors


def test_plan_start_and_placement_date_are_the_local_date(ny, server, wait_progress):
    expect(ny.get_by_label("Plan start date")).to_have_value("2026-12-09")
    ny.goto(server["url"] + "/#/placement")
    ny.get_by_role("button", name="See my result").click()
    ny.get_by_text("Your result").wait_for()
    assert wait_progress(lambda p: p["placement"]["date"])["placement"]["date"] == "2026-12-09"


def test_lesson_done_tonight_counts_as_done_today(ny, server):
    ny.goto(server["url"] + "/#/lesson/01-python-from-zero/01-values-and-variables")
    ny.locator(".lesson-nav button", has_text="Mark lesson complete").click()
    ny.locator(".open-items").get_by_role("button", name="Mark complete anyway").click()
    ny.locator(".lesson-nav button", has_text="Completed").wait_for()
    ny.goto(server["url"] + "/#/today")
    step = ny.locator(".step-card", has_text="Study the next lesson")
    expect(step).to_contain_class("done-step")


def test_mock_is_listed_at_the_local_time(ny, server):
    def tutor(route):
        last = route.request.post_data_json["messages"][-1]["content"]
        text = "Good.\n\nVerdict: hire" if last.startswith("FEEDBACK") else "Hello, tell me about you."
        route.fulfill(status=200, content_type="text/plain", body=text)

    ny.route("**/api/tutor", tutor)
    ny.route("**/api/curriculum", _ai_on)
    ny.goto(server["url"] + "/#/mock/behavioural")
    ny.reload()
    ny.get_by_role("button", name="Start", exact=True).click()
    ny.locator("#main .chat-log .msg.assistant").first.wait_for()
    ny.get_by_role("button", name="Get feedback").click()
    ny.locator("#main .chat-log .msg.assistant", has_text="Verdict: hire").wait_for()
    ny.goto(server["url"] + "/#/mock")
    expect(ny.locator("table.history tbody tr").first).to_contain_text("2026-12-09 23:30")
