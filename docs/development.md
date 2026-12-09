# Development

## Run the tests

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python -m playwright install chromium   # once, for the browser tests
python -m pytest                         # everything
python -m pytest --ignore=tests/e2e      # fast: no browser
ruff check . ; ruff format --check . ; mypy
```

| Test file | What it checks |
|---|---|
| `test_content.py` | Every Python/SQL/JS exercise: solution passes, starter fails; quizzes have answers |
| `test_progress.py` | Stable IDs (snapshot), migration, SM-2, study time, review queue, mocks, export/import |
| `test_daily_session.py` | Scheduled flashcards, the daily limit, the Today page, clean passes on the skill map, the scenario bank, verdict and gaps, model answers |
| `test_api.py` | Endpoints, token and host checks, cache headers |
| `test_tutor.py` | Prompt caching blocks, history cap, cost and budget |
| `test_clicky.py` | Clicky bridge: lesson and rules added only for the app's window, fits the window, web pages refused |
| `test_settings.py` | Settings saved from the page: bad values refused, .env lines kept, the key never returned |
| `test_focus.py` | Local models: lesson cut to the matching sections, prompt fits the window, JSON checked against its schema |
| `test_generate.py` | Exercise generation with a fake API client |
| `test_vendor.py` | Bundled libraries match their hashes; no external URLs |
| `e2e/test_browser.py` | Real browser with the internet blocked: exercises, SQL, JS, async, progress restore, mobile menu |
| `e2e/test_e2e_fullstack.py` | Every AI feature from the browser through the app server to a fake model (`e2e/fake_ai.py`, speaks Ollama and the Claude API), on 3 set-ups: all local, all API, mixed |
| `e2e/test_e2e_journey.py` | A fresh install: choose the local model in Settings, ask the tutor, export, import into a new profile |
| `e2e/test_e2e_every_lesson.py` | Every exercise passes with its own solution and every example runs, in the browser (Pyodide, sql.js, JS) |
| `e2e/test_e2e_time_zone.py` | Dates on the learner's own calendar (browser in New York at 23:30) |

All tests must pass before you commit changes to the content or the server. GitHub Actions runs the same tests on every push (see the **Actions** tab on GitHub).

## Improve the app yourself (practice projects)

Many features started as items on this list. Read how one works — `server/progress.py` (spaced repetition) and `tests/test_progress.py` are short — then try these. They are good take-home-style tasks once you finish track 1. Use a branch, write tests, and open a pull request to yourself.

1. **Drill history** — keep each drill's time and quality; show your average time per track and per pattern.
2. **Flashcard deck** — save "Make flashcards" output as cards and add them to spaced repetition.
3. **A new track** — for example Docker and Kubernetes for FDEs, with your own exercises and IDs snapshot.
