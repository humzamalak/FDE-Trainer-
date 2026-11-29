# Project 2: a data integration service
<!-- minutes: 60 -->

**The user:** an operations team that copies data between two systems by hand every week.
**The product:** a small service that pulls records from one API (or CSV export), cleans and validates them, loads them into a database, and exposes a clean API and a daily report. It must survive bad data and a flaky upstream API.

Lessons this uses: 1.9 (files), 1.13 (HTTP, retries, idempotency), 1.15 (messy data), 1.17 (pandas), 3b (SQL), 5c (Docker, CI).

Use a free public API with real messy data (for example a public transport, weather, or open-government data API), or generate fake data with deliberate problems: missing fields, duplicates, bad dates, different encodings.

## Architecture (minimum version)

```text
upstream API / CSV → fetch (retries) → raw/ (saved as received)
raw/ → clean + validate → good rows → upsert → database → FastAPI /records
                        → rejected.csv (row, reason)      → daily report (SQL)
```

Keep the **raw** data exactly as received. When a cleaning rule is wrong, you fix the rule and run the cleaning again, without fetching again.

## Suggested folder layout

```text
data-sync/
├── README.md
├── requirements.txt          httpx, fastapi, uvicorn, pydantic, pytest (pandas if you use it)
├── .env.example              API_URL=, DATABASE_URL=sqlite:///sync.db
├── .gitignore                .env, .venv/, raw/, *.db, rejected.csv
├── Dockerfile
├── conftest.py               empty: makes pytest import from the project root
├── sync/
│   ├── fetch.py              M1: one page, retries, save to raw/
│   ├── clean.py              M2: validation rules, good rows and rejected rows
│   ├── load.py               M3: schema and idempotent upsert
│   ├── api.py                M4: FastAPI with filters and pagination
│   ├── report.py             M5: the daily summary query
│   └── pipeline.py           runs fetch → clean → load, with counts in the log
└── tests/
    ├── fixtures/page1.json   a REAL response you saved once (M6)
    ├── test_clean.py
    └── test_pipeline.py
```

:::checklist Milestones: minimum version
- [ ] M1. A script that fetches one page of data and saves the raw JSON/CSV, with retries and backoff
- [ ] M2. A cleaning step with validation (pydantic or plain checks); bad rows go to a "rejected" file with the reason
- [ ] M3. Load into SQLite or Postgres with a clear schema; running the load twice creates no duplicates (idempotent upsert)
- [ ] M4. A FastAPI endpoint that serves the clean data with filters and pagination
- [ ] M5. A daily summary (SQL with GROUP BY and a window function) as a CSV or HTML page
- [ ] M6. Tests with recorded API responses (no network in tests), a Dockerfile, CI, and a README with an architecture diagram
:::

## Milestone guide

The minimum version is about **20–25 hours**. Commit after each milestone.

**M1. Fetch with retries (3 h).** Fetch one page and save it to `raw/<date>-page1.json` exactly as received. Retry network errors, `429` and `5xx` with backoff; do **not** retry other `4xx` errors, because they mean your request is wrong. Start from the code below.
*Done when:* the script saves a file, and with the URL changed to a wrong host it stops after 3 tries with a clear error.
*Pitfall:* no timeout. Without `timeout=`, one hung request can block the job forever.

**M2. Clean and validate (5 h).** Write one function per rule (required fields, dates, numbers, duplicates). Every rejected row goes to `rejected.csv` with its row number and the reason. The practice exercise at the end builds this step.
*Done when:* a run prints "read 1,000 · clean 962 · rejected 38", and the reasons in `rejected.csv` make sense to a person.
*Pitfall:* fixing bad data silently. If you guess a value, write it down as a rule in the README.

**M3. Idempotent load (4 h).** Give each record its **natural key** from the source system (`source_id`) as the primary key, and use an upsert (below). Then running the load twice gives the same database.
*Done when:* the test "run twice, same database" passes.
*Pitfall:* an auto-increment ID as the only key. Then every run inserts the same records again.

**M4. Clean API (3 h).** `GET /records?status=...&since=...&limit=50&offset=0`. Validate the query parameters and return a total count with each page.
*Done when:* filters and paging work in the automatic FastAPI docs at `/docs`.

**M5. Daily report (3 h).** One SQL query with `GROUP BY` and a window function, for example the count per day with the change from the day before (`LAG`, lesson 3b.4). Save it as CSV or a small HTML page.
*Done when:* the README shows a real report from your data.

**M6. Tests, Docker, CI (5 h).** Save one real API response to `tests/fixtures/` and make the fetch function replaceable, so tests run the whole pipeline with **no network**. Add a Dockerfile (lesson 5c.2) and CI that runs `python -m pytest`.
*Done when:* `python -m pytest` passes offline, and `docker run` starts the API.

## Starter code: fetch with retries (M1)

```python
import time

import httpx

RETRY = {429, 500, 502, 503, 504}


def fetch_page(url, params, attempts=3):
    for attempt in range(1, attempts + 1):
        try:
            response = httpx.get(url, params=params, timeout=10, follow_redirects=True)
        except httpx.TransportError:
            response = None  # network problem: try again
        if response is not None and response.status_code not in RETRY:
            response.raise_for_status()  # another 4xx is a bug in our request: do not retry
            return response.json()
        if attempt < attempts:
            time.sleep(2 ** attempt)  # wait 2 s, then 4 s
    raise RuntimeError(f"upstream failed {attempts} times: {url}")
```

## Starter code: schema and upsert (M3)

Run this: it loads the same two records **twice**, as a second pipeline run would. The table still has two rows, and the second run updated the value.

```sql
CREATE TABLE records (
    source_id  TEXT PRIMARY KEY,   -- the ID from the source system: the natural key
    name       TEXT NOT NULL,
    updated_at TEXT NOT NULL,      -- ISO date, e.g. 2026-11-27
    value      REAL                -- NULL when the source had no value
);

-- run 1
INSERT INTO records (source_id, name, updated_at, value)
VALUES ('A1', 'Gadget', '2026-11-27', NULL), ('B2', 'Widget', '2026-11-01', 1200.5)
ON CONFLICT (source_id) DO UPDATE SET
    name = excluded.name, updated_at = excluded.updated_at, value = excluded.value;

-- run 2: the same records again, B2 has changed
INSERT INTO records (source_id, name, updated_at, value)
VALUES ('A1', 'Gadget', '2026-11-27', NULL), ('B2', 'Widget v2', '2026-11-03', 7)
ON CONFLICT (source_id) DO UPDATE SET
    name = excluded.name, updated_at = excluded.updated_at, value = excluded.value;

SELECT * FROM records ORDER BY source_id;
```

`ON CONFLICT ... DO UPDATE` works in SQLite and Postgres. In Python, write the `VALUES` part with named parameters and pass the rows as dicts to `executemany`; never build SQL with f-strings (SQL injection). The `:source_id` style (`VALUES (:source_id, :name, :updated_at, :value)`) is for Python's `sqlite3`; psycopg (Postgres) uses `%(source_id)s` instead.

## Starter test: idempotency (M6)

```py
# tests/test_pipeline.py
import json
import sqlite3
from pathlib import Path

from sync.pipeline import run_pipeline

PAGE = json.loads(Path("tests/fixtures/page1.json").read_text())


def dump(db):
    with sqlite3.connect(db) as conn:
        return conn.execute("SELECT * FROM records ORDER BY source_id").fetchall()


def test_running_twice_changes_nothing(tmp_path):
    db = tmp_path / "test.db"
    run_pipeline(fetch=lambda: PAGE, db=db)  # the fake fetch returns the recorded page
    first = dump(db)
    run_pipeline(fetch=lambda: PAGE, db=db)
    assert first and dump(db) == first
```

Passing `fetch` in as a parameter is what makes this test possible (lesson 1.12): production code passes `lambda: fetch_page(API_URL, params)`, tests pass a fake.

## Acceptance criteria

- Running the pipeline twice gives the same database (prove it with a test).
- When the upstream API fails 3 times in a row, the job stops cleanly and logs a clear error.
- The README shows how many rows were rejected and why, from a real run.

:::checklist Stretch goals (pick two)
- [ ] Incremental loads: only fetch records changed since the last run
- [ ] An LLM step that classifies or extracts a field from free text, with an eval and a cost per 1,000 rows
- [ ] Scheduling (cron, GitHub Actions schedule, or a small worker) with alerting on failure
- [ ] Structured logging and a metrics endpoint
- [ ] Deploy with docker compose (app + Postgres)
:::

:::cards Data integration
What does the data integration service do? :: Pulls records from an API or CSV, cleans and validates them, loads a database, and serves a clean API and daily report.
What happens to bad rows? :: They go to a "rejected" file with the reason; the README shows counts from a real run.
How do you avoid duplicates when the load runs twice? :: Use an idempotent upsert, and prove it with a test that runs the pipeline twice.
What should the job do when the upstream API fails 3 times in a row? :: Stop cleanly and log a clear error.
How do you test without the network? :: Use recorded API responses in the tests.
:::

:::exercise Clean and validate the rows
This is your M2 cleaning step. Write `clean(rows)`, where each row is a dict from the source system. The rows come from a CSV export, so every value is text (`str`) or missing. Return a tuple `(good, rejected)`.

Rules, checked in this order for each row (row numbers start at 1):
1. `source_id` missing or empty → reject with reason `"missing source_id"`.
2. `name`: strip spaces; empty → reject with `"missing name"`.
3. `updated_at`: accept `"2026-11-27"` or `"27/11/2026"` and store it as `"2026-11-27"`; anything else → reject with `"bad date"`.
4. `value`: `""` or missing → `None`; otherwise a number, which may contain commas (`"1,200.5"` → `1200.5`); not a number → reject with `"bad value"`.

A rejected row is `{"row": n, "reason": ...}`. A good row has exactly the keys `source_id`, `name`, `updated_at`, `value`.

**Duplicates:** if two good rows have the same `source_id`, keep the one with the later `updated_at` (if equal, the later row). Return `good` sorted by `source_id`.
--- starter ---
def clean(rows):
    good, rejected = [], []
    for row in rows:
        good.append(row)
    return good, rejected
--- tests ---
rows = [
    {"source_id": "B2", "name": " Widget ", "updated_at": "2026-11-01", "value": "1,200.5"},
    {"source_id": "", "name": "No id", "updated_at": "2026-11-01", "value": "1"},
    {"source_id": "A1", "name": "Gadget", "updated_at": "27/11/2026", "value": ""},
    {"source_id": "C3", "name": "   ", "updated_at": "2026-11-01", "value": "2"},
    {"source_id": "D4", "name": "Thing", "updated_at": "Nov 27", "value": "2"},
    {"source_id": "E5", "name": "Other", "updated_at": "2026-11-02", "value": "abc"},
    {"source_id": "B2", "name": "Widget v2", "updated_at": "2026-11-03", "value": "7"},
    {"source_id": "A1", "name": "Old gadget", "updated_at": "2026-10-01", "value": "3"},
]
good, rejected = clean(rows)
assert good == [
    {"source_id": "A1", "name": "Gadget", "updated_at": "2026-11-27", "value": None},
    {"source_id": "B2", "name": "Widget v2", "updated_at": "2026-11-03", "value": 7.0},
]
assert rejected == [
    {"row": 2, "reason": "missing source_id"},
    {"row": 4, "reason": "missing name"},
    {"row": 5, "reason": "bad date"},
    {"row": 6, "reason": "bad value"},
]
assert clean([]) == ([], [])
assert clean([{"source_id": "X", "name": "x", "updated_at": "2026-01-01"}])[0][0]["value"] is None
--- solution ---
from datetime import datetime


def parse_date(text):
    for fmt in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except (TypeError, ValueError):
            continue
    return None


def clean(rows):
    best, rejected = {}, []
    for n, row in enumerate(rows, start=1):
        source_id = (row.get("source_id") or "").strip()
        name = (row.get("name") or "").strip()
        if not source_id:
            rejected.append({"row": n, "reason": "missing source_id"})
            continue
        if not name:
            rejected.append({"row": n, "reason": "missing name"})
            continue
        updated_at = parse_date(row.get("updated_at"))
        if updated_at is None:
            rejected.append({"row": n, "reason": "bad date"})
            continue
        raw_value = row.get("value") or ""
        if raw_value == "":
            value = None
        else:
            try:
                value = float(raw_value.replace(",", ""))
            except ValueError:
                rejected.append({"row": n, "reason": "bad value"})
                continue
        record = {"source_id": source_id, "name": name, "updated_at": updated_at, "value": value}
        if source_id not in best or updated_at >= best[source_id]["updated_at"]:
            best[source_id] = record
    good = [best[key] for key in sorted(best)]
    return good, rejected
:::
