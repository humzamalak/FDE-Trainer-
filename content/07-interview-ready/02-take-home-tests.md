# Take-home tests
<!-- minutes: 40 -->

A take-home shows how you work when nobody watches. Reviewers read the **README first**, then the tests, then the code.

## How to do it well

1. **Read the brief twice.** List the requirements. Ask questions by email if something is unclear — this is part of the test.
2. **Time-box.** If they say 4 hours, spend about 4 hours. Write down what you would do with more time.
3. **Scope first.** Build the core path end to end, then improve. A complete simple solution beats an unfinished clever one.
4. **Structure**: small modules, clear names, type hints, config through environment variables, no secrets in the repo.
5. **Tests**: the main path plus edge cases. Make `pytest` pass with one command.
6. **README**: how to run it (one command, e.g. `docker compose up` or `make run`), design decisions and trade-offs, assumptions, what you would do next, how you used AI tools (be honest if they ask).
7. **For an AI take-home**: include a small eval (even 10–20 cases) and report the score. This sets you apart.

## README template

```markdown
# <Project>
## Run it
## What it does
## Design decisions (and trade-offs)
## Evaluation (method + results)
## Assumptions
## With more time I would…
```

## This repo is an example

This app is a small, real project: a FastAPI backend, ES-module frontend, tests in `tests/` (including browser tests), CI, and docs in `docs/`. Read `server/content.py`, `server/progress.py` and `tests/test_progress.py` when you are comfortable with track 1. Then add a feature yourself (see `docs/development.md` for ideas). That is excellent take-home practice.

:::written Practice take-home plan
Brief: "Build a service that takes a PDF of a research grant application and returns a structured JSON summary (applicant, institution, amount, duration, topic, risks). You have 4 hours." Write your plan: scope, architecture, how you extract text, the prompt/schema approach, tests and eval, and the README sections.
--- rubric ---
- Realistic scope for 4 hours, core path first, explicit out-of-scope list
- Architecture: FastAPI endpoint, PDF text extraction library, LLM call with schema/structured output, validation with Pydantic
- Handles failures (bad PDF, long documents/chunking, invalid model output with retry)
- Tests for parsing/validation with a fake LLM, plus a small labelled eval set with field-level accuracy
- README with run instructions, decisions, eval results and next steps
--- model ---
**Scope (4 hours).** One endpoint: a PDF with a text layer goes in, validated JSON comes out. Out of scope, and listed in the README: scanned PDFs (OCR), login, a user interface, async jobs, deployment.

**Time.** 30 min set-up and a walking skeleton; 90 min the core path; 45 min tests and eval; 45 min failure handling; 30 min README.

**Architecture.** A FastAPI endpoint `POST /summarise`. Text extraction with `pypdf`. One LLM call with a JSON schema (structured output). A Pydantic model validates the result: `applicant`, `institution`, `amount` (number and currency), `duration_months`, `topic`, `risks` (a list). Each field can be `null`: the prompt says "use null if the document does not say; do not guess".

**Failures.** Not a PDF, or no text: `422` with a clear message. A long document: the first pages and the budget and risk sections, found by headings, with a note in the output if text was cut. Invalid model output: one retry with the validation error, then `502`.

**Tests.** Unit tests with a fake LLM client: validation, the retry, the bad-PDF path. An eval: 8 public grant documents that I label by hand; a script prints accuracy per field.

**README.** How to run it in two commands; decisions and why; eval results as a table; known limits; what I would do with more time (OCR, a quote for each field, async for large files).
:::

:::cards Take-home tests
In what order do reviewers read a take-home? :: README first, then the tests, then the code.
What do you do when the brief is unclear? :: Ask questions by email. Asking is part of the test.
How do you handle the time limit? :: Time-box to the stated hours and write down what you would do with more time.
What should you build first? :: The core path end to end; a complete simple solution beats an unfinished clever one.
Name the README sections for a take-home. :: Run it, what it does, design decisions and trade-offs, evaluation, assumptions, with more time I would…
What sets an AI take-home apart? :: A small eval (even 10–20 cases) with the score reported in the README.
:::
