"""End-to-end tests for the save slots (Settings -> Profiles). Own file, so the slot switches
here do not change the data the other test files see."""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

expect.set_options(timeout=20000)


def slots_card(page):
    return page.locator(".card").filter(has=page.get_by_role("heading", name="Profiles (save slots)", exact=True))


def open_settings(page, server):
    page.goto(server["url"] + "/#/settings")
    slots_card(page).locator(".slot-row").first.wait_for()


def lessons(folder):
    """The lessons saved in one slot's folder ({} when the slot has no progress file yet)."""
    path = folder / "progress.json"
    return json.loads(path.read_text())["lessons"] if path.exists() else {}


def save_lesson(page, lesson_id):
    """Mark a lesson done through the page's own API code path (token and slot header)."""
    return page.evaluate(
        """async (id) => {
          const { saveProgress } = await import('/static/js/api.js');
          try { await saveProgress('lessons', id, '2026-12-01'); return 'ok'; } catch (e) { return e.message; }
        }""",
        lesson_id,
    )


def test_profiles_keep_progress_and_browser_data_apart(page, server):
    assert save_lesson(page, "x/slot-one") == "ok"
    open_settings(page, server)
    rows = slots_card(page).locator(".slot-row")
    expect(rows).to_have_count(3)
    expect(rows.nth(0)).to_contain_text("In use")
    expect(rows.nth(0)).to_contain_text("1 lesson done")
    expect(page.locator("#slotChip")).to_be_hidden()  # one profile only: no chip

    rows.nth(1).get_by_role("button", name="Use this profile").click()
    page.wait_for_selector(".track-card")  # the page reloaded on the dashboard
    expect(page.locator("#slotChip")).to_have_text("Profile 2")
    assert page.evaluate("document.querySelector('meta[name=fde-slot]').content") == "2"
    # The browser copy of profile 1 was NOT merged into profile 2.
    assert "x/slot-one" not in lessons(server["data"] / "slots" / "2")
    assert page.evaluate("localStorage.getItem('fde-slot2:fde-trainer-progress') !== null")

    assert save_lesson(page, "x/slot-two") == "ok"
    open_settings(page, server)
    slots_card(page).locator(".slot-row").nth(0).get_by_role("button", name="Use this profile").click()
    page.wait_for_selector(".track-card")
    slot1 = json.loads((server["data"] / "progress.json").read_text())
    assert "x/slot-one" in slot1["lessons"] and "x/slot-two" not in slot1["lessons"]


def test_rename_and_clear_a_profile(page, server):
    open_settings(page, server)
    row = slots_card(page).locator(".slot-row").nth(1)
    row.get_by_role("button", name="Rename").click()
    row.get_by_label("New name for profile 2").fill("Practice")
    row.get_by_role("button", name="Save name").click()
    expect(slots_card(page).locator(".slot-row").nth(1)).to_contain_text("Practice")
    row = slots_card(page).locator(".slot-row").nth(1)
    row.get_by_role("button", name="Clear…").click()
    row.get_by_role("button", name="Yes, clear it").click()
    expect(slots_card(page).get_by_role("status")).to_contain_text("Profile 2 cleared")
    expect(slots_card(page).locator(".slot-row").nth(1)).to_contain_text("Empty")
    assert not (server["data"] / "slots" / "2" / "progress.json").exists()
    assert list((server["data"] / "cleared").glob("slot2-*/progress.json"))


def test_a_tab_on_the_old_profile_cannot_save(page, server, browser):
    other = page.context.new_page()
    other.goto(server["url"] + "/#/settings")
    slots_card(other).locator(".slot-row").nth(2).get_by_role("button", name="Use this profile").click()
    other.wait_for_selector(".track-card")
    # The first tab still shows profile 1: its save is refused, and profile 3 gets nothing.
    assert "another profile" in save_lesson(page, "x/stale-tab")
    assert "x/stale-tab" not in lessons(server["data"] / "slots" / "3")
    other.goto(server["url"] + "/#/settings")
    slots_card(other).locator(".slot-row").nth(0).get_by_role("button", name="Use this profile").click()
    other.wait_for_selector(".track-card")
    other.close()
