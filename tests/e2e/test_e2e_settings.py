"""End-to-end tests for the Settings page and the first-run setup ("Get started" guide).

The tests in this file share one server (see conftest.py), and a saved setting cannot be
un-saved from the page (an API key or a local model cannot be removed). So the ORDER matters:
the tests for a brand-new user come first, then the ones that save settings. A test that needs
an earlier one says so in its docstring.

Nothing here calls a real AI: /api/tutor and /api/generate are answered by the test itself.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

# The server may wait 2 seconds for Ollama (conftest.py points it at a closed port), so 5 seconds is too tight.
expect.set_options(timeout=20000)

FAKE_KEY = "sk-ant-test-" + "A1b2C3d4" * 5  # looks like a key; it is not one
NO_LOCAL_MODEL = "Choose a local model in Settings (Which AI answers). It needs Ollama: see Setup, Local model."
NO_OLLAMA = "Ollama is not running. Start it, then reload this page."
BAD_BUDGET = "The limit must be a number from 0 to 10000 (0 = no limit). It was not changed."
LOOPS = "/#/lesson/01-python-from-zero/04-loops"
PROFILE = (
    "- Current role: support engineer\n- Goal: forward deployed engineer\n"
    '- <script>window.__xss = 1</script><img src=x onerror="window.__xss = 2"> <b>bold</b>'
)


# ---------- helpers ----------


@pytest.fixture(autouse=True)
def no_real_ai(page):
    """Once a key is saved the server could call the real API: answer the AI addresses here."""
    page.route("**/api/tutor", lambda route: route.fulfill(body="(test reply)", content_type="text/plain"))
    page.route("**/api/generate", lambda route: route.fulfill(status=503, json={"detail": "No AI in tests."}))


def saved_env(server) -> dict[str, str]:
    """The settings file the server writes (the temporary .env of this test run)."""
    path = server["data"] / "test.env"
    if not path.exists():
        return {}
    lines = [line for line in path.read_text(encoding="utf-8").splitlines() if "=" in line]
    return dict(line.split("=", 1) for line in lines)


def saved_progress(server) -> dict:
    return json.loads((server["data"] / "progress.json").read_text())


def wait_settings(page):
    """The Settings page is drawn card by card; the Reset button is in the last card."""
    page.get_by_role("button", name="Reset progress…").wait_for()


def open_settings(page, server):
    page.goto(server["url"] + "/#/settings")
    wait_settings(page)


def open_dashboard(page, server):
    page.goto(server["url"] + "/#/")
    page.wait_for_selector(".track-card")


def card(page, title: str):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def feature_row(page, label: str):
    return card(page, "Which AI answers").locator("tr").filter(has_text=label)


def saving(page):
    """Wait for the server's answer to a save: the "Saved" line of an earlier save is not proof of this one."""
    return page.expect_response(lambda reply: reply.url.endswith("/api/settings") and reply.request.method == "POST")


def step(page, title: str):
    return page.locator(".start-card li").filter(has_text=title)


def complete_a_lesson(page):
    page.get_by_role("button", name="Mark lesson complete").click()
    done = page.get_by_role("button", name=re.compile("Completed"))
    anyway = page.get_by_role("button", name="Mark complete anyway")  # shown when exercises are still open
    expect(done.or_(anyway)).to_be_visible()
    if anyway.is_visible():
        anyway.click()
    expect(done).to_be_visible()


def import_file(page, name: str, content: str) -> str:
    """Choose a file in "Back up or move your data", click Import, and return the message."""
    box = card(page, "Back up or move your data")
    status = box.get_by_role("status")
    box.get_by_label("Choose an export file").set_input_files(
        {"name": name, "mimeType": "application/json", "buffer": content.encode()}
    )
    status.evaluate("node => (node.textContent = '')")  # so the wait below sees the message for THIS file
    box.get_by_role("button", name="Import").click()
    expect(status).to_have_text(re.compile(r"^Import"))
    return status.inner_text()


# ---------- a brand-new user (nothing saved yet) ----------


def test_new_user_is_sent_to_settings_and_ai_buttons_are_off(page, server):
    guide = page.locator(".start-card")
    expect(guide.get_by_role("heading", name="Get started")).to_be_visible()
    expect(guide).to_contain_text("5 of 5 steps left")
    expect(guide.locator("li.done")).to_have_count(0)
    ai = step(page, "Set up the AI tutor")
    expect(ai).to_contain_text("Not ready")
    expect(ai.get_by_role("link", name="Open Settings")).to_have_attribute("href", "#/settings")

    # The guide says it once; the separate "AI tutor is off" notice shows only when the guide is hidden.
    expect(page.locator(".notice", has_text="The AI tutor is off")).to_have_count(0)
    ai.get_by_role("link", name="Open Settings").click()
    expect(page.get_by_role("heading", name="Settings and data")).to_be_visible()

    page.goto(server["url"] + LOOPS)
    practice = page.locator(".practice")
    expect(practice.locator(".notice").first).to_contain_text("The AI practice tools are off")
    expect(practice.get_by_role("button", name="New exercise", exact=True)).to_be_disabled()
    expect(practice.get_by_role("button", name="Check my explanation")).to_be_disabled()


def test_new_user_notice_does_not_ask_for_a_file_edit_and_a_restart(page):
    notice = step(page, "Set up the AI tutor").inner_text()
    assert "restart" not in notice and ".env" not in notice, notice


def test_settings_opens_quickly_without_ollama(page, server):
    start = time.monotonic()
    open_settings(page, server)
    assert time.monotonic() - start < 3


def test_fresh_settings_page_usage_local_model_and_clicky(page, server):
    open_settings(page, server)
    usage = card(page, "AI usage this month")
    expect(usage.locator(".stat")).to_contain_text("$0.00")
    expect(usage).to_contain_text(f"0 API calls in {date.today():%Y-%m}")
    expect(usage.locator("table")).to_have_count(0)  # no per-feature rows before the first call

    ai = card(page, "Which AI answers")
    expect(ai).to_contain_text("No key saved")
    expect(feature_row(page, "Tutor, hints and explanations").locator("td").nth(2)).not_to_have_text("Ready")
    local = ai.locator("tr").filter(has=page.get_by_role("cell", name="Local model", exact=True))
    expect(local).to_contain_text("Ollama is not running")  # conftest.py points the server at a closed port

    # Clicky cannot start yet in any case: not Windows, not installed, or installed but no local model is set.
    clicky = card(page, "Clicky (desktop buddy)")
    state = clicky.locator("tr").filter(has_text="State").locator("td").nth(1)
    expect(state).to_contain_text(re.compile(r"Clicky.*(not installed|\.venv|local model|Windows program)"))
    expect(clicky.get_by_role("button")).to_have_count(0)  # no Start button while it cannot start
    expect(clicky.locator("tr").filter(has_text="Starts with the app")).to_contain_text("No")
    expect(card(page, "Voice")).to_contain_text("Ask by microphone")


def test_backend_choice_persists_and_says_why_it_is_not_ready(page, server):
    open_settings(page, server)
    label = "Grading written answers"
    pick = page.get_by_label(f"{label} runs on")
    expect(pick).to_have_value("api")
    with saving(page):
        pick.select_option("local")
    status = card(page, "Which AI answers").locator(".save-status")
    expect(status).to_have_text("Saved. It is in use now.")
    expect(feature_row(page, label).locator("td").nth(2)).to_have_text(NO_LOCAL_MODEL)  # why it is not ready
    assert saved_env(server)["AI_BACKEND_GRADING"] == "local"

    page.reload()
    wait_settings(page)
    pick = page.get_by_label(f"{label} runs on")
    expect(pick).to_have_value("local")
    expect(pick.locator("option:checked")).to_have_text("local model (not set up)")
    expect(feature_row(page, label).locator("td").nth(2)).to_have_text(NO_LOCAL_MODEL)
    # The other features did not move.
    expect(page.get_by_label("Mock interviews runs on")).to_have_value("api")

    with saving(page):
        pick.select_option("api")  # back, for the tests below
    expect(status).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["AI_BACKEND_GRADING"] == "api"


def test_empty_and_bad_api_key_save_nothing(page, server):
    open_settings(page, server)
    ai = card(page, "Which AI answers")
    status = ai.locator(".save-status")
    key = page.get_by_label("Anthropic API key")

    ai.get_by_role("button", name="Save key").click()
    expect(status).to_have_text("Paste a key first.")
    key.fill("   ")
    ai.get_by_role("button", name="Save key").click()
    expect(status).to_have_text("Paste a key first.")

    for bad in ("short", "has spaces and a ; in it " + "x" * 20, "<script>alert(1)</script>" + "x" * 20):
        key.fill(bad)
        ai.get_by_role("button", name="Save key").click()
        expect(status).to_contain_text("does not look like an API key")
        expect(status).to_have_class(re.compile(r"\bbad\b"))
        expect(ai).to_contain_text("No key saved")
    assert "ANTHROPIC_API_KEY" not in saved_env(server)
    expect(feature_row(page, "Tutor, hints and explanations").locator("td").nth(2)).not_to_have_text("Ready")


# ---------- the Get started guide ----------


def test_get_started_steps_tick_and_the_guide_can_be_hidden_and_shown(page, server, wait_progress):
    guide = page.locator(".start-card")
    expect(step(page, "Take the placement test").get_by_role("link", name="Start the test")).to_be_visible()

    # Step 3, the placement test (answering nothing is allowed).
    step(page, "Take the placement test").get_by_role("link", name="Start the test").click()
    page.get_by_role("button", name="See my result").click()
    page.get_by_text("Start with:").wait_for()
    wait_progress(lambda p: p["placement"]["date"])
    open_dashboard(page, server)
    expect(step(page, "Take the placement test")).to_have_class(re.compile("done"))
    expect(step(page, "Take the placement test")).to_contain_text("(done)")

    # Step 4, the study plan: the step's button moves to the plan card on the same page.
    expect(step(page, "Set your study plan")).not_to_have_class(re.compile("done"))
    step(page, "Set your study plan").get_by_role("button", name="Set your plan").click()
    expect(page.get_by_label("Plan start date")).to_be_in_viewport()
    page.get_by_role("button", name="Save plan").click()
    expect(step(page, "Set your study plan")).to_have_class(re.compile("done"))

    # Step 5, the first lesson.
    step(page, "Do your first lesson").get_by_role("link", name="Open the first lesson").click()
    page.wait_for_selector("article h1")
    complete_a_lesson(page)
    wait_progress(lambda p: len(p["lessons"]) == 1)
    open_dashboard(page, server)
    expect(step(page, "Do your first lesson")).to_have_class(re.compile("done"))
    left = 5 - guide.locator("li.done").count()
    expect(guide).to_contain_text(f"{left} of 5 steps left")
    assert left < 5

    # Hide it: it stays hidden after a reload, and Settings brings it back.
    guide.get_by_role("button", name="Hide this guide").click()
    expect(guide).to_have_count(0)
    page.reload()
    page.wait_for_selector(".track-card")
    expect(guide).to_have_count(0)
    open_settings(page, server)
    page.get_by_role("button", name="Show the Get started guide again").click()
    expect(page.get_by_role("button", name="The guide is on the dashboard again")).to_be_visible()
    open_dashboard(page, server)
    expect(guide.get_by_role("heading", name="Get started")).to_be_visible()


# ---------- saving the key, the profile: the last two steps of the guide ----------


def test_api_key_is_saved_works_at_once_and_is_never_shown(page, server):
    replies, bodies = [], []
    page.on("response", lambda reply: replies.append(reply))

    def read_replies():  # a reply's text can only be read before the next full page load
        while replies:
            reply = replies.pop()
            if reply.url.startswith(server["url"]) and reply.status == 200:
                bodies.append(reply.text())

    open_settings(page, server)
    ai = card(page, "Which AI answers")
    key = page.get_by_label("Anthropic API key")
    key.fill(f"  {FAKE_KEY}\n")  # a paste often brings spaces or a line end with it
    ai.get_by_role("button", name="Save key").click()

    expect(ai.locator(".save-status")).to_have_text("Saved. It is in use now.")
    expect(feature_row(page, "Tutor, hints and explanations").locator("td").nth(2)).to_have_text("Ready")  # no reload
    expect(ai).to_contain_text("A key is saved. Model:")
    key = page.get_by_label("Anthropic API key")
    expect(key).to_have_value("")
    expect(key).to_have_attribute("type", "password")
    assert saved_env(server)["ANTHROPIC_API_KEY"] == FAKE_KEY  # on disk, so it is still there after a restart

    # Still without a reload: the dashboard notice is gone, step 1 is done, the lesson's AI buttons work.
    page.evaluate("location.hash = '#/'")
    page.wait_for_selector(".track-card")
    expect(page.locator(".notice", has_text="The AI tutor is off")).to_have_count(0)
    expect(step(page, "Set up the AI tutor")).to_contain_text("Ready. The tutor runs on: Claude API.")
    page.evaluate(f"location.hash = '{LOOPS[2:]}'")
    expect(page.locator(".practice").get_by_role("button", name="New exercise", exact=True)).to_be_enabled()

    # A full reload of Settings: the key is still not in the page, and no reply from the server carried it.
    open_settings(page, server)
    read_replies()
    page.reload()
    wait_settings(page)
    expect(page.get_by_label("Anthropic API key")).to_have_value("")
    assert FAKE_KEY not in page.content()
    read_replies()
    assert len(bodies) > 10
    assert not [body[:80] for body in bodies if FAKE_KEY in body or FAKE_KEY[-12:] in body]


def test_about_you_is_saved_cut_at_the_limit_and_shown_as_text(page, server):
    open_settings(page, server)
    about = card(page, "About you")
    box = page.get_by_label("About you")
    status = about.locator(".save-status")
    profile_file = server["data"] / "profile.md"

    # The limit: typing stops at 4000 characters, and that is what is saved.
    box.fill("x" * 3995)
    box.press("End")
    page.keyboard.type("y" * 20)
    assert len(box.input_value()) == 4000
    with saving(page):
        about.get_by_role("button", name="Save").click()
    expect(status).to_have_text("Saved. It is in use now.")
    assert profile_file.read_text(encoding="utf-8").strip() == "x" * 3995 + "y" * 5

    # Text with HTML in it is kept as the user wrote it, and it is never run.
    box.fill(PROFILE)
    with saving(page):
        about.get_by_role("button", name="Save").click()
    expect(status).to_have_text("Saved. It is in use now.")
    assert profile_file.read_text(encoding="utf-8").strip() == PROFILE

    page.reload()
    wait_settings(page)
    assert page.get_by_label("About you").input_value().strip() == PROFILE
    expect(card(page, "About you").locator("img, script, b")).to_have_count(0)
    open_dashboard(page, server)
    assert page.evaluate("window.__xss") is None
    assert page.locator("img[src='x']").count() == 0


def test_guide_is_gone_when_all_five_steps_are_done(page, server):
    """Needs the tests above: the key, the profile, the placement test, the plan and a lesson."""
    assert saved_env(server).get("ANTHROPIC_API_KEY") and saved_progress(server)["plan"], "run the whole file"
    expect(page.locator("#main h1", has_text="Dashboard")).to_be_visible()
    expect(page.locator(".start-card")).to_have_count(0)
    expect(page.get_by_role("heading", name="Get started")).to_have_count(0)
    expect(page.locator(".notice", has_text="The AI tutor is off")).to_have_count(0)


# ---------- Options ----------


def test_budget_is_saved_and_a_wrong_budget_keeps_the_old_one(page, server):
    open_settings(page, server)
    options = card(page, "Options")
    budget = page.get_by_label("Monthly budget in US dollars")
    status = options.locator(".save-status")

    budget.fill("25")
    budget.press("Tab")
    expect(status).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["MONTHLY_BUDGET_USD"] == "25"

    for wrong in ("-5", "99999999"):
        budget.fill(wrong)
        budget.press("Tab")
        expect(status).to_have_text(BAD_BUDGET)
        expect(status).to_have_class(re.compile(r"\bbad\b"))
        expect(budget).to_have_value("25")  # the field goes back to the saved value
        assert saved_env(server)["MONTHLY_BUDGET_USD"] == "25"

    # Letters cannot be typed into the field at all.
    budget.fill("25")
    budget.press("End")
    page.keyboard.type("abc")
    expect(budget).to_have_value("25")

    page.reload()
    wait_settings(page)
    expect(page.get_by_label("Monthly budget in US dollars")).to_have_value("25")
    expect(card(page, "AI usage this month")).to_contain_text("of $25.00 budget")


def test_emptying_the_budget_field_does_not_remove_the_limit(page, server):
    open_settings(page, server)
    before = saved_env(server).get("MONTHLY_BUDGET_USD", "10")
    budget = page.get_by_label("Monthly budget in US dollars")
    budget.click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.keyboard.type("1e")  # the browser allows "e" in a number field, but "1e" is not a number
    budget.press("Tab")
    status = card(page, "Options").locator(".save-status")
    expect(status).to_have_text(BAD_BUDGET)
    expect(budget).to_have_value(before)
    budget.fill("")
    budget.press("Tab")
    expect(status).to_have_text(BAD_BUDGET)
    expect(budget).to_have_value(before)
    assert saved_env(server).get("MONTHLY_BUDGET_USD", "10") == before


def test_option_switches_persist_and_the_microphone_one_reloads(page, server):
    open_settings(page, server)
    status = card(page, "Options").locator(".save-status")
    pointing = page.get_by_role("checkbox", name=re.compile("point at parts of the page"))
    clicky = page.get_by_role("checkbox", name=re.compile("Start Clicky when the app starts"))
    mic = page.get_by_role("checkbox", name=re.compile("microphone button"))
    expect(pointing).to_be_checked()
    expect(mic).to_be_checked()
    expect(clicky).not_to_be_checked()

    with saving(page):
        pointing.uncheck()
    expect(status).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["TUTOR_POINTING"] == "off"
    with saving(page):
        clicky.check()  # only read when the app starts: nothing is started here
    expect(clicky).to_be_checked()
    for _ in range(100):
        if saved_env(server).get("CLICKY_AUTOSTART") == "on":
            break
        page.wait_for_timeout(100)
    assert saved_env(server)["CLICKY_AUTOSTART"] == "on"
    expect(status).to_have_text("Saved. It is in use now.")

    with page.expect_navigation():  # this switch reloads the page, so the tutor panel is drawn again
        mic.uncheck()
    wait_settings(page)
    assert saved_env(server)["VOICE_INPUT"] == "off"
    expect(page.get_by_role("checkbox", name=re.compile("microphone button"))).not_to_be_checked()
    expect(page.get_by_role("checkbox", name=re.compile("point at parts of the page"))).not_to_be_checked()
    clicky = page.get_by_role("checkbox", name=re.compile("Start Clicky when the app starts"))
    expect(clicky).to_be_checked()
    expect(card(page, "Clicky (desktop buddy)").locator("tr").filter(has_text="Starts with the app")).to_contain_text("Yes")

    with saving(page):
        clicky.uncheck()  # leave it off
    expect(card(page, "Options").locator(".save-status")).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["CLICKY_AUTOSTART"] == "off"


# ---------- the local model ----------


def _with_ollama_models(route):
    """The real reply, changed to what the server says when Ollama runs and has two models:
    the model list, and the local backend is ready once one of them is chosen."""
    reply = route.fetch()
    data = reply.json()
    data["local_models"] = [{"name": "gemma4:12b", "gb": 8.1}, {"name": "qwen3.5:9b", "gb": 6.6}]
    problem = None if data["local_model"] in ("gemma4:12b", "qwen3.5:9b") else NO_LOCAL_MODEL
    data["backends"]["local"]["problem"] = problem
    for feature in data["features"].values():
        if feature["backend"] == "local":
            feature["problem"] = problem
    route.fulfill(response=reply, json=data)


def test_choosing_a_local_model_makes_the_local_backend_ready(page, server):
    page.route("**/api/settings", _with_ollama_models)
    open_settings(page, server)
    ai = card(page, "Which AI answers")
    model = page.get_by_label("Local model")
    expect(model.locator("option")).to_have_text(["Choose a model…", "gemma4:12b (8.1 GB)", "qwen3.5:9b (6.6 GB)"])
    expect(page.get_by_label("Mock interviews runs on").locator("option[value=local]")).to_have_text("local model (not set up)")
    with saving(page):
        model.select_option("gemma4:12b")
    expect(ai.locator(".save-status")).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["LOCAL_MODEL"] == "gemma4:12b"
    expect(page.get_by_label("Local model")).to_have_value("gemma4:12b")
    expect(page.get_by_label("Mock interviews runs on").locator("option[value=local]")).to_have_text("local model")

    with saving(page):
        page.get_by_label("Mock interviews runs on").select_option("local")
    expect(feature_row(page, "Mock interviews").locator("td").nth(2)).to_have_text("Ready")
    with saving(page):
        page.get_by_label("Mock interviews runs on").select_option("api")
    expect(page.get_by_label("Mock interviews runs on")).to_have_value("api")
    expect(ai.locator(".save-status")).to_have_text("Saved. It is in use now.")
    assert saved_env(server)["AI_BACKEND_MOCK"] == "api"


def test_local_backend_is_not_ready_while_ollama_is_not_running(page, server):
    """Needs the test above (a local model is chosen)."""
    assert saved_env(server).get("LOCAL_MODEL"), "run the whole file"
    open_settings(page, server)
    expect(card(page, "Which AI answers")).to_contain_text("Ollama is not running")
    pick = page.get_by_label("New exercises runs on")
    with saving(page):
        pick.select_option("local")
    status_cell = feature_row(page, "New exercises").locator("td").nth(2)
    expect(page.get_by_label("New exercises runs on")).to_have_value("local")
    expect(card(page, "Which AI answers").locator(".save-status")).to_have_text("Saved. It is in use now.")
    expect(status_cell).to_have_text(NO_OLLAMA)
    expect(status_cell.locator(".state-dot.warn")).to_have_count(1)  # orange: set up, but Ollama does not answer
    expect(pick.locator("option[value=local]")).to_have_text("local model (not working now)")
    with saving(page):
        page.get_by_label("New exercises runs on").select_option("api")
    expect(feature_row(page, "New exercises").locator("td").nth(2)).to_have_text("Ready")


# ---------- back up, import, reset ----------


def test_import_of_a_wrong_file_gives_a_message_and_changes_nothing(page, server):
    open_settings(page, server)
    before = saved_progress(server)
    box = card(page, "Back up or move your data")
    box.get_by_role("button", name="Import").click()
    expect(box.get_by_role("status")).to_have_text("Choose an export file first.")

    assert import_file(page, "notes.txt", "this is not JSON {").startswith("Import failed")
    assert "not an FDE Trainer export file" in import_file(page, "other.json", json.dumps({"app": "other", "progress": {}}))
    assert import_file(page, "list.json", "[1, 2, 3]").startswith("Import failed")
    assert import_file(page, "empty.json", "").startswith("Import failed")

    assert saved_progress(server) == before
    expect(page.get_by_role("heading", name="Settings and data")).to_be_visible()


def test_import_of_a_damaged_export_says_the_file_is_wrong(page, server):
    open_settings(page, server)
    before = saved_progress(server)
    damaged = {
        "app": "fde-trainer",
        "version": 1,
        "progress": {"lessons": {"x/y": "2026-01-01"}},
        "chats": ["hello"],
        "generated": {},
        "mocks": {},
    }
    message = import_file(page, "damaged.json", json.dumps(damaged))
    assert message.startswith("Import failed") and "This export file is damaged" in message, message
    assert saved_progress(server) == before  # nothing of the file was merged


def test_export_reset_with_confirmation_and_import_brings_it_back(page, server, wait_progress, tmp_path):
    page.goto(server["url"] + "/#/lesson/01-python-from-zero/02-strings")
    page.wait_for_selector("article h1")
    lesson = "01-python-from-zero/02-strings"
    if lesson not in saved_progress(server)["lessons"]:
        complete_a_lesson(page)
    wait_progress(lambda p: lesson in p["lessons"])
    open_settings(page, server)

    # Export: a JSON file with the progress in it, and no settings or key.
    box = card(page, "Back up or move your data")
    with page.expect_download() as download:
        box.get_by_role("button", name="Export all my data").click()
    assert re.fullmatch(r"fde-trainer-export-\d{4}-\d{2}-\d{2}\.json", download.value.suggested_filename)
    export_path = tmp_path / "export.json"
    download.value.save_as(export_path)
    text = export_path.read_text(encoding="utf-8")
    exported = json.loads(text)
    assert exported["app"] == "fde-trainer" and lesson in exported["progress"]["lessons"]
    assert set(exported) >= {"progress", "chats", "generated", "mocks"}
    assert "ANTHROPIC" not in text and FAKE_KEY not in text
    expect(box.get_by_role("status")).to_have_text("Export saved to your Downloads folder.")

    # Reset: the first click only asks; Cancel keeps everything.
    reset = card(page, "Start again")
    yes = reset.get_by_role("button", name="Yes, reset my progress")
    expect(yes).to_be_hidden()
    reset.get_by_role("button", name="Reset progress…").click()
    expect(reset).to_contain_text("Are you sure?")
    reset.get_by_role("button", name="Cancel").click()
    expect(yes).to_be_hidden()
    assert lesson in saved_progress(server)["lessons"]

    reset.get_by_role("button", name="Reset progress…").click()
    yes.click()
    expect(reset.get_by_role("status")).to_have_text("Progress reset. Your browser copy was cleared too.")
    expect(yes).to_be_hidden()
    assert saved_progress(server)["lessons"] == {}
    assert lesson in json.loads((server["data"] / "progress.backup.json").read_text())["lessons"]
    assert page.evaluate("JSON.parse(localStorage.getItem('fde-trainer-progress')).lessons") == {}

    # Import the export: the lesson is back.
    box.get_by_label("Choose an export file").set_input_files(export_path)
    box.get_by_role("button", name="Import").click()
    expect(box.get_by_role("status")).to_contain_text("Imported. Added 0 chats, 0 exercises and 0 mocks.")
    assert lesson in saved_progress(server)["lessons"]
    open_dashboard(page, server)
    page.locator(".track-head", has_text="1. Python from zero").click()
    expect(page.locator(".lesson-list a.done", has_text="Strings")).to_be_visible()


# ---------- a phone ----------


def test_settings_on_a_phone_has_no_sideways_scroll(page, server):
    page.set_viewport_size({"width": 375, "height": 812})
    open_settings(page, server)
    too_wide = """() => {
      const width = document.documentElement.clientWidth;
      const out = [];
      if (document.documentElement.scrollWidth > width + 1) out.push(`page is ${document.documentElement.scrollWidth}px wide`);
      const main = document.querySelector('#main');
      if (main.scrollWidth > main.clientWidth + 1) out.push(`#main is ${main.scrollWidth}px wide in ${main.clientWidth}px`);
      for (const node of main.querySelectorAll('input, select, textarea, button, a.btn, table, .card')) {
        if (!node.offsetParent) continue;  // hidden (the reset confirmation)
        const box = node.getBoundingClientRect();
        if (box.right > width + 1) out.push(`${node.getAttribute('aria-label') || node.querySelector?.('h2')?.textContent || node.textContent.trim().slice(0, 40)}: ends at ${Math.round(box.right)}px`);
      }
      return out;
    }"""
    # The page is measured again until it is still: a scroll bar that appears while the cards are drawn changes the widths.
    wide = None
    for _ in range(20):
        wide = page.evaluate(too_wide)
        if not wide:
            break
        page.wait_for_timeout(250)
    assert wide == [], f"Wider than a 375px screen: {wide}"
    # The controls work at this width: the last button on the page can be clicked.
    page.get_by_role("button", name="Reset progress…").click()
    expect(page.get_by_role("button", name="Cancel")).to_be_visible()
    page.get_by_role("button", name="Cancel").click()


# ---------- last: this one removes the study plan ----------


def test_import_with_a_wrong_plan_date_does_not_break_the_dashboard(page, server):
    change = page.get_by_role("button", name="Change plan")  # as for a user who has not set a plan yet
    expect(change.or_(page.get_by_role("button", name="Save plan"))).to_be_visible()
    if change.is_visible():
        change.click()
    expect(page.get_by_role("button", name="Save plan")).to_be_visible()
    open_settings(page, server)
    damaged = {"app": "fde-trainer", "version": 1, "progress": {"plan": {"start": "next monday", "hours_per_week": 10}}}
    message = import_file(page, "old-export.json", json.dumps(damaged))
    assert "This export file is damaged" in message, message
    assert not saved_progress(server)["plan"]
    open_dashboard(page, server)
    expect(page.get_by_text("LESSONS DONE", exact=True)).to_be_visible()
    expect(page.get_by_text("Skill map")).to_be_visible(timeout=5000)


def test_export_and_reset_say_so_when_the_server_does_not_answer(page, server):
    open_settings(page, server)
    page.route("**/api/export", lambda route: route.abort())
    page.route("**/api/reset", lambda route: route.abort())
    backup = card(page, "Back up or move your data")
    backup.get_by_role("button", name="Export all my data").click()
    expect(backup.get_by_role("status")).to_contain_text("Export failed, no file was made")

    again = card(page, "Start again")
    again.get_by_role("button", name="Reset progress…").click()
    again.get_by_role("button", name="Yes, reset my progress").click()
    expect(again.get_by_role("status")).to_contain_text("Reset failed, nothing was changed")
    expect(again.get_by_role("button", name="Yes, reset my progress")).to_be_visible()  # still open, to try again


def test_about_you_shows_what_another_tab_saved_unless_you_are_editing(page, server):
    def save_in(tab, text):
        tab.get_by_label("About you").fill(text)
        with tab.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "POST"):
            card(tab, "About you").get_by_role("button", name="Save").click()

    open_settings(page, server)
    box = page.get_by_label("About you")
    other = page.context.new_page()
    open_settings(other, server)
    save_in(other, "- Goal: saved in the other tab")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    expect(box).to_have_value(re.compile(r"^- Goal: saved in the other tab\s*$"))

    box.fill("- Goal: typed here, not saved yet")
    save_in(other, "- Goal: second save")
    page.evaluate("window.dispatchEvent(new Event('focus'))")
    page.wait_for_timeout(500)
    expect(box).to_have_value("- Goal: typed here, not saved yet")  # your own text is never replaced
