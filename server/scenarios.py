"""The scenario bank for mock interviews (content/scenarios.json).

Without a bank, the model invents every scenario: the difficulty changes from mock to mock and
the grading has nothing fixed to check. A scenario gives the interviewer a brief, the facts it
must reveal only when asked, and a rubric. Feedback then has a fixed format, so the app can
read the verdict and the gaps (see app.verdict_of and gaps_of).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from server import config

FILE = config.CONTENT_DIR / "scenarios.json"
_cache: tuple[float, dict] | None = None

FEEDBACK_FORMAT = (
    "When you give feedback, use this format exactly. "
    "First, one line per rubric point: the point, then 'met', 'partly met' or 'not met', then one sentence of evidence "
    "from what the candidate said. Be strict: grade what the candidate did, not what they could do. "
    "Then the most important gaps, at most three, each on its own line that starts with 'GAP: ' and says what to "
    "practise in one sentence. "
    "The last line is exactly 'Verdict: X', where X is one of: strong hire, hire, lean hire, lean no, no hire."
)
GAP_RE = re.compile(r"^\W*GAP\s*:\s*(.+?)\s*$", re.M)
VERDICT_LINE_RE = re.compile(r"\bverdict\s*[:\-]\s*\**\s*(strong hire|lean hire|lean no hire|lean no|no hire|hire)\b", re.I)


def load(path: Path | None = None) -> dict[str, list[dict]]:
    """Mode -> its scenarios. Read again only when the file changes."""
    global _cache
    path = path or FILE
    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    if _cache and _cache[0] == mtime and path == FILE:
        return _cache[1]
    data = json.loads(path.read_text(encoding="utf-8"))
    if path == FILE:
        _cache = (mtime, data)
    return data


def get(mode: str, scenario_id: str | None) -> dict | None:
    """One scenario of this mode by its id, or None when the bank does not have it."""
    return next((s for s in load().get(mode, []) if s["id"] == scenario_id), None)


def pick(mode: str, mocks: list[dict]) -> dict | None:
    """The scenario of this mode you did least recently (one you never did comes first).
    So the bank is covered before a scenario repeats."""
    bank = load().get(mode, [])
    if not bank:
        return None
    last: dict[str, str] = {}
    for m in mocks:
        if m.get("mode") == mode and m.get("scenario_id"):
            last[m["scenario_id"]] = max(last.get(m["scenario_id"], ""), str(m.get("started", "")))
    return min(bank, key=lambda s: (last.get(s["id"], ""), bank.index(s)))


def prompt_block(scenario: dict) -> str:
    """The text added to the interviewer's instructions for one scenario."""
    lines = [
        f"Use this scenario and no other. Scenario: {scenario['title']}.",
        f"Open with this, in your own words: {scenario['brief']}",
    ]
    if scenario.get("hidden"):
        lines.append(
            "Facts you know. Reveal a fact only when the candidate asks a question that leads to it. Do not offer them:\n"
            + "\n".join(f"- {fact}" for fact in scenario["hidden"])
        )
    lines.append("Rubric. Grade against these points only:\n" + "\n".join(f"- {point}" for point in scenario["rubric"]))
    lines.append(FEEDBACK_FORMAT)
    return "\n".join(lines)


def gaps_of(messages: list[dict]) -> list[str]:
    """The 'GAP: ...' lines of the interviewer's last feedback."""
    for m in reversed(messages):
        if m.get("role") == "assistant":
            found = [g.strip("* ")[:300] for g in GAP_RE.findall(str(m.get("content", "")))]
            if found:
                return found[:3]
    return []
