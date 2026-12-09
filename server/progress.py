"""The progress document (data/progress.json): its shape, migration, merging, study time
and spaced repetition. Pure functions, so they are easy to test."""

from __future__ import annotations

import copy
import re
import secrets
from datetime import date, datetime, timedelta
from typing import Any

EMPTY_PROGRESS: dict = {
    "lessons": {},  # lesson id -> ISO date completed
    "exercises": {},  # block id -> {"passed": bool, "code": str, "assisted": bool (passed with the solution open)}
    "quizzes": {},  # "<block id>/<question index>" -> bool (last answer correct)
    "written": {},  # block id -> {"answer": str, "feedback": str}
    "last_lesson": None,
    "activity": {},  # ISO date -> number of study actions
    "srs": {},  # item id -> spaced-repetition state (see review()): exercises, quiz questions, cards
    "time": {"days": {}, "lessons": {}},  # seconds studied per day / per lesson
    "checklists": {},  # "<block id>/<item index>" -> True (ticked)
    "plan": {},  # {"start": ISO date, "hours_per_week": number}
    "placement": {},  # {"date": ISO date, "skills": {skill: percent}, "start_track": id}
    "applications": [],  # job search tracker rows (see the job-search lesson)
    "rev": 0,  # +1 on every save; a browser copy with a lower rev is stale (see merge_is_safe)
}
ACTIVITY_SECTIONS = {"lessons", "exercises", "quizzes", "written", "checklists"}
LEGACY_RE = re.compile(r"#(exercise|quiz|written)-\d+")


def empty() -> dict:
    """A new progress document. A deep copy, so a change to it does not change EMPTY_PROGRESS."""
    return copy.deepcopy(EMPTY_PROGRESS)


def normalise(data: dict) -> dict:
    """Fill in sections that older progress files do not have, and drop values of the wrong
    type (a damaged import must not break every page)."""
    result = empty()
    data = copy.deepcopy(data if isinstance(data, dict) else {})
    for key, value in data.items():
        if key == "time":
            if isinstance(value, dict):
                for part in ("days", "lessons"):
                    if isinstance(value.get(part), dict):
                        result["time"][part].update(value[part])
        elif key == "last_lesson":
            result[key] = value if isinstance(value, str) else None
        elif key == "rev":
            result[key] = value if isinstance(value, int) and value >= 0 else 0
        elif key in EMPTY_PROGRESS:
            if isinstance(value, type(EMPTY_PROGRESS[key])):
                result[key] = value
        else:
            result[key] = value  # unknown keys from newer versions are kept
    # One entry of the wrong type inside a section is left out: the pages that read the section
    # expect an object there, and one bad entry gave error 500 on Today, Review and the dashboard.
    for section in ("exercises", "written", "srs"):
        result[section] = {k: v for k, v in result[section].items() if isinstance(v, dict)}
    result["srs"] = {k: v for k, v in result["srs"].items() if isinstance(v.get("due", ""), str)}
    result["activity"] = {k: v for k, v in result["activity"].items() if isinstance(v, int)}
    result["applications"] = [row for row in result["applications"] if isinstance(row, dict)]
    return result


def ensure_row_ids(progress: dict) -> bool:
    """Give every job tracker row an "id" (rows saved by older versions have none). The page saves
    one row by its id, so two tabs do not overwrite each other's rows. Returns True if a row changed."""
    changed = False
    seen: set[str] = set()
    for row in progress["applications"]:
        if not isinstance(row.get("id"), str) or not row["id"] or row["id"] in seen:
            row["id"] = secrets.token_hex(6)
            changed = True
        seen.add(row["id"])
    return changed


def merge_is_safe(server: dict, local: dict) -> bool:
    """A browser copy older than the server file would bring back things the learner removed
    since (a reset, an un-ticked item, a deleted application). Merge only a copy that is not
    older; a lost or new server file (rev 0) always takes the browser copy."""
    server_rev = server.get("rev", 0) or 0
    return server_rev == 0 or (local.get("rev", 0) or 0) >= server_rev


# ---------- migration from position-based block IDs ----------


def _migrate_key(key: str, mapping: dict[str, str]) -> str:
    """One key with its old block ID replaced by the stable one. The text after the block ID
    (the "/<question index>" of a quiz key) stays. A key with no old ID, or one not in `mapping`, comes back unchanged."""
    match = LEGACY_RE.search(key)
    if not match:
        return key
    block_part = key[: match.end()]
    return mapping.get(block_part, block_part) + key[match.end() :]


def migrate(progress: dict, mapping: dict[str, str]) -> tuple[dict, bool]:
    """Rename old IDs like 'lesson#exercise-3' to stable IDs like 'lesson#ex-two-sum'.
    Returns (new progress, changed?)."""
    out = copy.deepcopy(progress)
    changed = False
    for section in ("exercises", "quizzes", "written", "srs"):
        old = out.get(section) or {}
        new = {}
        for key, value in old.items():
            new_key = _migrate_key(key, mapping)
            changed |= new_key != key
            if new_key not in new or key == new_key:  # if both exist, the newest name wins below
                new[new_key] = value
        out[section] = new
    return out, changed


# ---------- merging the browser copy (localStorage) into the file ----------


def merge(server: dict, local: dict) -> dict:
    """Combine two progress copies. Nothing done is ever lost.

    - lessons / written / quizzes: keep every entry; the server's value wins when both have one
    - exercises: passed if passed in either copy; keep the server's code if it has some
    - activity and study time: per key, the larger number
    - srs: the copy reviewed most recently wins
    - checklists: ticked in either copy
    - plan / placement / applications: the server's value, unless it is empty
    """
    merged = normalise(server)
    local = normalise(local or {})
    for section in ("lessons", "written", "quizzes"):
        for key, value in local[section].items():
            if value is not None and key not in merged[section]:
                merged[section][key] = value
    for key, value in local["exercises"].items():
        if not isinstance(value, dict):
            continue
        mine = merged["exercises"].get(key)
        if mine is None:
            merged["exercises"][key] = value
        else:
            if value.get("passed") and not mine.get("passed") and value.get("assisted"):
                mine["assisted"] = True  # the pass comes from the browser copy, with its mark
            mine["passed"] = bool(mine.get("passed") or value.get("passed"))
            if not mine.get("code") and value.get("code"):
                mine["code"] = value["code"]
    for day, count in local["activity"].items():
        if isinstance(count, int):
            merged["activity"][day] = max(merged["activity"].get(day, 0), count)
    for part in ("days", "lessons"):
        for key, secs in local["time"][part].items():
            if isinstance(secs, (int, float)):
                merged["time"][part][key] = max(merged["time"][part].get(key, 0), secs)
    for key, ticked in local["checklists"].items():
        if ticked:
            merged["checklists"][key] = True
    for key in ("plan", "placement"):
        if not merged.get(key) and local.get(key):
            merged[key] = local[key]
    if not merged.get("applications") and local.get("applications"):
        merged["applications"] = local["applications"]
    for key, state in local["srs"].items():
        mine = merged["srs"].get(key)
        if not isinstance(state, dict):
            continue
        if mine is None or state.get("last", "") > mine.get("last", ""):
            merged["srs"][key] = state
    if not merged.get("last_lesson") and local.get("last_lesson"):
        merged["last_lesson"] = local["last_lesson"]
    return merged


# ---------- study time ----------


def add_time(progress: dict, lesson_id: str | None, seconds: int, today: date) -> dict:
    """Add study time to today's total and, with a lesson ID, to that lesson's total. Returns a new document."""
    seconds = max(0, min(int(seconds), 300))  # one report covers at most 5 minutes
    out = normalise(progress)
    day = today.isoformat()
    out["time"]["days"][day] = out["time"]["days"].get(day, 0) + seconds
    if lesson_id:
        out["time"]["lessons"][lesson_id] = out["time"]["lessons"].get(lesson_id, 0) + seconds
    return out


def week_seconds(progress: dict, today: date) -> int:
    """Seconds studied in the last 7 days, including today."""
    days = (progress.get("time") or {}).get("days") or {}
    return sum(days.get((today - timedelta(days=i)).isoformat(), 0) for i in range(7))


# ---------- spaced repetition (SM-2) ----------


def _number(value: object, default: float, kind: type) -> Any:
    """value as kind (int or float), or default when it is not a finite number of 0 or more."""
    try:
        number = kind(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if 0 <= number < 1e6 else default


# The longest gap between two reviews: 10 years. A larger one could pass the last date Python knows.
MAX_INTERVAL_DAYS = 3650


def review(state: dict | None, quality: int, today: date) -> dict:
    """Update one item's schedule with the SM-2 algorithm.

    quality: 5 = easy, 4 = good, 3 = hard but solved, 0-2 = failed (start again).
    State: reps (successful reviews in a row), interval (days), ease (>= 1.3), due (ISO date), last.
    """
    quality = max(0, min(5, int(quality)))
    # No state yet: this is the first result of the item (an exercise passed or a quiz question
    # answered in its lesson). That starts the schedule; it is not a review of something due.
    first = state is None
    state = dict(state or {"reps": 0, "interval": 0, "ease": 2.5})
    if quality >= 3 and state.get("last") == today.isoformat() and _number(state.get("reps"), 0, int) > 0:
        return state  # already reviewed successfully today: keep the schedule
    # A state from an old or imported file can hold anything: a bad number starts that part again.
    ease = _number(state.get("ease"), 2.5, float)
    reps = _number(state.get("reps"), 0, int)
    interval = _number(state.get("interval"), 0, int)
    if quality < 3:
        reps, interval = 0, 1
    else:
        reps += 1
        interval = 1 if reps == 1 else 6 if reps == 2 else min(MAX_INTERVAL_DAYS, round(interval * ease))
    ease = max(1.3, ease + 0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02))
    return {
        "reps": reps,
        "interval": interval,
        "ease": round(ease, 3),
        "due": (today + timedelta(days=interval)).isoformat(),
        "last": today.isoformat(),
        "quality": quality,
        **({"first": True} if first else {}),
    }


QUIZ_KEY_RE = re.compile(r"#q-[^/#]*/\d+$")


def is_concept(key: str) -> bool:
    """Quiz questions and flashcards are 'concepts'; everything else in srs is a coding exercise."""
    return key.startswith("card:") or bool(QUIZ_KEY_RE.search(key))


def valid_plan(plan: object) -> bool:
    """A study plan that plan_status can use: no plan, or a start date in the form 2026-11-30 and a positive number of hours."""
    if not plan:
        return True
    if not isinstance(plan, dict):
        return False
    try:
        if plan.get("start"):
            date.fromisoformat(str(plan["start"]))
        return float(plan.get("hours_per_week") or 10) > 0
    except (TypeError, ValueError):
        return False


def plan_status(progress: dict, tracks: list[dict], today: date) -> dict | None:
    """Where you should be in the plan today, and how far ahead or behind you are.

    Each track has a week range (<!-- weeks: 2-7 --> in _track.md), set for about 10 hours per week.
    Its lessons are spread evenly over those weeks. With more or fewer hours, the plan runs faster or slower."""
    plan = progress.get("plan") or {}
    if not isinstance(plan, dict) or not plan.get("start") or not valid_plan(plan):
        return None  # a damaged plan is "no plan": the dashboard then shows the form to set it again
    start = date.fromisoformat(str(plan["start"]))
    hours = float(plan.get("hours_per_week") or 10)
    pace = hours / 10
    days = max(0, (today - start).days)
    plan_week = days / 7 * pace + 1  # the "plan week" you reach at your pace
    expected = 0.0
    should_be_in = None
    for track in tracks:
        if not track.get("weeks"):
            continue
        first, last = track["weeks"]
        n = len(track["lessons"])
        if plan_week >= last + 1:
            expected += n
        elif plan_week >= first:
            expected += n * (plan_week - first) / (last - first + 1)
            should_be_in = should_be_in or track["title"]
    done = sum(1 for t in tracks for lesson in t["lessons"] if (progress.get("lessons") or {}).get(lesson["id"]))
    final_week = max((t["weeks"][1] for t in tracks if t.get("weeks")), default=24)
    return {
        "start": plan["start"],
        "hours_per_week": hours,
        "week": days // 7 + 1,
        "total_weeks": round(final_week / pace),
        "expected_lessons": round(expected),
        "done_lessons": done,
        "difference": done - round(expected),  # positive = ahead of plan
        "should_be_in": should_be_in,
    }


def due_items(progress: dict, today: date) -> list[str]:
    """The IDs of the spaced-repetition items due today or earlier, the longest overdue first.
    An item with no due date is never due."""
    srs = progress.get("srs") or {}
    due = {k: v["due"] for k, v in srs.items() if isinstance(v, dict) and isinstance(v.get("due"), str)}
    return sorted((k for k in due if due[k] <= today.isoformat()), key=lambda k: due[k])


# ---------- the daily session: scheduled cards and the daily cap ----------

DAILY_CONCEPTS = 30  # due flashcards and quiz questions per day
DAILY_DRILLS = 2  # due coding exercises per day (each can take 20 minutes)


def done_date(value: object) -> date | None:
    """The day a lesson was completed, from its saved value (an ISO date or date-time).
    The page saves the time in UTC ("...Z"): that is changed to the date on this computer's
    calendar, so a lesson done in the evening in America counts for that day, not the next."""
    text = str(value)
    if len(text) > 10:
        try:
            when = datetime.fromisoformat(text.replace("Z", "+00:00"))
            return when.astimezone().date() if when.tzinfo else when.date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def schedule_cards(progress: dict, card_ids_by_lesson: dict[str, list[str]], today: date) -> bool:
    """Put every flashcard of a completed lesson into spaced repetition. Before this, a card you
    did not rate in the lesson never came back. A new card is due the day after the lesson was
    completed (today, if that day is past). Returns True if something was added."""
    srs = progress["srs"]
    added = False
    for lesson_id, done in (progress.get("lessons") or {}).items():
        if not done:
            continue
        completed = done_date(done)
        due = completed + timedelta(days=1) if completed else today
        for key in card_ids_by_lesson.get(lesson_id, []):
            if key not in srs:
                srs[key] = {"reps": 0, "interval": 0, "ease": 2.5, "due": max(due, today).isoformat(), "last": ""}
                added = True
    return added


def reviewed_today(progress: dict, today: date) -> tuple[int, int]:
    """(concepts, exercises) reviewed today, to count against the daily cap. An item that got its
    first result today (state "first", see review()) is new work, not a review: Today must not say
    "Done: 3 drills" after three exercises in a lesson, and they must not use up the cap."""
    done = [
        k
        for k, v in (progress.get("srs") or {}).items()
        if isinstance(v, dict) and v.get("last") == today.isoformat() and not v.get("first")
    ]
    concepts = sum(1 for k in done if is_concept(k))
    return concepts, len(done) - concepts


def daily_queue(progress: dict, today: date) -> dict:
    """Today's review work, most overdue first, cut to the daily cap. `waiting` items stay due:
    they come tomorrow, so a missed week does not become one very long day."""
    due = due_items(progress, today)
    concepts = [k for k in due if is_concept(k)]
    drills = [k for k in due if not is_concept(k)]
    done_concepts, done_drills = reviewed_today(progress, today)
    room_c = max(0, DAILY_CONCEPTS - done_concepts)
    room_d = max(0, DAILY_DRILLS - done_drills)
    return {
        "concepts": concepts[:room_c],
        "drills": drills[:room_d],
        "waiting_concepts": max(0, len(concepts) - room_c),
        "waiting_drills": max(0, len(drills) - room_d),
        "done_concepts": done_concepts,
        "done_drills": done_drills,
        "cap_concepts": DAILY_CONCEPTS,
        "cap_drills": DAILY_DRILLS,
    }
