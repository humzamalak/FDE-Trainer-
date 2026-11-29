# Writing lessons


1. Create a Markdown file in a track folder. The number at the start sets the order, for example `content/03-coding-interview-patterns/10-my-topic.md`.
2. The first `# ` heading is the lesson title. Add `<!-- minutes: 30 -->` to set the estimated time.
3. Use these blocks:

````markdown
:::exercise Title of the exercise
Explain the task in Markdown.
--- starter ---
def f(x):
    pass
--- tests ---
assert f(1) == 2
assert f(0) == 1
--- solution ---
def f(x):
    return x + 1
:::

:::quiz
Q: The question?
- [ ] a wrong answer
- [x] the right answer
> Why it is right.
:::

:::written Title of the written task
The prompt for a free-text answer.
--- rubric ---
- What a good answer must contain
--- model ---
A model answer. The learner sees it after they wrote their own answer. The tests need one for every written task.
:::
````

4. Maths: `$inline$` and `$$display$$` (LaTeX). Money: write `\$5` so it is not read as maths.
5. Run the tests (next section). They check that your solution passes and your starter fails.
6. To add a new track, create a folder like `08-my-track/` with a `_track.md` file (first line `# Title`, then a description).

## SQL and JavaScript blocks

````markdown
:::sql Title
The task.
--- schema ---
CREATE TABLE t (id INTEGER, v TEXT);
INSERT INTO t VALUES (1, 'a'), (2, 'b');
--- starter ---
SELECT * FROM t;
--- solution ---
SELECT id FROM t WHERE v = 'b';
:::

:::js Title
The task.
--- starter ---
function f(x) {}
--- tests ---
assertEqual(f(1), 2)
assert(f(0) === 1, "f(0) must be 1")
--- solution ---
function f(x) { return x + 1; }
:::
````

- A SQL exercise passes when the query returns the same columns and rows as the solution. Order matters only if the solution has `ORDER BY`.
- JavaScript tests are one statement per line; `assert(condition, message)` and `assertEqual(actual, expected)` are available, and `await` works.
- Python exercises and examples may use `await` at the top level (asyncio lessons).
- Every ` ```python `, ` ```javascript ` and ` ```sql ` example gets a Run button. Python examples that import a package the browser does not have (`anthropic`, `httpx`, `fastapi`, …) are shown read-only automatically. For any other code that only runs on the learner's machine (for example a test file that imports their project), use ` ```py `: it is highlighted as Python but has no Run button.

## Checklists and flashcards

````markdown
:::checklist Milestones
Optional text above the items.
- [ ] First milestone
- [ ] Second milestone
:::

:::cards Title of the set
Front of card one :: Back of card one
Front of card two :: Back of card two
:::
````

- Checklist ticks are saved per item (`<block id>/<item number>`), so **add new items at the end**.
- Each flashcard is scheduled by spaced repetition as `card:<block id>/<card number>`, so also add new cards at the end.
- Add new blocks at the **end of an existing lesson**: older progress files use position-based IDs that are migrated by position.

## Block IDs (do not lose progress)

Progress is saved by block ID, which comes from the title: `:::exercise Two Sum` → `lesson#ex-two-sum`. **If you rename an exercise, its progress is lost** — keep the old ID with `:::exercise New title {#two-sum}`. After adding blocks, run `python scripts/snapshot_ids.py`; the tests fail if an ID disappears.

## Mock interview scenarios

`content/scenarios.json` holds the scenario bank: for each mock type, a list of scenarios.

```json
{"id": "nhs-referral-backlog", "title": "The referral backlog", "level": 1,
 "brief": "What the interviewer says to open, and the role it plays.",
 "hidden": ["A fact the interviewer reveals only when the candidate asks."],
 "rubric": ["A point the feedback grades as met, partly met or not met."]}
```

- `level` is 1 (easier) to 3 (harder). Each type needs 3 or more scenarios, and each scenario 4 or more rubric points. The tests check this.
- The app gives the scenario of a type that you did least recently. Do not change the `id` of a scenario: past mocks refer to it.
- For a debugging scenario, the program comes after `The program:` in `brief`. Run it first, to be sure that the bugs are real.

## A weekly track

`<!-- weekly: true -->` in `_track.md` makes a track run next to the main tracks: the Today page gives its next lesson once a week, and "Continue" on the dashboard does not select it. Keep its lessons to about 10 minutes.

## Track and lesson order, skills and plan weeks

Folders and lesson files sort by their number. To put a new track or lesson between existing ones without renaming (which would change IDs), add `<!-- order: 3.5 -->` to its `_track.md` or to the lesson file.

Each `_track.md` also sets:
- `<!-- skill: coding -->` — the skill-map bar it counts towards: `coding`, `data`, `maths`, `ai`, `design`, `customer` or `career`.
- `<!-- weeks: 7-12 -->` — its place in the 24-week plan, at about 10 hours per week. The tests check both.
