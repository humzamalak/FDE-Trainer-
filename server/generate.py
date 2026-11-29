"""Generate new practice exercises with the Claude API, so practice never runs out.

The model is told to call the `create_exercise` tool; `strict: true` makes the arguments match
its schema exactly. (Current models reject a forced `tool_choice`, so it stays on "auto" and the
code retries if the reply has no tool call.)
The browser then runs the solution against the tests in Pyodide before it shows
the exercise, so a broken exercise is never shown to the learner.
"""

from __future__ import annotations

import ast
import json

from server import config, focus, llm, usage
from server.tutor import learner_profile

EXERCISE_TOOL = {
    "name": "create_exercise",
    "strict": True,
    "description": "Create one Python practice exercise with starter code, tests and a reference solution.",
    "input_schema": {
        "type": "object",
        "properties": {
            "title": {"type": "string", "description": "Short title, max 8 words."},
            "prompt": {
                "type": "string",
                "description": "The task in Markdown, in simplified technical English. Name the function, its inputs and its output, and give one example.",
            },
            "starter": {"type": "string", "description": "Starter code: the function signature with `pass` as the body."},
            "tests": {
                "type": "string",
                "description": "4 to 6 lines, each one `assert ...` on a single line. Include edge cases (empty input, one item, ties).",
            },
            "solution": {"type": "string", "description": "A correct, readable reference solution."},
            "hint": {"type": "string", "description": "One short hint that does not give the solution away."},
        },
        "required": ["title", "prompt", "starter", "tests", "solution", "hint"],
        "additionalProperties": False,
    },
}

LEVELS = {
    "easier": "Make it easier than the lesson's exercises.",
    "same": "Make it about as hard as the lesson's exercises.",
    "harder": "Make it harder than the lesson's exercises, like a LeetCode Medium or a practical interview task.",
}


def validate_exercise(data: dict) -> list[str]:
    """Static checks. The browser also runs the solution against the tests."""
    problems = []
    for key in ("title", "prompt", "starter", "tests", "solution"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            problems.append(f"missing {key}")
    if problems:
        return problems
    for key in ("starter", "tests", "solution"):
        try:
            ast.parse(data[key])
        except SyntaxError as exc:
            problems.append(f"{key} has a syntax error: {exc.msg} (line {exc.lineno})")
    try:
        asserts = sum(isinstance(node, ast.Assert) for node in ast.walk(ast.parse(data["tests"])))
    except SyntaxError:
        asserts = 0
    if asserts == 0:
        problems.append("tests contain no assert")
    for module in ("requests", "httpx", "anthropic", "openai", "fastapi"):
        if f"import {module}" in data["solution"] or f"from {module}" in data["solution"]:
            problems.append(f"solution imports {module}; only the standard library, pandas and numpy are available")
    return problems


def build_request(
    lesson: dict | None,
    level: str,
    avoid: list[str],
    feedback: str | None,
    as_tool: bool = True,
    lesson_chars: int = 15000,
    compact: bool = False,
) -> dict:
    """as_tool: the Claude API returns the exercise through a tool call. The other backends
    return JSON that must match the same schema, so they get the schema in the prompt.
    compact (local models): the fields as a short list (Ollama already enforces the schema itself),
    and the lesson without tests, solutions, quizzes and cards."""
    schema: dict = EXERCISE_TOOL["input_schema"]  # type: ignore[assignment]
    if as_tool:
        how = "Return it by calling the create_exercise tool."
    elif compact:
        fields = "\n".join(f"- {name}: {spec['description']}" for name, spec in schema["properties"].items())
        how = "Return it as one JSON object with these fields:\n" + fields
    else:
        how = "Return it as one JSON object that matches this schema:\n" + json.dumps(schema)
    parts = [
        "Write ONE new Python practice exercise for the lesson below. " + how,
        LEVELS.get(level, LEVELS["same"]),
        "Use only the Python standard library (pandas and numpy also work, but use them only when the lesson is about pandas). The code runs in the browser (Pyodide): no network, no files, no input().",
        "Use a realistic context from cloud, HPC, data or AI engineering where it fits.",
        "The starter code must fail the tests. The solution must pass every test.",
    ]
    if avoid:
        parts.append("Do not repeat these exercises: " + "; ".join(avoid[:20]))
    if feedback:
        parts.append(f"Your previous attempt was invalid: {feedback}. Fix it.")
    system = "You write practice exercises for a learning app.\n" + learner_profile()
    content = "\n".join(parts)
    if lesson:
        text = focus.for_generation(lesson["raw"], lesson_chars) if compact else lesson["raw"][:lesson_chars]
        content += f'\n\n<lesson title="{lesson["title"]}">\n{text}\n</lesson>'
    return {
        "model": config.model(),
        "max_tokens": 16000,  # thinking counts toward this; you pay only for tokens used
        "system": system,
        "tools": [EXERCISE_TOOL],
        "tool_choice": {"type": "auto"},
        "messages": [{"role": "user", "content": content}],
    }


def _plain(message: str) -> str:
    """Error text for a status line (no Markdown)."""
    return message.replace("**", "").replace("\\$", "$")


def _from_api(client, request: dict) -> dict | None:
    """The exercise from one Claude API call, or None if the model did not call the tool."""
    response = client.messages.create(**request)
    if getattr(response, "usage", None) is not None:
        usage.record(response.usage, "generate")
    block = next((b for b in response.content if getattr(b, "type", "") == "tool_use"), None)
    return dict(block.input) if block is not None else None


def generate_exercise(
    lesson: dict | None, level: str = "same", avoid: list[str] | None = None, feedback: str | None = None, client=None
) -> dict:
    """Return {"exercise": {...}} or {"error": "..."}. Uses the backend set for "generate"
    (server/llm.py); tests pass a fake API client."""
    backend = "api" if client is not None else llm.backend_for("generate")
    real_api = backend == "api" and client is None  # tests have no budget
    if client is None:
        problem = llm.backend_problem(backend)
        if problem:
            return {"error": problem}
    if real_api:
        over = usage.budget_message()
        if over:
            return {"error": _plain(over)}
        import anthropic

        client = anthropic.Anthropic()

    local = backend == "local"
    lesson_chars = focus.local_room(2500) if local else 15000  # 2500: the instructions and the field list
    make = lambda fb: build_request(  # noqa: E731
        lesson, level, avoid or [], fb, as_tool=backend == "api", lesson_chars=lesson_chars, compact=local
    )
    request = make(feedback)
    last_problems: list[str] = []
    for attempt in range(3 if local else 2):  # automatic retries if the static checks fail
        over = usage.budget_message() if real_api and attempt else None
        if over:  # checked again before the retry: it must not pass the monthly limit
            return {"error": _plain(over)}
        try:
            if backend == "api":
                data = _from_api(client, request)
            else:
                ask = llm.local_json if local else llm.claude_code_json
                schema: dict = EXERCISE_TOOL["input_schema"]  # type: ignore[assignment]
                data = ask(request["system"], request["messages"][0]["content"], schema)
                usage.record({}, f"generate ({'local' if local else 'subscription'})")
        except llm.BadReply as exc:  # the model wrote something unusable: ask again
            last_problems = [str(exc)]
            continue
        except RuntimeError as exc:  # a clear message from the local model or Claude Code
            return {"error": str(exc)}
        except Exception as exc:  # network, auth, rate limit
            return {"error": f"API error: {exc}"}
        if data is None:
            last_problems = ["the model did not return an exercise"]
            continue
        last_problems = [] if backend == "api" else llm.schema_problems(data, EXERCISE_TOOL["input_schema"])  # type: ignore[arg-type]
        last_problems = last_problems or validate_exercise(data)
        if not last_problems:
            return {"exercise": {k: data.get(k, "") for k in ("title", "prompt", "starter", "tests", "solution", "hint")}}
        request = make("; ".join(last_problems))
    return {"error": "Could not generate a valid exercise: " + "; ".join(last_problems)}
