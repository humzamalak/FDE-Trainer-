# Architecture

## Project structure

```
fde-trainer/
├── start.cmd / start.command    Windows / Mac: double-click to start (calls run.ps1 / run.sh)
├── run.ps1 / run.sh             Start scripts: venv, reinstall when requirements change, wait for /api/health
├── requirements.txt             Runtime packages, pinned
├── requirements-dev.txt         Test, lint and type-check tools
├── pyproject.toml               ruff, mypy and pytest settings
├── .env.example                 Settings template (copy to .env)
├── learner_profile.example.md   Template for your profile (copy to learner_profile.md)
├── server/
│   ├── app.py        FastAPI app: security middleware and every /api endpoint
│   ├── config.py     All settings (paths, model, budget, prices, per-start API token)
│   ├── content.py    Reads lesson Markdown; stable block IDs; cache by file modification time
│   ├── progress.py   Progress document: migration, merge with the browser copy, study time, SM-2
│   ├── stats.py      Totals per track, streak, due count, review queue, skill map, mock gaps, weak spots
│   ├── search.py     Lesson search (Ctrl+K): BM25 over every lesson's title and text, built in memory
│   ├── scenarios.py  Scenario bank for mock interviews: pick, prompt, fixed feedback format, gaps
│   ├── llm.py        The only place that calls a model: Claude API, local model (Ollama) or Claude Code, per feature
│   ├── tutor.py      Tutor prompts (with prompt caching), history cap
│   ├── focus.py      For local models: fits the prompt in the model's window, sends only the lesson sections that match the question
│   ├── clicky.py     Clicky, the desktop buddy: passes its questions to the local model with the tutor's rules and the open lesson; starts and stops it
│   ├── settings.py   Settings changed from the Settings page: checked, written to .env, used at once
│   ├── voice.py      Speech to text on this computer (optional package pywhispercpp)
│   ├── generate.py   Writes new exercises (tool call or JSON schema), static checks, retries
│   └── usage.py      API cost per month and the monthly budget
├── static/
│   ├── index.html    The page (the server inserts the API token)
│   ├── style.css
│   ├── js/           The frontend as ES modules (no build step)
│   │   ├── main.js        start-up (with retry) and router
│   │   ├── api.js         fetch with token, clear errors, progress + localStorage, tutor stream
│   │   ├── state.js, dom.js, markdown.js, editor.js, runner.js
│   │   ├── tutor.js, sidebar.js, widgets.js, practice.js, timer.js
│   │   ├── voice.js       Microphone -> 16 kHz WAV -> /api/voice/transcribe; reads replies aloud with a local voice
│   │   ├── clicky.js      Tells the server what you are studying (for Clicky); the Settings card
│   │   ├── setup.js       Settings controls (AI, options, profile) and the Get started guide on the dashboard
│   │   ├── nav.js         Current page, tab title, leave guard for a running mock, shortcuts, Ctrl+K search, theme
│   │   ├── pointer.js     The pointing buddy: lists the parts of the page, turns [POINT:...] tags into a cursor
│   │   └── pages/         dashboard, lesson, drill, review, playground, mock, settings
│   ├── pyworker.js   Python in a Web Worker (Pyodide); top-level await allowed
│   ├── sqlworker.js  SQL in a Web Worker (sql.js = SQLite in WebAssembly)
│   ├── jsworker.js   JavaScript exercises in a Web Worker
│   └── vendor/       Bundled libraries + MANIFEST.sha256
├── content/          All training material (Markdown), one folder per track
├── scripts/
│   ├── local_setup.py      Looks at this computer (graphics card or Apple Silicon memory) and picks local models to test
│   ├── bench_local.py      Measures local models on this computer and saves the best one
│   ├── snapshot_ids.py     Records every block ID (tests fail if one disappears)
│   └── vendor_manifest.py  Records the hashes of the bundled libraries
├── tests/            pytest: content, API, progress, tutor, generator, vendor; e2e/ in a real browser
├── docs/             This documentation
└── data/             Your progress, chats, exercises, mocks, usage (created at run time, ignored by git)
```

## How a request flows

1. `start.cmd` → `run.ps1` starts uvicorn on `127.0.0.1:8765`, waits for `/api/health`, then opens the browser.
2. The server renders `index.html` with a random **API token** made at start-up. Every `/api/...` call must send it in the `X-FDE-Token` header. Requests whose `Host` is not `127.0.0.1` or `localhost` are refused (protection against DNS rebinding). So another web site open in your browser cannot use the API or spend your API credit.
3. `main.js` loads the curriculum and progress, merges the browser's localStorage copy (`/api/progress/merge`), and routes on the URL hash (`#/lesson/...`, `#/drill`, ...).
4. The server parses a lesson's Markdown into HTML text plus **blocks** (`:::exercise`, `:::sql`, `:::js`, `:::quiz`, `:::written`, `:::checklist`, `:::cards`). Parsed lessons are cached until the file changes.
5. Code never runs on the server. Python runs in Pyodide, SQL in sql.js, JavaScript in a worker — each in a Web Worker that is stopped after 8 seconds. pandas and numpy wheels are bundled in `static/vendor/pyodide/`; the Python worker loads them only when code imports them, and the time limit is raised to 90 seconds while they load.
6. Progress changes go to `/api/progress`, `/api/srs` (spaced repetition) and `/api/time` (study time). The server writes `data/progress.json` atomically (temporary file, then rename).

## Stable IDs and migration

Saved progress is keyed by block IDs such as `01-python-from-zero/04-loops#ex-sum-of-even-numbers`. IDs come from the exercise title (or from `{#explicit-id}` at the end of the title line), never from the block's position, so adding a block does not move your progress. Old position-based IDs (`#exercise-3`) are migrated automatically on read. `tests/block_ids.txt` lists every ID; a test fails if one disappears.

## AI features

- **Tutor** (`/api/tutor`): the system prompt has a stable part (mode, your profile, the lesson) marked with `cache_control`, so repeat questions on a lesson are cheaper. The changing part (your current code) comes after it. Chat history is capped at 30 messages.
- **Small-model tuning** (`server/focus.py`): the Claude API gets the whole lesson (cached). A local model gets a budget: its window (`LOCAL_CONTEXT`) less the reply, shared between the fixed instructions, your code (up to 40%), the chat (up to 30%, newest turns first) and the lesson (the rest). A lesson that is too long is cut at headings and `:::` blocks; the sections that share words with the question are kept, in order, and each one left out becomes a one-line note. Reference solutions are removed, except for the exercise you are working on. Grading on a local model uses a low temperature and a fixed first line (`Score: N/10`). Exercise generation gets a field list in place of the JSON schema (Ollama enforces the schema itself), and every JSON reply is checked against the schema again in `llm.schema_problems` before use.
- **Pointing** (`static/js/pointer.js`, `POINT_RULES` in `server/tutor.py`): with each tutor question the page sends a list of its parts as `id: what it is` (lines of the code you are working on, check results, buttons, lesson sections). The tutor may write `[POINT:id:label]` in its reply. The page turns the tag into a button, scrolls to the part and moves a cursor to it. The tutor names an id from the list and never a screen position, so a small local model can do it. Only the tutor points: grading and mock interviews do not.
- **Clicky** (`server/clicky.py`, [docs/clicky.md](clicky.md)): an optional desktop program for Windows that sees the screen, talks and points. It takes the app's address `/clicky` as its Ollama address, so the app can add the tutor's rules, the open lesson and your code to its questions before they reach the model. This path has no app token (Clicky is a program, not the page); it refuses requests that carry an `Origin` header, and passes on only five Ollama calls.
- **Voice** (`static/js/voice.js`, `server/voice.py`): the page records the microphone, converts the recording to a 16 kHz WAV and posts it to `/api/voice/transcribe`, where whisper.cpp writes down the words on the processor. The words go to the tutor with `spoken: true`, so the reply is short and without code blocks, and the browser reads it aloud with a voice installed on the computer. The speech-to-text package is optional: without it the microphone button is hidden.
- **Generated exercises** (`/api/generate`): Claude must call a `create_exercise` tool (fixed JSON shape). The server checks that the code parses. The **browser** runs the solution (must pass) and the starter (must fail) in Pyodide, then saves it with `verified: true`. AI-written code is never run on your computer's own Python.
- **Usage** (`/api/usage`): every response's token counts are priced with the values in `.env` and added to `data/usage.json`. When the month's total reaches `MONTHLY_BUDGET_USD`, AI calls stop with a clear message.

## Spaced repetition (SM-2)

`server/progress.py:review()` updates an item's ease, repetitions and interval. Quality comes from the drill: solved in under 10 minutes = 5, inside 20 minutes = 4, over = 3, "I could not solve it" or opening the solution = 1. Intervals: 1 day, 6 days, then the previous interval × ease. Passing an exercise in a lesson for the first time schedules it for tomorrow, with a quality that depends on the help used: none = 4, a hint or tutor help = 3, the solution open = 1 (and the result gets `assisted: true`, which `stats.clean_pass()` keeps off the skill map). When a lesson is completed, `progress.schedule_cards()` schedules every flashcard of it that has no schedule yet. `progress.daily_queue()` cuts the due items to the daily limit (`DAILY_CONCEPTS`, `DAILY_DRILLS`) for the Today page (`/api/today`); items over the limit stay due. Quiz answers are reviews too (correct = 4, wrong = 1), keyed `<quiz block id>/<question>`; flashcards are keyed `card:<block id>/<card>` and rated by the learner (Again 1, Hard 3, Good 4, Easy 5). `progress.is_concept()` separates these "concepts" (shown in Review) from exercises (shown in Drill → Due today).

## Learning-plan features

- **Skill map** (`stats.skill_map`): per `<!-- skill: -->` of each track, score = average of (exercise pass rate, quiz accuracy, written grade / 10) × share of the skill's lessons completed.
- **Plan** (`progress.plan_status`): each track has `<!-- weeks: a-b -->` at 10 h per week. Lessons are spread evenly over their weeks; your hours per week scale the pace. It returns the expected lesson count for today and the difference.
- **Placement** (`/api/placement`): the first question of up to two quizzes per track, at most 4 per skill. The browser scores it and saves `placement`; wrong answers go into spaced repetition.
- **Readiness and loop day** (`static/js/pages/mock.js`): computed in the browser from `/api/mocks` verdicts.

## Data files (all in `data/`, ignored by git)

| File | Content |
|---|---|
| `progress.json` | lessons, exercises, quizzes, written answers, activity, srs, study time, checklists, plan, placement, job applications |
| `chats.json` | tutor chats per lesson |
| `generated.json` | AI-written exercises per lesson |
| `mocks.json` | mock interview transcripts and verdicts |
| `usage.json` | API cost per month (shared by all profiles) |
| `slots.json` | the profile in use and the profile names |

**Profiles (save slots).** There are 3 profiles. Profile 1 uses the files above and `learner_profile.md`, as before.
Profiles 2 and 3 keep `progress.json`, `chats.json`, `generated.json`, `mocks.json` and `learner_profile.md` in
`data/slots/2/` and `data/slots/3/` (`server/slots.py`). The page sends the profile it shows (`X-FDE-Slot`); when
another tab switched profiles, the server refuses its calls with 409, so one tab cannot save into another profile.
In the browser, profiles 2 and 3 keep their own localStorage keys (`fde-slot2:...`). Clearing a profile moves its
files to `data/cleared/`. All data files are written atomically and flushed to disk first (`config.write_text_atomic`).
A second reset renames the old `progress.backup.json` to `progress.backup-<date>-<time>.json`.

Settings → **Export all my data** puts the files of the profile in use in one JSON file; **Import** merges one back without overwriting anything.
