"""FDE Trainer web server.

Run:  python -m uvicorn server.app:app --port 8765
Then open http://127.0.0.1:8765
"""

from __future__ import annotations

import json
import mimetypes
import re
import secrets
import threading
from datetime import date, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from server import clicky, config, llm, scenarios, settings, usage, voice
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
DATA_DIR = config.DATA_DIR
PROGRESS_FILE = DATA_DIR / "progress.json"
CHATS_FILE = DATA_DIR / "chats.json"
GENERATED_FILE = DATA_DIR / "generated.json"
MOCKS_FILE = DATA_DIR / "mocks.json"
_lock = threading.Lock()

app = FastAPI(title="FDE Trainer")


@app.middleware("http")
async def require_token(request: Request, call_next):
    """Every /api call (except /api/health) must carry the token the page got at load time.
    Another web site in the same browser cannot read the page, so it cannot get the token."""
    path = request.url.path
    if path.startswith("/api/") and path != "/api/health" and request.headers.get("x-fde-token") != config.API_TOKEN:
        return JSONResponse({"detail": "Missing or wrong app token. Reload the page."}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def cache_headers(request: Request, call_next):
    """App files: the browser must check for a newer version each time (cheap 304 if unchanged).
    Bundled libraries never change, so they may be cached for a day."""
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/static/vendor/"):
        response.headers["Cache-Control"] = "public, max-age=86400"
    elif path == "/" or path.startswith("/static/") or path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# Added last, so it runs first: refuse requests whose Host is not this computer (DNS rebinding).
app.add_middleware(TrustedHostMiddleware, allowed_hosts=config.ALLOWED_HOSTS)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}


@app.get("/api/usage")
def get_usage() -> dict:
    return {**usage.this_month(), "ai": llm.status()}


# ---------- settings you can change in the app (server/settings.py) ----------


class SettingsChange(BaseModel):
    changes: dict[str, str | int | float] = {}
    profile: str | None = None


@app.get("/api/settings")
def get_settings() -> dict:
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
    data = CONTENT.lesson(lesson_id)
    if data is None:
        raise HTTPException(404, "Lesson not found")
    return data


# ---------- progress (stored in data/progress.json, not in git) ----------

EMPTY_PROGRESS = progress_mod.EMPTY_PROGRESS
merge_progress = progress_mod.merge  # kept as a name for the tests


def read_json(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        path.replace(path.with_suffix(".broken.json"))  # keep the bad file for inspection
        return default


def write_json(path: Path, data: object) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(path)  # atomic write: a crash never leaves half a file


def save_progress(data: dict) -> None:
    data["rev"] = int(data.get("rev") or 0) + 1
    write_json(PROGRESS_FILE, data)


def read_progress() -> dict:
    """Load progress, fill in new sections, and migrate old block IDs (saved back once)."""
    data = progress_mod.normalise(read_json(PROGRESS_FILE, {}))
    data, changed = progress_mod.migrate(data, CONTENT.legacy_map())
    # Every flashcard of a completed lesson is scheduled, also the ones the learner did not rate.
    changed |= progress_mod.schedule_cards(data, CONTENT.card_ids(), date.today())
    if changed:
        save_progress(data)
    return data


class ProgressUpdate(BaseModel):
    section: str  # keyed: lessons exercises quizzes written checklists; whole value: last_lesson plan placement applications
    key: str | None = None
    value: object = None


@app.get("/api/progress")
def get_progress() -> dict:
    with _lock:
        return read_progress()


def _count_activity(data: dict) -> None:
    today = date.today().isoformat()
    data["activity"][today] = data["activity"].get(today, 0) + 1


KEYED_SECTIONS = {"lessons", "exercises", "quizzes", "written", "checklists"}
WHOLE_SECTIONS = {"last_lesson", "plan", "placement", "applications"}


@app.post("/api/progress")
def update_progress(update: ProgressUpdate) -> dict:
    if update.section not in KEYED_SECTIONS | WHOLE_SECTIONS:
        raise HTTPException(400, "Unknown section")
    if update.section in ("plan", "placement") and not isinstance(update.value, (dict, type(None))):
        raise HTTPException(400, f"{update.section} must be an object")
    if update.section == "applications" and not isinstance(update.value, list):
        raise HTTPException(400, "applications must be a list")
    with _lock:
        data = read_progress()
        if update.section in WHOLE_SECTIONS:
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
    item_id: str
    quality: int  # 5 easy, 4 good, 3 hard, 0-2 failed


@app.post("/api/srs")
def srs_review(body: SrsReview) -> dict:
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
    with _lock:
        data = live_srs(read_progress())
    return {"items": progress_mod.due_items(data, date.today())}


class TimeReport(BaseModel):
    lesson_id: str | None = None
    seconds: int


@app.post("/api/time")
def report_time(body: TimeReport) -> dict:
    with _lock:
        data = progress_mod.add_time(read_progress(), body.lesson_id, body.seconds, date.today())
        save_progress(data)
    return {"today": data["time"]["days"].get(date.today().isoformat(), 0)}


# ---------- stats, streak and review queue ----------


@app.get("/api/stats")
def stats() -> dict:
    CONTENT.reload()
    with _lock:
        data = read_progress()
        mocks = list(read_json(MOCKS_FILE, {}).values())
    return compute_stats(live_srs(data), CONTENT, date.today(), mocks)


@app.get("/api/today")
def today_session() -> dict:
    """One page for the daily session: due reviews first (cut to the daily cap), then the next
    lesson, then the weekly customer practice, then the open gaps from mock interviews."""
    CONTENT.reload()
    today = date.today()
    with _lock:
        data = live_srs(read_progress())
        mocks = list(read_json(MOCKS_FILE, {}).values())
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
        pool = []
        for lesson in track.lessons:
            for block in CONTENT.lesson_data(lesson.id)["blocks"]:
                if block["kind"] == "quiz" and block["questions"]:
                    q = block["questions"][0]
                    pool.append({"key": f"{block['id']}/0", "track_id": track.id, "track_title": track.title, **q})
                    break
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
    CONTENT.reload()
    with _lock:
        data = read_progress()
        mocks = list(read_json(MOCKS_FILE, {}).values())
    return {**review_items(live_srs(data), CONTENT, date.today()), "gaps": mock_gaps(mocks, data)}


# ---------- saved tutor chats (data/chats.json) ----------

MAX_CHAT_MESSAGES = 200


def read_chats() -> dict:
    return read_json(CHATS_FILE, {})


class ChatSave(BaseModel):
    messages: list[dict]


@app.get("/api/chats/{key:path}")
def get_chat(key: str) -> dict:
    with _lock:
        return {"messages": read_chats().get(key, [])}


@app.put("/api/chats/{key:path}")
def save_chat(key: str, body: ChatSave) -> dict:
    if len(key) > 200:
        raise HTTPException(400, "Key too long")
    clean = [
        {"role": m["role"], "content": str(m.get("content", ""))} for m in body.messages if m.get("role") in ("user", "assistant")
    ][-MAX_CHAT_MESSAGES:]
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
    lesson_id: str | None = None
    level: str = "same"
    feedback: str | None = None


def read_generated() -> dict:
    return read_json(GENERATED_FILE, {})


@app.post("/api/generate")
def generate(req: GenerateRequest) -> dict:
    lesson_data = CONTENT.lesson(req.lesson_id) if req.lesson_id else None
    with _lock:
        avoid = [e["title"] for e in read_generated().get(req.lesson_id or "general", [])]
    if lesson_data:
        avoid += [b["title"] for b in lesson_data["blocks"] if b["kind"] == "exercise"]
    return generate_exercise(lesson_data, req.level, avoid, req.feedback)


class SaveGenerated(BaseModel):
    lesson_id: str
    exercise: dict
    verified: bool = False  # the browser ran the solution (passes) and the starter (fails) in Pyodide


@app.post("/api/generated")
def save_generated(body: SaveGenerated) -> dict:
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
    with _lock:
        data = read_generated()
    if lesson_id is not None:
        return {"items": data.get(lesson_id, [])}
    return {"items": [e for items in data.values() for e in items]}


@app.delete("/api/generated")
def delete_generated(id: str) -> dict:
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

VERDICT_RE = re.compile(r"\b(strong hire|lean hire|lean no hire|lean no|no hire|hire)\b", re.I)
VERDICT_YES_NO_RE = re.compile(r"\bverdict\s*[:\-]\s*\**\s*(yes|no)\b", re.I)


def verdict_of(messages: list[dict]) -> str | None:
    """The last hiring verdict the interviewer gave, if any."""
    for m in reversed(messages):
        if m.get("role") == "assistant":
            text = str(m.get("content", ""))
            line = scenarios.VERDICT_LINE_RE.findall(text)  # the fixed format: "Verdict: lean hire"
            if line:
                return line[-1].lower()
            found = VERDICT_RE.findall(text)
            if found:
                return found[-1].lower()  # the final verdict, not a "to reach a hire..." earlier on
            short = VERDICT_YES_NO_RE.findall(text)
            if short:
                return "hire" if short[-1].lower() == "yes" else "no hire"
    return None


class MockSave(BaseModel):
    mode: str
    started: str
    messages: list[dict]
    scenario_id: str | None = None


@app.get("/api/mocks/scenario")
def mock_scenario(mode: str) -> dict:
    """The scenario for the next mock of this type: the one you did least recently.
    Only its id, title and level go to the page; the hidden facts and the rubric stay on the server."""
    with _lock:
        mocks = list(read_json(MOCKS_FILE, {}).values())
    scenario = scenarios.pick(mode, mocks)
    if scenario is None:
        return {"scenario": None}
    return {"scenario": {k: scenario.get(k) for k in ("id", "title", "level")}, "total": len(scenarios.load().get(mode, []))}


@app.put("/api/mocks/{mock_id}")
def save_mock(mock_id: str, body: MockSave) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", mock_id):
        raise HTTPException(400, "Bad mock id")
    messages = [
        {"role": m["role"], "content": str(m.get("content", ""))} for m in body.messages if m.get("role") in ("user", "assistant")
    ][-200:]
    with _lock:
        mocks = read_json(MOCKS_FILE, {})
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
    with _lock:
        mocks = read_json(MOCKS_FILE, {})
    items = [{k: v for k, v in m.items() if k != "messages"} | {"turns": len(m["messages"])} for m in mocks.values()]
    return {"items": sorted(items, key=lambda m: m["started"], reverse=True)}


@app.get("/api/mocks/{mock_id}")
def get_mock(mock_id: str) -> dict:
    with _lock:
        mock = read_json(MOCKS_FILE, {}).get(mock_id)
    if mock is None:
        raise HTTPException(404, "Mock not found")
    return mock


# ---------- export / import all your data as one JSON file ----------


@app.get("/api/export")
def export_all() -> dict:
    with _lock:
        return {
            "app": "fde-trainer",
            "version": 1,
            "exported": date.today().isoformat(),
            "progress": read_progress(),
            "chats": read_json(CHATS_FILE, {}),
            "generated": read_json(GENERATED_FILE, {}),
            "mocks": read_json(MOCKS_FILE, {}),
        }


class ImportBody(BaseModel):
    data: dict


@app.post("/api/import")
def import_all(body: ImportBody) -> dict:
    """Merge an export into this app. Nothing here is overwritten; missing items are added."""
    data = body.data
    if data.get("app") != "fde-trainer":
        raise HTTPException(400, "This is not an FDE Trainer export file.")
    added = {"chats": 0, "generated": 0, "mocks": 0}
    with _lock:
        local, _ = progress_mod.migrate(progress_mod.normalise(data.get("progress") or {}), CONTENT.legacy_map())
        save_progress(progress_mod.merge(read_progress(), local))
        chats = read_json(CHATS_FILE, {})
        for key, messages in (data.get("chats") or {}).items():
            if key not in chats and isinstance(messages, list):
                chats[key] = messages
                added["chats"] += 1
        write_json(CHATS_FILE, chats)
        generated = read_json(GENERATED_FILE, {})
        known = {e["id"] for items in generated.values() for e in items}
        for lesson_id, items in (data.get("generated") or {}).items():
            for e in items if isinstance(items, list) else []:
                if isinstance(e, dict) and e.get("id") not in known and not validate_exercise(e):
                    generated.setdefault(lesson_id, []).append(e)
                    added["generated"] += 1
        write_json(GENERATED_FILE, generated)
        mocks = read_json(MOCKS_FILE, {})
        for key, mock in (data.get("mocks") or {}).items():
            if (
                key not in mocks
                and isinstance(mock, dict)
                and isinstance(mock.get("started"), str)
                and isinstance(mock.get("messages"), list)
            ):
                mocks[key] = mock
                added["mocks"] += 1
        write_json(MOCKS_FILE, mocks)
        merged = read_progress()
    return {"progress": merged, "added": added}


@app.post("/api/reset")
def reset_progress() -> dict:
    """Start again: progress only. A copy of the old file is kept as progress.backup.json."""
    with _lock:
        old_rev = read_progress().get("rev", 0) if PROGRESS_FILE.exists() else 0
        if PROGRESS_FILE.exists():
            PROGRESS_FILE.replace(PROGRESS_FILE.with_suffix(".backup.json"))
        data = progress_mod.empty()
        data["rev"] = old_rev  # save_progress adds 1: every browser copy from before the reset is now stale
        save_progress(data)
    return data


# ---------- AI tutor ----------


class TutorRequest(BaseModel):
    mode: str = "tutor"
    messages: list[dict]
    lesson_id: str | None = None
    context: str | None = None
    targets: list[dict] | None = None  # parts of the page the tutor may point at
    spoken: bool = False  # the question came by microphone: answer for the ear
    scenario_id: str | None = None  # a mock interview from the scenario bank (content/scenarios.json)


@app.post("/api/tutor")
def tutor(req: TutorRequest) -> StreamingResponse:
    lesson_data = CONTENT.lesson(req.lesson_id) if req.lesson_id else None
    return StreamingResponse(
        stream_reply(req.mode, req.messages, lesson_data, req.context, req.targets, req.spoken, req.scenario_id),
        media_type="text/plain; charset=utf-8",
    )


# ---------- voice: speech to text on this computer (server/voice.py) ----------


@app.get("/api/voice")
def voice_status() -> dict:
    return voice.status()


@app.post("/api/voice/transcribe")
async def voice_transcribe(request: Request) -> dict:
    """Body: a WAV recording (16 kHz, one channel, 16-bit). Returns the words."""
    problem = voice.status()["problem"]
    if problem:
        raise HTTPException(503, problem)
    if int(request.headers.get("content-length") or 0) > voice.MAX_BYTES:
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
    lesson_id: str | None = None
    context: str | None = None


@app.get("/api/clicky")
def clicky_status() -> dict:
    return clicky.status()


@app.post("/api/clicky/study")
def clicky_study(note: StudyNote) -> dict:
    """The page says what the learner is studying, so Clicky's questions can get it."""
    clicky.note_study(note.lesson_id, note.context)
    return {"ok": True}


@app.post("/api/clicky/start")
def clicky_start(request: Request) -> dict:
    return {"problem": clicky.start(request.url.port or config.port())}


@app.post("/api/clicky/stop")
def clicky_stop() -> dict:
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
    if config.clicky_autostart() and clicky.problem() is None:
        threading.Thread(target=clicky.start, args=(config.port(),), daemon=True).start()


app.router.on_startup.append(clicky_autostart)


# ---------- static frontend ----------

app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    html = (config.STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return html.replace("__API_TOKEN__", config.API_TOKEN)
