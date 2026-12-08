"""Smoke test of a built or installed FDE Trainer: the app must already run on 127.0.0.1:8765.

    python packaging/windows/smoke_test.py <data folder>

Opens the app in Chromium (Playwright), passes a Python and a SQL exercise, and checks that the
result is saved in <data folder>/progress.json (the user folder, not the program folder).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8765"


def solve(page, lesson: str, title: str, code: str) -> None:
    page.goto(f"{URL}/#/lesson/{lesson}")
    card = page.locator(".block-card").filter(has_text=title)
    card.wait_for()
    page.evaluate(
        """([title, code]) => {
          const card = [...document.querySelectorAll('.block-card')].find(c => c.textContent.includes(title));
          card.querySelector('.CodeMirror').CodeMirror.setValue(code);
        }""",
        [title, code],
    )
    card.get_by_role("button", name="Check").click()
    card.locator(".pass-banner.ok").wait_for(timeout=90000)
    print(f"passed: {title}")


def main(data_dir: Path) -> int:
    errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(URL)
        page.locator(".track-head", has_text="1. Python from zero").wait_for()
        print("dashboard: tracks shown")
        solve(
            page,
            "01-python-from-zero/04-loops",
            "Sum of even numbers",
            "def sum_even(nums):\n    return sum(n for n in nums if n % 2 == 0)\n",
        )
        solve(page, "08-sql-for-data/01-select-and-filter", "Missing end time", "SELECT id FROM jobs WHERE ended IS NULL;")
        browser.close()

    key = "01-python-from-zero/04-loops#ex-sum-of-even-numbers"
    progress_file = data_dir / "progress.json"
    for _ in range(50):
        if progress_file.exists() and key in json.loads(progress_file.read_text(encoding="utf-8")).get("exercises", {}):
            print(f"saved: {progress_file}")
            break
        time.sleep(0.2)
    else:
        errors.append(f"progress not saved in {progress_file}")
    if errors:
        print("FAILED:\n" + "\n".join(errors))
        return 1
    print("smoke test OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
