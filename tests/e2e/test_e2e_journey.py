"""One learner's journey from a fresh install, with a fake local model (tests/e2e/fake_ai.py) as Ollama.

Nothing in the browser is faked: the Settings page finds the model in the fake Ollama, the tutor
answers through the app server, and the data moves between profiles by export and import.
The steps depend on each other, so this is one test.
"""

from __future__ import annotations

import json

import pytest

pytest.importorskip("playwright.sync_api")
from fake_ai import MODEL, FakeAI  # noqa: E402
from playwright.sync_api import expect  # noqa: E402

expect.set_options(timeout=20000)

FAKE = FakeAI().start()
# A fresh install that runs Ollama but has not chosen a model yet.
pytestmark = pytest.mark.parametrize(
    "server", [{"AI_BACKEND": "local", "LOCAL_BASE_URL": FAKE.url, "LOCAL_MODEL": ""}], ids=["fresh-local"], indirect=True
)
LESSON = "01-python-from-zero/05-lists"


def settings_card(page, title):
    return page.locator(".card").filter(has=page.get_by_role("heading", name=title, exact=True))


def open_settings(page, server):
    page.goto(server["url"] + "/#/settings")
    settings_card(page, "Which AI answers").wait_for()


def use_profile(page, server, n):
    open_settings(page, server)
    settings_card(page, "Profiles (save slots)").locator(".slot-row").nth(n - 1).get_by_role(
        "button", name="Use this profile"
    ).click()
    page.wait_for_selector(".track-card")


def test_fresh_install_to_tutor_answer_then_export_and_import_into_a_new_profile(page, server, tmp_path):
    FAKE.reset()
    # 1. Fresh: the AI is off and the page says where to set it up.
    expect(page.locator("#main")).to_contain_text("Choose a local model in Settings")

    # 2. Settings lists the model that Ollama has; choosing it turns the AI on at once (no restart).
    open_settings(page, server)
    model = page.get_by_label("Local model")
    expect(model.locator("option", has_text=MODEL)).to_have_count(1)
    with page.expect_response(lambda r: r.url.endswith("/api/settings") and r.request.method == "POST"):
        model.select_option(MODEL)
    expect(settings_card(page, "Which AI answers").locator(".save-status")).to_have_text("Saved. It is in use now.")
    env = (server["data"] / "test.env").read_text(encoding="utf-8")
    assert f"LOCAL_MODEL={MODEL}" in env

    # 3. The tutor in a lesson answers through the app server and the fake model.
    page.goto(f"{server['url']}/#/lesson/{LESSON}")
    page.locator('article [data-point="mark-done"]').wait_for()
    page.click("#tutorToggle")
    page.locator("#tutorInput").fill("What is a list?")
    page.locator("#tutorInput").press("Enter")
    page.locator("#tutorLog .msg.assistant li", has_text="two").wait_for()  # the end of the streamed reply
    for _ in range(100):  # the chat is saved after the reply ends
        chats = server["data"] / "chats.json"
        if chats.exists() and LESSON in json.loads(chats.read_text(encoding="utf-8") or "{}"):
            break
        page.wait_for_timeout(100)
    assert FAKE.requests and FAKE.requests[-1].backend == "local"
    page.locator(".lesson-nav button", has_text="Mark lesson complete").click()
    page.locator(".open-items").get_by_role("button", name="Mark complete anyway").click()
    page.locator(".lesson-nav button", has_text="Completed").wait_for()

    # 4. Export.
    open_settings(page, server)
    box = settings_card(page, "Back up or move your data")
    with page.expect_download() as download:
        box.get_by_role("button", name="Export all my data").click()
    path = tmp_path / "export.json"
    download.value.save_as(path)
    exported = json.loads(path.read_text(encoding="utf-8"))
    assert LESSON in exported["progress"]["lessons"] and LESSON in exported["chats"]

    # 5. A new profile starts empty; the import brings the lesson and the chat into it.
    use_profile(page, server, 2)
    expect(page.locator("#slotChip")).to_have_text("Profile 2")
    open_settings(page, server)
    box = settings_card(page, "Back up or move your data")
    box.get_by_label("Choose an export file").set_input_files(str(path))
    box.get_by_role("button", name="Import").click()
    expect(box.get_by_role("status")).to_contain_text("Imported. Added 1 chats")
    slot2 = server["data"] / "slots" / "2"
    assert LESSON in json.loads((slot2 / "progress.json").read_text())["lessons"]
    assert LESSON in json.loads((slot2 / "chats.json").read_text())
    with page.expect_response(lambda r: "/api/chats/" in r.url):
        page.goto(f"{server['url']}/#/lesson/{LESSON}")
    page.locator(".lesson-nav button", has_text="Completed").wait_for()
    if not page.locator("#tutor").is_visible():
        page.click("#tutorToggle")
    page.locator("#tutorLog .msg.assistant", has_text="Fake reply 1").wait_for()  # the chat came with it

    # 6. The AI setting is for the whole app: profile 2 has the tutor too. Profile 1 is unchanged.
    page.locator("#tutorInput").fill("And a tuple?")
    page.locator("#tutorInput").press("Enter")
    page.locator("#tutorLog .msg.assistant", has_text="Fake reply 2").wait_for()
    use_profile(page, server, 1)
    chats1 = json.loads((server["data"] / "chats.json").read_text())
    assert len(chats1[LESSON]) == 2  # profile 2's new question did not go into profile 1
