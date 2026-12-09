"""FDE Trainer web server.

Run:  python -m uvicorn server.app:app --port 8765
Then open http://127.0.0.1:8765
"""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import re
import secrets
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from server import clicky, config, llm, ollama, scenarios, settings, slots, usage, voice
from server import progress as progress_mod
from server.content import Content
from server.generate import generate_exercise, validate_exercise
from server.search import LessonSearch
from server.stats import SKILL_NAMES, compute_stats, mock_gaps, review_items, weak_topics
from server.tutor import MODES, stream_reply

mimetypes.add_type("application/wasm", ".wasm")  # Pyodide loads faster with the right type

ROOT = config.ROOT
CONTENT = Content(config.CONTENT_DIR)
SEARCH = LessonSearch(CONTENT)
# The data files of the active save slot (server/slots.py). use_slot() changes these names.
BASE_PROFILE_FILE = config.PROFILE_FILE  # the learner profile of slot 1
ACTIVE_SLOT = 1
DATA_DIR = config.DATA_DIR
PROGRESS_FILE = DATA_DIR / "progress.json"
CHATS_FILE = DATA_DIR / "chats.json"
GENERATED_FILE = DATA_DIR / "generated.json"
MOCKS_FILE = DATA_DIR / "mocks.json"
_lock = threading.Lock()


def use_slot(slot: int) -> None:
    """Point every data file (and the learner profile) at one save slot. The caller holds _lock,
    or the server is starting."""
    global ACTIVE_SLOT, DATA_DIR, PROGRESS_FILE, CHATS_FILE, GENERATED_FILE, MOCKS_FILE
    ACTIVE_SLOT = slot
    DATA_DIR = slots.data_dir(slot)
    PROGRESS_FILE = DATA_DIR / "progress.json"
    CHATS_FILE = DATA_DIR / "chats.json"
    GENERATED_FILE = DATA_DIR / "generated.json"
    MOCKS_FILE = DATA_DIR / "mocks.json"
    config.PROFILE_FILE = slots.profile_file(slot, BASE_PROFILE_FILE)


use_slot(slots.read_index()["active"])

app = FastAPI(title="FDE Trainer")


@app.middleware("http")
async def require_token(request: Request, call_next):
    """Every /api call (except /api/health) must carry the token the page got at load time.
    Another web site in the same browser cannot read the page, so it cannot get the token."""
    path = request.url.path
    if path.startswith("/api/") and path != "/api/health" and request.headers.get("x-fde-token") != config.API_TOKEN:
        return JSONResponse({"detail": "Missing or wrong app token. Reload the page."}, status_code=403)
    return await call_next(request)


# Addresses that work in any slot: the slot picker itself, and calls that use no slot data.
SLOT_FREE = ("/api/health", "/api/slots")


@app.middleware("http")
async def require_same_slot(request: Request, call_next):
    """The page says which slot it shows (X-FDE-Slot). When another tab switched to another slot,
    this page must not save its data into that slot: refuse with 409 until the page is reloaded."""
    path = request.url.path
    sent = request.headers.get("x-fde-slot")
    if sent is not None and path.startswith("/api/") and not path.startswith(SLOT_FREE) and sent != str(ACTIVE_SLOT):
        return JSONResponse(
            {"detail": "Another tab changed the profile. Reload the page (F5); nothing was saved."}, status_code=409
        )
    return await call_next(request)


def _inline_script_hashes() -> str:
    """CSP sources for the inline scripts of index.html (the theme script), so no other inline script runs."""
    html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    found = re.findall(r"<script>(.*?)</script>", html, re.S)
    return " ".join(f"'sha256-{base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()}'" for code in found)


# The page: scripts only from this app (plus the theme script by its hash). Pictures, sounds and data
# only from this app, never from the internet: text from an AI or an imported file cannot make the
# browser call another site. frame-ancestors: no other site can show the app in a frame (clickjacking).
PAGE_CSP = (
    f"script-src 'self' {_inline_script_hashes()}; "
    "img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; "
    "connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
# The workers that run exercise code (the learner's, the lesson's, an AI-written or imported one).
# A worker has its own policy: without this one, code in it could send data to any site on the internet.
WORKER_CSP = "default-src 'self'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'; worker-src 'none'"
WORKER_SCRIPTS = ("/static/pyworker.js", "/static/jsworker.js", "/static/sqlworker.js")


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """App files: the browser must check for a newer version each time (cheap 304 if unchanged).
    Bundled libraries never change, so they may be cached for a day."""
    response = await call_next(request)
    path = request.url.path
    if path == "/":
        response.headers["Content-Security-Policy"] = PAGE_CSP
        response.headers["X-Frame-Options"] = "DENY"  # older browsers that do not know frame-ancestors
    elif path in WORKER_SCRIPTS:
        response.headers["Content-Security-Policy"] = WORKER_CSP
    if path.startswith("/static/vendor/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif path == "/" or path.startswith("/static/") or path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Added last, so it runs first: refuse requests whose Host is not this computer (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


@app.get("/api/health")
def health() -> dict:
    """Tells a caller that the server is up. The only /api address that needs no token (see require_token)."""
    return {"ok": True}


@app.get("/api/usage")
def get_usage() -> dict:
    """What the AI calls cost this month (server/usage.py), plus which AI backend each feature uses under "ai"."""
    return {**usage.this_month(), "ai": llm.status()}


# ---------- settings you can change in the app (server/settings.py) ----------


class SettingsChange(BaseModel):
    """Body of POST /api/settings. changes: setting name to new value. profile: the new profile text; None = keep it."""

    changes: dict[str, str | int | float] = {}
    profile: str | None = None


@app.get("/api/settings")
def get_settings() -> dict:
    """Everything the Settings page and the Get started guide show. It contains no secret values."""
    return settings.read()


@app.post("/api/settings")
def save_settings(req: SettingsChange) -> dict:
    """Saved to .env and used at once. Returns the new settings, or what was wrong (and then saves nothing)."""
    with _lock:
        problems = settings.save(req.changes) if req.changes else {}
        if not problems and req.profile is not None:
            settings.save_profile(req.profile)
    return {"problems": problems, **settings.read()}


# ---------- content ----------


@app.get("/api/curriculum")
def curriculum() -> dict:
    """The list of tracks and lessons for the menu, the tutor modes, and whether the tutor can be used.
    tutor_help is the sentence to show when it cannot (empty when it can)."""
    CONTENT.reload()  # pick up edits to the Markdown files without a restart
    ai = llm.status()
    problem = ai["features"]["tutor"]["problem"]
    return {
        "tracks": CONTENT.curriculum(),
        "tutor_ready": problem is None,
        "tutor_help": problem or "",
        "ai": ai,
        "modes": list(MODES),
    }


@app.get("/api/search")
def search(q: str = "") -> dict:
    """Lessons that match the words in q, best first (the Ctrl+K search box)."""
    return {"results": SEARCH.search(q[:200])}


@app.get("/api/lesson/{lesson_id:path}")
def lesson(lesson_id: str) -> dict:
    """One lesson with its blocks, for the lesson page. The ID may contain "/". 404 if there is no such lesson."""
    data = CONTENT.lesson(lesson_id)
    if data is None:
        raise HTTPException(404, "Lesson not found")
    return data


# ---------- progress (stored in data/progress.json, not in git) ----------

EMPTY_PROGRESS = progress_mod.EMPTY_PROGRESS
merge_progress = progress_mod.merge  # kept as a name for the tests


def read_json(path: Path, default):
    """Load a data file. Returns default if the file is missing or damaged; a damaged file is set
    aside first as <name>.damaged-<date>-<time>.json (config.load_json)."""
    return config.load_json(path, default)


def read_mocks() -> dict:
    """All saved mock interviews: {id: mock}. An entry that is not in the right form is left out,
    so one bad entry cannot break every page that reads the mocks."""
    return {
        key: mock
        for key, mock in read_json(MOCKS_FILE, {}).items()
        if isinstance(mock, dict) and isinstance(mock.get("started"), str) and isinstance(mock.get("messages"), list)
    }


def write_json(path: Path, data: object) -> None:
    """Save a data file: write a temporary file next to it, then put that in its place."""
    config.write_text_atomic(path, json.dumps(data, indent=2))  # a crash never leaves half a file


def save_progress(data: dict) -> None:
    """Save progress and add 1 to its revision number ("rev", changed in place).
    The merge uses rev to see that a browser copy is older than the file (progress.merge_is_safe)."""
    data["rev"] = int(data.get("rev") or 0) + 1
    write_json(PROGRESS_FILE, data)


def read_progress() -> dict:
    """Load progress, fill in new sections, and migrate old block IDs (saved back once)."""
    data = progress_mod.normalise(read_json(PROGRESS_FILE, {}))
    data, changed = progress_mod.migrate(data, CONTENT.legacy_map())
    # Every flashcard of a completed lesson is scheduled, also the ones the learner did not rate.
    changed |= progress_mod.schedule_cards(data, CONTENT.card_ids(), date.today())
    changed |= progress_mod.ensure_row_ids(data)
    if changed:
        save_progress(data)
    return data


class ProgressUpdate(BaseModel):
    """Body of POST /api/progress: one change. A keyed section needs key; value None removes that key.
    A whole-value section ignores key; value None puts back the empty value.
    applications with a key changes one row: key is the row's id, value the row, or None to delete it."""

    section: str  # keyed: lessons exercises quizzes written checklists; whole value: last_lesson plan placement applications
    key: str | None = None
    value: object = None


@app.get("/api/progress")
def get_progress() -> dict:
    """All saved progress of the learner, for the page to show at start-up."""
    with _lock:
        return read_progress()


def _count_activity(data: dict) -> None:
    """Add 1 to today's count of saved results and reviews (changes data in place; the caller saves)."""
    today = date.today().isoformat()
    data["activity"][today] = data["activity"].get(today, 0) + 1


KEYED_SECTIONS = {"lessons", "exercises", "quizzes", "written", "checklists"}
WHOLE_SECTIONS = {"last_lesson", "plan", "placement", "applications"}


@app.post("/api/progress")
def update_progress(update: ProgressUpdate) -> dict:
    """Save one change to progress (a lesson done, a quiz answer, the plan...). Returns all progress.
    400 for an unknown section, or for a plan, placement or applications value of the wrong type.
    Only a new or changed keyed entry counts as activity; a removal does not."""
    if update.section not in KEYED_SECTIONS | WHOLE_SECTIONS:
        raise HTTPException(400, "Unknown section")
    if update.section in ("plan", "placement") and not isinstance(update.value, (dict, type(None))):
        raise HTTPException(400, f"{update.section} must be an object")
    # The job tracker saves one row (key = the row's id). Two tabs then change different rows of the
    # same list; with a whole-list save the second tab removed the row the first tab had added.
    one_row = update.section == "applications" and bool(update.key)
    if one_row and not isinstance(update.value, (dict, type(None))):
        raise HTTPException(400, "an application must be an object")
    if update.section == "applications" and not one_row and not isinstance(update.value, list):
        raise HTTPException(400, "applications must be a list")
    with _lock:
        data = read_progress()
        if one_row:
            rows = data["applications"]
            at = next((i for i, row in enumerate(rows) if row.get("id") == update.key), None)
            if isinstance(update.value, dict):
                row = {**update.value, "id": update.key}
                if at is None:
                    rows.append(row)
                else:
                    rows[at] = row
            elif at is not None:  # value None: delete the row (already gone is not an error)
                rows.pop(at)
        elif update.section in WHOLE_SECTIONS:
            data[update.section] = update.value if update.value is not None else progress_mod.EMPTY_PROGRESS[update.section]
        elif update.key:
            if update.value is None:
                data[update.section].pop(update.key, None)
            else:
                data[update.section][update.key] = update.value
                _count_activity(data)
        save_progress(data)
        return data


class ProgressMerge(BaseModel):
    """Body of POST /api/progress/merge: the browser's own copy of the progress."""

    progress: dict


@app.post("/api/progress/merge")
def merge_local_progress(body: ProgressMerge) -> dict:
    """The browser sends its localStorage copy on start-up; the result is saved and returned."""
    with _lock:
        local, _ = progress_mod.migrate(progress_mod.normalise(body.progress), CONTENT.legacy_map())
        server = read_progress()
        if not progress_mod.merge_is_safe(server, local):
            return server  # the browser copy is older than the file: it has nothing newer to add
        merged = progress_mod.merge(server, local)
        save_progress(merged)
        return merged


# ---------- spaced repetition and study time ----------


class SrsReview(BaseModel):
    """Body of POST /api/srs: how well the learner did on one review item."""

    item_id: str
    quality: int  # 5 easy, 4 good, 3 hard, 0-2 failed


@app.post("/api/srs")
def srs_review(body: SrsReview) -> dict:
    """Record one review and set the item's next due date (SM-2, progress.review). Returns all progress.
    A first review of an item starts its schedule. Counts as activity for today."""
    with _lock:
        data = read_progress()
        data["srs"][body.item_id] = progress_mod.review(data["srs"].get(body.item_id), body.quality, date.today())
        _count_activity(data)
        save_progress(data)
        return data


def live_srs(data: dict) -> dict:
    """Progress with srs limited to items that still exist. Not saved: the file keeps everything."""
    known = CONTENT.srs_ids() | {e["id"] for items in read_generated().values() for e in items}
    return {**data, "srs": {k: v for k, v in data["srs"].items() if k in known}}


@app.get("/api/srs/due")
def srs_due() -> dict:
    """IDs of the items to review today or earlier, the longest overdue first. Items that no longer exist are left out."""
    with _lock:
        data = live_srs(read_progress())
    return {"items": progress_mod.due_items(data, date.today())}


class TimeReport(BaseModel):
    """Body of POST /api/time: seconds studied since the last report, and on which lesson (None = no lesson open)."""

    lesson_id: str | None = None
    seconds: int


@app.post("/api/time")
def report_time(body: TimeReport) -> dict:
    """The page reports study time at intervals. Returns today's total in seconds and all the totals
    ("time": per day and per lesson), so the page can show them without loading the progress again.
    One report adds at most 5 minutes (progress.add_time)."""
    with _lock:
        data = progress_mod.add_time(read_progress(), body.lesson_id, body.seconds, date.today())
        save_progress(data)
    return {"today": data["time"]["days"].get(date.today().isoformat(), 0), "time": data["time"]}


# ---------- stats, streak and review queue ----------


@app.get("/api/stats")
def stats() -> dict:
    """Numbers for the progress page (server/stats.py), computed from the current lessons and the saved progress."""
    CONTENT.reload()
    with _lock:
        data = read_progress()
        mocks = list(read_mocks().values())
    # set_aside: damaged data files that the app renamed and that are still in the data folder (also
    # from before a restart). The dashboard says so until the learner clicks OK.
    set_aside = sorted({*config.DAMAGED, *(p.name for p in DATA_DIR.glob("*.damaged-*.json"))})
    return {**compute_stats(live_srs(data), CONTENT, date.today(), mocks), "set_aside": set_aside}


@app.get("/api/today")
def today_session() -> dict:
    """One page for the daily session: due reviews first (cut to the daily cap), then the next
    lesson, then the weekly customer practice, then the open gaps from mock interviews."""
    CONTENT.reload()
    today = date.today()
    with _lock:
        data = live_srs(read_progress())
        mocks = list(read_mocks().values())
    queue = progress_mod.daily_queue(data, today)
    wanted = set(queue["concepts"])
    items = review_items({**data, "srs": {k: v for k, v in data["srs"].items() if k in wanted}}, CONTENT, today)
    order = {key: i for i, key in enumerate(queue["concepts"])}
    concepts = sorted(
        [{"type": "card", **c} for c in items["due_cards"]] + [{"type": "quiz", **q} for q in items["due_quizzes"]],
        key=lambda item: order.get(item["key"], 0),
    )
    done = data.get("lessons") or {}
    week_ago = today - timedelta(days=6)
    weekly = None
    for track in CONTENT.tracks:
        if not track.weekly:
            continue
        dates = [progress_mod.done_date(done[lesson.id]) for lesson in track.lessons if done.get(lesson.id)]
        recent = any(d is not None and d >= week_ago for d in dates)
        nxt = next((lesson for lesson in track.lessons if not done.get(lesson.id)), None)
        if nxt:
            weekly = {**nxt.summary(), "track_title": track.title, "done_this_week": recent}
        break
    return {
        "queue": {k: v for k, v in queue.items() if k != "concepts"},
        "concepts": concepts,
        "weekly": weekly,
        "gaps": mock_gaps(mocks, data),
        "weak": weak_topics(data, CONTENT),
        "seconds_today": ((data.get("time") or {}).get("days") or {}).get(today.isoformat(), 0),
    }


@app.get("/api/placement")
def placement() -> dict:
    """A short placement test: up to 4 quiz questions per skill, spread over that skill's tracks.
    The browser scores it and saves the result with section "placement"."""
    CONTENT.reload()
    questions: dict[str, list[dict]] = {}
    for track in CONTENT.tracks:
        if track.id.startswith("00-"):
            continue
        # One candidate per lesson: the first question of its first quiz that has questions.
        pool = []
        for lesson in track.lessons:
            for block in CONTENT.lesson_data(lesson.id)["blocks"]:
                if block["kind"] == "quiz" and block["questions"]:
                    q = block["questions"][0]
                    pool.append({"key": f"{block['id']}/0", "track_id": track.id, "track_title": track.title, **q})
                    break
        # At most 2 per track: the first, and one from about the middle of the track.
        step = max(1, len(pool) // 2)
        questions.setdefault(track.skill, []).extend(pool[::step][:2])
    return {
        "skills": [
            {"skill": skill, "name": SKILL_NAMES.get(skill, skill.title()), "questions": qs[:4]}
            for skill, qs in questions.items()
            if qs
        ]
    }


@app.get("/api/review")
def review() -> dict:
    """The review queue: what needs another look (stats.review_items)."""
    CONTENT.reload()
    with _lock:
        data = read_progress()
        mocks = list(read_mocks().values())
    return {**review_items(live_srs(data), CONTENT, date.today()), "gaps": mock_gaps(mocks, data)}


# ---------- saved tutor chats (data/chats.json) ----------

MAX_CHAT_MESSAGES = 200


def read_chats() -> dict:
    """All saved chats: {key: list of messages}. A chat that is not a list of messages is left out."""
    return {
        key: [m for m in messages if isinstance(m, dict)]
        for key, messages in read_json(CHATS_FILE, {}).items()
        if isinstance(messages, list)
    }


def clean_messages(messages: list) -> list[dict]:
    """Only user and assistant messages, only their role and text, the last MAX_CHAT_MESSAGES.
    Used for every chat and mock that is saved, also the ones that come from an imported file."""
    return [
        {"role": m["role"], "content": str(m.get("content", ""))}
        for m in messages
        if isinstance(m, dict) and m.get("role") in ("user", "assistant")
    ][-MAX_CHAT_MESSAGES:]


MOCK_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")


class ChatSave(BaseModel):
    """Body of PUT /api/chats/{key}: the full chat, each message a {"role", "content"} object."""

    messages: list[dict]


@app.get("/api/chats/{key:path}")
def get_chat(key: str) -> dict:
    """The saved tutor chat for one key (the page chooses the key). An empty list if there is none."""
    with _lock:
        return {"messages": read_chats().get(key, [])}


@app.put("/api/chats/{key:path}")
def save_chat(key: str, body: ChatSave) -> dict:
    """Replace the saved chat for one key. An empty list deletes the chat. Returns how many messages were saved.
    Keeps only user and assistant messages, only their role and text, and only the last MAX_CHAT_MESSAGES.
    400 if the key is longer than 200 characters."""
    if len(key) > 200:
        raise HTTPException(400, "Key too long")
    clean = clean_messages(body.messages)
    with _lock:
        chats = read_chats()
        if clean:
            chats[key] = clean
        else:
            chats.pop(key, None)
        write_json(CHATS_FILE, chats)
    return {"saved": len(clean)}


# ---------- AI-generated practice exercises (data/generated.json) ----------


class GenerateRequest(BaseModel):
    """Body of POST /api/generate. lesson_id None = a general exercise. level: difficulty compared with the lesson.
    feedback: what the learner said about an earlier attempt, if any."""

    lesson_id: str | None = None
    level: str = "same"
    feedback: str | None = None


def read_generated() -> dict:
    """All saved AI-written exercises: {lesson ID: list of exercises}. An exercise with no ID is left out."""
    return {
        lesson_id: [e for e in items if isinstance(e, dict) and isinstance(e.get("id"), str)]
        for lesson_id, items in read_json(GENERATED_FILE, {}).items()
        if isinstance(items, list)
    }


@app.post("/api/generate")
def generate(req: GenerateRequest) -> dict:
    """Ask the AI for a new practice exercise. Returns {"exercise": {...}} or {"error": "..."}; nothing is saved here.
    The AI gets the titles of the lesson's exercises and of the ones saved before, so it does not repeat them."""
    lesson_data = CONTENT.lesson(req.lesson_id) if req.lesson_id else None
    with _lock:
        avoid = [e["title"] for e in read_generated().get(req.lesson_id or "general", [])]
    if lesson_data:
        avoid += [b["title"] for b in lesson_data["blocks"] if b["kind"] == "exercise"]
    return generate_exercise(lesson_data, req.level, avoid, req.feedback)


class SaveGenerated(BaseModel):
    """Body of POST /api/generated: an exercise from /api/generate that the browser has checked."""

    lesson_id: str
    exercise: dict
    verified: bool = False  # the browser ran the solution (passes) and the starter (fails) in Pyodide


@app.post("/api/generated")
def save_generated(body: SaveGenerated) -> dict:
    """Keep a generated exercise with its lesson. Returns the saved exercise, with its new ID.
    400 if the browser did not check it, or if a part is missing or wrong (generate.validate_exercise)."""
    # AI-written code is never run on this computer's Python: it runs only in the browser sandbox.
    # So the server needs the browser's confirmation that both checks passed.
    if not body.verified:
        raise HTTPException(400, "Check the exercise in the browser first (solution must pass, starter must fail).")
    problems = validate_exercise(body.exercise)
    if problems:
        raise HTTPException(400, "; ".join(problems))
    with _lock:
        data = read_generated()
        items = data.setdefault(body.lesson_id, [])
        used = {e["id"] for e in items}
        n = secrets.token_hex(4)  # random, so a deleted exercise's ID (and its progress) is never reused
        while f"{body.lesson_id}#gen-{n}" in used:
            n = secrets.token_hex(4)
        item = {
            "id": f"{body.lesson_id}#gen-{n}",
            "kind": "exercise",
            "generated": True,
            "verified": True,
            **{k: str(body.exercise.get(k, "")) for k in ("title", "prompt", "starter", "tests", "solution", "hint")},
        }
        items.append(item)
        write_json(GENERATED_FILE, data)
    return item


@app.get("/api/generated")
def list_generated(lesson_id: str | None = None) -> dict:
    """The saved generated exercises of one lesson, or of all lessons when lesson_id is not given."""
    with _lock:
        data = read_generated()
    if lesson_id is not None:
        return {"items": data.get(lesson_id, [])}
    return {"items": [e for items in data.values() for e in items]}


@app.delete("/api/generated")
def delete_generated(id: str) -> dict:
    """Delete one generated exercise (query parameter id). An unknown ID is not an error."""
    with _lock:
        data = read_generated()
        for lesson_id, items in data.items():
            data[lesson_id] = [e for e in items if e["id"] != id]
        write_json(GENERATED_FILE, data)
        progress = read_progress()
        removed_schedule = progress["srs"].pop(id, None)
        removed_result = progress["exercises"].pop(id, None)
        if removed_schedule is not None or removed_result is not None:
            save_progress(progress)  # its review schedule and result go with it
    return {"deleted": id}


# ---------- mock interview history (data/mocks.json) ----------

# Longer phrases come first, so "lean no hire" is not read as "no hire" or "hire".
VERDICT_RE = re.compile(r"\b(strong hire|lean hire|lean no hire|lean no|no hire|hire)\b", re.I)
VERDICT_YES_NO_RE = re.compile(r"\bverdict\s*[:\-]\s*\**\s*(yes|no)\b", re.I)


def verdict_of(messages: list[dict]) -> str | None:
    """The last hiring verdict the interviewer gave, if any.
    A clear phrase ("Verdict: lean hire", "no hire", "Verdict: yes") counts anywhere. The single word
    "hire" counts only in a reply after the candidate asked for feedback: before that it can be part of
    a question ("Why should we hire you?"), and that is not a verdict."""
    asked = max(
        (i for i, m in enumerate(messages) if m.get("role") == "user" and "FEEDBACK" in str(m.get("content", ""))), default=None
    )
    for i in range(len(messages) - 1, -1, -1):
        m = messages[i]
        if m.get("role") == "assistant":
            text = str(m.get("content", ""))
            line = scenarios.VERDICT_LINE_RE.findall(text)  # the fixed format: "Verdict: lean hire"
            if line:
                return line[-1].lower()
            found = VERDICT_RE.findall(text)
            if asked is None or i < asked:
                found = [f for f in found if f.lower() != "hire"]
            if found:
                return found[-1].lower()  # the final verdict, not a "to reach a hire..." earlier on
            short = VERDICT_YES_NO_RE.findall(text)
            if short:
                return "hire" if short[-1].lower() == "yes" else "no hire"
    return None


class MockSave(BaseModel):
    """Body of PUT /api/mocks/{mock_id}: the interview so far. started is the start time; the list is sorted by it."""

    mode: str
    started: str
    messages: list[dict]
    scenario_id: str | None = None


@app.get("/api/mocks/scenario")
def mock_scenario(mode: str) -> dict:
    """The scenario for the next mock of this type: the one you did least recently.
    Only its id, title and level go to the page; the hidden facts and the rubric stay on the server."""
    with _lock:
        mocks = list(read_mocks().values())
    scenario = scenarios.pick(mode, mocks)
    if scenario is None:
        return {"scenario": None}
    return {"scenario": {k: scenario.get(k) for k in ("id", "title", "level")}, "total": len(scenarios.load().get(mode, []))}


@app.put("/api/mocks/{mock_id}")
def save_mock(mock_id: str, body: MockSave) -> dict:
    """Save or replace one mock interview. Returns its ID and the verdict found in it (None if there is none yet).
    Keeps only user and assistant messages, and only the last 200.
    400 if the ID is not 1 to 64 letters, digits, "_" or "-"."""
    if not MOCK_ID_RE.fullmatch(mock_id):
        raise HTTPException(400, "Bad mock id")
    messages = clean_messages(body.messages)
    with _lock:
        mocks = read_mocks()
        mocks[mock_id] = {
            "id": mock_id,
            "mode": body.mode,
            "started": body.started,
            "messages": messages,
            "verdict": verdict_of(messages),
            "scenario_id": body.scenario_id if scenarios.get(body.mode, body.scenario_id) else None,
            "gaps": scenarios.gaps_of(messages),
        }
        write_json(MOCKS_FILE, mocks)
    return {"saved": mock_id, "verdict": mocks[mock_id]["verdict"]}


@app.get("/api/mocks")
def list_mocks() -> dict:
    """The mock interview history, newest first. Each item has "turns" (the number of messages), not the messages."""
    with _lock:
        mocks = read_mocks()
    items = [{k: v for k, v in m.items() if k != "messages"} | {"turns": len(m["messages"])} for m in mocks.values()]
    return {"items": sorted(items, key=lambda m: m["started"], reverse=True)}


@app.get("/api/mocks/{mock_id}")
def get_mock(mock_id: str) -> dict:
    """One saved mock interview with all its messages. 404 if there is no such interview."""
    with _lock:
        mock = read_mocks().get(mock_id)
    if mock is None:
        raise HTTPException(404, "Mock not found")
    return mock


# ---------- save slots: three separate profiles (server/slots.py) ----------


def slots_status() -> dict:
    """The active slot and, for each slot, its name, lessons done, last study day and whether it is empty."""
    index = slots.read_index()
    return {
        "active": ACTIVE_SLOT,
        "slots": [
            {"id": n, "name": index["names"][str(n)] or f"Profile {n}", **slots.summary(n, BASE_PROFILE_FILE)}
            for n in slots.SLOTS
        ],
    }


class SlotChange(BaseModel):
    """Body of the slot calls: the slot number, and for a rename the new name."""

    slot: int
    name: str | None = None


def _check_slot(slot: int) -> None:
    if slot not in slots.SLOTS:
        raise HTTPException(400, f"There is no profile {slot}. Use 1, 2 or 3.")


@app.get("/api/slots")
def get_slots() -> dict:
    """The slot picker on the Settings page and the name in the top bar."""
    with _lock:
        return slots_status()


@app.post("/api/slots/switch")
def switch_slot(body: SlotChange) -> dict:
    """Use another slot from now on. The page reloads after this, so that it reads the new slot's data."""
    _check_slot(body.slot)
    with _lock:
        index = slots.read_index()
        index["active"] = body.slot
        slots.write_index(index)
        use_slot(body.slot)
        return slots_status()


@app.post("/api/slots/rename")
def rename_slot(body: SlotChange) -> dict:
    """Give a slot a name (empty = "Profile <n>")."""
    _check_slot(body.slot)
    with _lock:
        index = slots.read_index()
        index["names"][str(body.slot)] = slots.clean_name(body.name)
        slots.write_index(index)
        return slots_status()


@app.post("/api/slots/clear")
def clear_slot(body: SlotChange) -> dict:
    """Empty a slot that is not in use. Its files are moved to data/cleared/, not deleted."""
    _check_slot(body.slot)
    with _lock:
        if body.slot == ACTIVE_SLOT:
            raise HTTPException(400, "This profile is in use. Switch to another profile first, then clear this one.")
        moved = slots.clear(body.slot, BASE_PROFILE_FILE)
        index = slots.read_index()
        index["names"][str(body.slot)] = ""
        slots.write_index(index)
        return {**slots_status(), "moved_to": moved}


# ---------- export / import all your data as one JSON file ----------


@app.get("/api/export")
def export_all() -> dict:
    """All the learner's data in one object, for the page to save as a backup file: progress, chats,
    generated exercises and mock interviews. /api/import reads this format. Settings and .env are not in it."""
    with _lock:
        return {
            "app": "fde-trainer",
            "version": 1,
            "exported": date.today().isoformat(),
            "slot": ACTIVE_SLOT,  # which profile this file comes from (import goes into the active one)
            "slot_name": slots.read_index()["names"][str(ACTIVE_SLOT)] or f"Profile {ACTIVE_SLOT}",
            "progress": read_progress(),
            "chats": read_chats(),
            "generated": read_generated(),
            "mocks": read_mocks(),
        }


class ImportBody(BaseModel):
    """Body of POST /api/import: the contents of a file made by /api/export."""

    data: dict


@app.post("/api/import")
def import_all(body: ImportBody) -> dict:
    """Merge an export into this app. Nothing here is overwritten; missing items are added."""
    data = body.data
    if data.get("app") != "fde-trainer":
        raise HTTPException(400, "This is not an FDE Trainer export file.")
    # Check the shape of every part BEFORE anything is merged: a damaged file must change nothing.
    for part in ("progress", "chats", "generated", "mocks"):
        if not isinstance(data.get(part) or {}, dict):
            raise HTTPException(400, f"This export file is damaged: its '{part}' part is not in the right form.")
    plan = (data.get("progress") or {}).get("plan")
    if plan is not None and not progress_mod.valid_plan(plan):
        raise HTTPException(400, "This export file is damaged: the study plan's start date is not a date.")
    added = {"chats": 0, "generated": 0, "mocks": 0}
    with _lock:
        local, _ = progress_mod.migrate(progress_mod.normalise(data.get("progress") or {}), CONTENT.legacy_map())
        save_progress(progress_mod.merge(read_progress(), local))
        chats = read_chats()
        for key, messages in (data.get("chats") or {}).items():
            clean = clean_messages(messages) if isinstance(messages, list) else []
            if key not in chats and len(key) <= 200 and clean:
                chats[key] = clean
                added["chats"] += 1
        write_json(CHATS_FILE, chats)
        # The file can come from anywhere: take only exercises that pass the same static checks as a new one.
        generated = read_generated()
        known = {e["id"] for items in generated.values() for e in items}
        for lesson_id, items in (data.get("generated") or {}).items():
            for e in items if isinstance(items, list) else []:
                # An id is needed (the page finds and deletes an exercise by it), and each id is taken once.
                if isinstance(e, dict) and isinstance(e.get("id"), str) and e["id"] not in known and not validate_exercise(e):
                    generated.setdefault(lesson_id, []).append(e)
                    known.add(e["id"])
                    added["generated"] += 1
        write_json(GENERATED_FILE, generated)
        mocks = read_mocks()
        for key, mock in (data.get("mocks") or {}).items():
            if (
                key not in mocks
                and MOCK_ID_RE.fullmatch(key)
                and isinstance(mock, dict)
                and isinstance(mock.get("started"), str)
                and isinstance(mock.get("messages"), list)
            ):
                # Rebuilt like a saved mock: the page opens a mock by its id, and the verdict and gaps
                # are worked out again here, not taken from the file.
                messages = clean_messages(mock["messages"])
                mode = str(mock.get("mode", ""))
                scenario_id = mock.get("scenario_id")
                mocks[key] = {
                    "id": key,
                    "mode": mode,
                    "started": mock["started"][:40],
                    "messages": messages,
                    "verdict": verdict_of(messages),
                    "scenario_id": scenario_id if isinstance(scenario_id, str) and scenarios.get(mode, scenario_id) else None,
                    "gaps": scenarios.gaps_of(messages),
                }
                added["mocks"] += 1
        write_json(MOCKS_FILE, mocks)
        merged = read_progress()
    return {"progress": merged, "added": added}


@app.post("/api/reset")
def reset_progress() -> dict:
    """Start again: progress only. A copy of the old file is kept as progress.backup.json; an older
    backup is renamed progress.backup-<date>-<time>.json first, so no reset loses a backup."""
    with _lock:
        old_rev = read_progress().get("rev", 0) if PROGRESS_FILE.exists() else 0
        if PROGRESS_FILE.exists():
            backup = PROGRESS_FILE.with_suffix(".backup.json")
            if backup.exists():  # a second reset must not destroy the backup of the first one
                stamp = time.strftime("%Y%m%d-%H%M%S")
                older = backup.with_name(f"progress.backup-{stamp}.json")
                n = 1
                while older.exists():
                    n += 1
                    older = backup.with_name(f"progress.backup-{stamp}-{n}.json")
                config.replace_file(backup, older)
            config.replace_file(PROGRESS_FILE, backup)
        data = progress_mod.empty()
        data["rev"] = old_rev  # save_progress adds 1: every browser copy from before the reset is now stale
        save_progress(data)
    return data


# ---------- AI tutor ----------


class TutorRequest(BaseModel):
    """Body of POST /api/tutor. mode: one of tutor.MODES. messages: the chat so far, the new question last.
    lesson_id and context: the lesson that is open and what the page adds about it (for example the learner's code)."""

    mode: str = "tutor"
    messages: list[dict]
    lesson_id: str | None = None
    context: str | None = None
    targets: list[dict] | None = None  # parts of the page the tutor may point at
    spoken: bool = False  # the question came by microphone: answer for the ear
    scenario_id: str | None = None  # a mock interview from the scenario bank (content/scenarios.json)


@app.post("/api/tutor")
def tutor(req: TutorRequest) -> StreamingResponse:
    """Ask the tutor. The answer comes back as plain text, piece by piece, so the page can show it while it is written."""
    lesson_data = CONTENT.lesson(req.lesson_id) if req.lesson_id else None
    return StreamingResponse(
        stream_reply(req.mode, req.messages, lesson_data, req.context, req.targets, req.spoken, req.scenario_id),
        media_type="text/plain; charset=utf-8",
    )


# ---------- voice: speech to text on this computer (server/voice.py) ----------


@app.get("/api/voice")
def voice_status() -> dict:
    """Can the page show the microphone? Gives ready, problem (what to do if not ready), the model name,
    and downloaded (False = the first use downloads the model)."""
    return voice.status()


@app.post("/api/voice/transcribe")
async def voice_transcribe(request: Request) -> dict:
    """Body: a WAV recording (16 kHz, one channel, 16-bit). Returns the words."""
    problem = voice.status()["problem"]
    if problem:
        raise HTTPException(503, problem)
    # Checked twice: the header lets us refuse before we read a large body, but a client can leave it out or lie.
    length = request.headers.get("content-length") or "0"
    if length.isdigit() and int(length) > voice.MAX_BYTES:  # a wrong header is caught by the size check below
        raise HTTPException(413, f"The recording is longer than {voice.MAX_SECONDS} seconds.")
    data = await request.body()
    if len(data) > voice.MAX_BYTES:
        raise HTTPException(413, f"The recording is longer than {voice.MAX_SECONDS} seconds.")
    try:
        text = await run_in_threadpool(voice.transcribe, data)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:  # the model could not be loaded or downloaded
        raise HTTPException(503, f"Speech to text failed: {str(exc)[:200]}") from exc
    return {"text": text}


# ---------- Clicky, the desktop buddy (server/clicky.py) ----------


class StudyNote(BaseModel):
    """Body of POST /api/clicky/study: the lesson that is open and what the page adds about it."""

    lesson_id: str | None = None
    context: str | None = None


@app.get("/api/clicky")
def clicky_status() -> dict:
    """The state of Clicky for the page (clicky.status). "problem" is None if Clicky can be started."""
    return clicky.status()


@app.post("/api/clicky/study")
def clicky_study(note: StudyNote) -> dict:
    """The page says what the learner is studying, so Clicky's questions can get it."""
    clicky.note_study(note.lesson_id, note.context)
    return {"ok": True}


@app.post("/api/clicky/start")
def clicky_start(request: Request) -> dict:
    """Start the Clicky program. "problem" is None, or a sentence that says why it did not start.
    Clicky gets the port of this request, so it calls back to the server the page is using."""
    return {"problem": clicky.start(request.url.port or config.port())}


@app.post("/api/clicky/stop")
def clicky_stop() -> dict:
    """Stop the Clicky that this run of the app started. Does nothing if this run started none."""
    clicky.stop()
    return {"problem": None}


@app.api_route("/clicky/api/{path:path}", methods=["GET", "POST"])
async def clicky_bridge(path: str, request: Request) -> StreamingResponse:
    """Clicky asks its local model through here (it takes this address as its Ollama address).
    No app token: Clicky is a program, not the page. A web page that tries this is refused,
    because a browser always sends an Origin header with such a request."""
    # Sec-Fetch-Site: browsers add it to every request, also the ones without Origin (an <img>, a no-cors fetch).
    if request.headers.get("origin") or request.headers.get("sec-fetch-site"):
        raise HTTPException(403, "This address is for the Clicky program on this computer.")
    data = await request.body()
    status, content_type, pieces = await run_in_threadpool(clicky.handle, path, request.method, data, CONTENT.lesson)
    return StreamingResponse(pieces, status_code=status, media_type=content_type)


def clicky_autostart() -> None:
    """At server start-up, in background threads so the server does not wait:
    - start Ollama if a feature uses the local model (so "Ollama is not running" is rare);
    - start Clicky if CLICKY_AUTOSTART is on and Clicky can be started (it starts Ollama first itself);
    - otherwise take the app's address out of Clicky's settings, left there by a run that was closed
      without stopping Clicky (see clicky.forget_settings)."""
    if config.clicky_autostart() and clicky.problem() is None:
        threading.Thread(target=clicky.start, args=(config.port(),), daemon=True).start()
        return
    if any(llm.backend_for(feature) == "local" for feature in llm.FEATURES) or config.local_model():
        threading.Thread(target=ollama.ensure_running, daemon=True).start()
    try:
        clicky.forget_settings()
    except OSError:
        pass


app.router.on_startup.append(clicky_autostart)


# ---------- static frontend ----------

app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> str:
    """The page itself. The app token is written into the HTML here, so only this page can call /api (see require_token).
    Only a page load gets it: exercise code in a worker could otherwise fetch("/") and read the token
    from the HTML. Browsers mark a page load with Sec-Fetch-Dest: document (no header = an old browser or a test)."""
    if request.headers.get("sec-fetch-dest", "document") != "document":
        raise HTTPException(403, "Open this address in the browser's address bar.")
    html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return html.replace("__API_TOKEN__", config.API_TOKEN).replace("__SLOT__", str(ACTIVE_SLOT))
