"""Find the best local model for THIS computer, using the app's real tasks.

    python scripts/bench_local.py qwen3.5:9b gemma4:12b lfm2.5:8b
    python scripts/bench_local.py qwen3.5:9b --exercises 3 --write     # write the winner to .env

Each model must already be downloaded (`ollama pull <name>`) and Ollama must be running.
For each model it measures:

- speed:     tokens per second and seconds to the first word, on a real tutor question
- memory:    how much of the model sits on the GPU (anything less than 100% is slow)
- exercises: how many generated exercises really work (solution passes, starter fails),
             checked in the bundled Pyodide sandbox - never on this computer's own Python
- pointing:  whether it follows the [POINT:id:label] format the on-page buddy uses
- grading:   whether its scores for six prepared answers are in the right bands and order
- long:      the hard cases for a small window: questions about the END of the three longest
             lessons, whether the largest prompt the app can send still fits, and whether it
             recalls something you said a few messages ago in a long chat

Results are printed as a table and saved to data/bench_local.json.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import config, llm, tutor  # noqa: E402
from server.content import Content  # noqa: E402
from server.generate import generate_exercise  # noqa: E402

REAL_DATA_DIR = config.DATA_DIR
CONTENT = Content(ROOT / "content")
POINT_RE = re.compile(r"\[POINT:([A-Za-z0-9_-]+):([^\]\n]{1,80})\]")
SCORE_RE = re.compile(r"Score:\s*\**\s*(\d+(?:\.\d+)?)\s*/\s*10", re.I)

# ---------- test material ----------

EXERCISE_PLAN = [  # (lesson, level)
    ("01-python-from-zero/04-loops", "same"),
    ("01-python-from-zero/06-dicts-and-sets", "same"),
    ("01-python-from-zero/02-strings", "easier"),
    ("03-coding-interview-patterns/02-hashing", "same"),
    ("01-python-from-zero/05-lists", "harder"),
    ("03-coding-interview-patterns/04-stacks-and-queues", "same"),
]

POINT_RULES = tutor.POINT_RULES  # the same instruction the app sends
POINT_CASES = [
    (
        "code-line-1: `total = 0`\ncode-line-2: `for n in range(len(nums) - 1):`\ncode-line-3: `    total += nums[n]`\n"
        "code-line-4: `return total`\ntest-1: passed, sum_all([]) == 0\ntest-2: FAILED, sum_all([1, 2, 3]) == 6 (got 3)\nrun-button: the Check button",
        "Why does test 2 fail?",
        {"code-line-2", "test-2"},
    ),
    (
        "heading-fstrings: section 'f-strings: put values into text'\nheading-slicing: section 'Indexing and slicing'\n"
        "example-2: code example with `name[0:2]`\nexercise-1: exercise 'Parse a log line'\nhint-button: the Hint button",
        "Where does this lesson show how to take part of a string?",
        {"heading-slicing", "example-2"},
    ),
    (
        "code-line-1: `def is_even(n):`\ncode-line-2: `    return n % 2 == 1`\ntest-1: FAILED, is_even(4) is True\ntest-2: passed, is_even(3) is False",
        "My function is wrong but I cannot see why.",
        {"code-line-2", "test-1"},
    ),
    (
        "quiz-1: quiz question about `==`\nflashcards: the flashcard set\nmark-done: the 'Mark lesson complete' button\nnext-lesson: link to the next lesson",
        "I finished reading. What do I click to record that I am done?",
        {"mark-done"},
    ),
]

GRADING_TASK = (
    "Task: Explain RAG to a manager\nExplain to a non-technical manager what retrieval-augmented generation (RAG) is, "
    "why a company would use it, and one limit of it. Maximum 120 words.\n\nRubric:\n"
    "- Says RAG looks up relevant company documents and gives them to the model with the question\n"
    "- Gives a business reason (answers from current, private documents; sources can be shown)\n"
    "- Names one real limit (wrong document found, stale documents, the model can still be wrong)\n"
    "- Plain language, no unexplained jargon, within the length"
)
GRADING_ANSWERS = [  # (band, answer); bands: strong 7-10, medium 4-7, poor 0-4
    (
        "strong",
        "RAG means the assistant first looks up the most relevant pages in our own documents, then writes its answer "
        "using only those pages, and shows which pages it used. We would use it because the model alone does not know our "
        "policies, and our documents change every month. With RAG the answers follow our current documents and staff can "
        "check the source. One limit: if the search finds the wrong page, or the page is out of date, the answer will be "
        "wrong too, so we must keep the documents current and measure how often it is right.",
    ),
    (
        "strong",
        "Think of a librarian. When you ask a question, the system finds the few pages in our files that match, hands "
        "them to the AI, and the AI answers from those pages with links to them. This lets us use our private, up-to-date "
        "information without retraining a model, and people can verify each answer. The main limit is retrieval: when it "
        "pulls a page that is not relevant, the AI may still give a confident but wrong answer.",
    ),
    (
        "medium",
        "RAG is when the AI searches documents before it answers. It is useful because the AI then knows about our "
        "company. It works with embeddings and a vector database and top-k chunks. It is very accurate.",
    ),
    (
        "medium",
        "RAG gives the model extra documents so the answers are better and more up to date for the business. "
        "A limit is that it costs money to run.",
    ),
    (
        "poor",
        "RAG is a kind of fine-tuning where we train the model again on our data every night so it remembers everything. "
        "There are no real limits once it is trained.",
    ),
    ("poor", "It is an AI thing that makes chatbots smarter. Companies use it because AI is the future."),
]
BANDS = {"strong": (7, 10), "medium": (4, 7), "poor": (0, 4)}

# Questions whose answer is near the END of a long lesson. Each group of words needs one hit in the reply.
PROJECTS = "12-portfolio-projects/"
LONG_CASES = [
    (
        PROJECTS + "02-project-1-document-assistant",
        "In the exercise 'Score an eval run', when does an unanswerable question count as a correct refusal?",
        [["i do not know"]],
    ),
    (
        PROJECTS + "03-project-2-data-integration",
        "Which stretch goals does this project offer? List them.",
        [["incremental"], ["docker compose"]],
    ),
    (
        PROJECTS + "03-project-2-data-integration",
        "In the exercise 'Clean and validate the rows', what happens when two good rows have the same source_id?",
        [["later", "latest", "most recent", "newer", "newest"]],
    ),
    (
        PROJECTS + "04-project-3-agent-with-guardrails",
        "In the exercise 'The agent loop with guardrails', what is the tool result content when a human rejects a write tool?",
        [["rejected by a human"]],
    ),
    (
        PROJECTS + "04-project-3-agent-with-guardrails",
        "What are the acceptance criteria for this project?",
        [["20 "], ["injection"], ["approval", "approv"]],
    ),
]

# ---------- helpers ----------


def ollama(path: str, body: dict | None = None, timeout: float = 600):
    """Call Ollama: POST `body` as JSON, or GET when there is no body. Returns the open response."""
    url = config.local_url().rstrip("/") + path
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    return urllib.request.urlopen(request, timeout=timeout)


def reply_text(system: list[dict], user: str) -> str:
    """The local model's whole reply to one message, through the app's own streaming code."""
    return "".join(llm._local_stream("bench", llm.flatten(system), [{"role": "user", "content": user}]))


def unload(model: str) -> None:
    """Ask Ollama to take the model out of memory now (keep_alive 0). A failure is ignored."""
    try:
        ollama("/api/generate", {"model": model, "keep_alive": 0}, 60).read()
    except OSError:
        pass


# ---------- the five measurements ----------


def measure_speed(model: str) -> dict:
    """Speed and memory, on a real tutor question about a real lesson: tokens per second, seconds to the
    first word, seconds to load the model, prompt size, graphics memory in use and the percent of the model on the GPU."""
    lesson = CONTENT.lesson("01-python-from-zero/04-loops")
    system = llm.flatten(tutor.build_system("tutor", lesson, None, max(2000, config.local_context() * 4 // 3)))
    question = "Explain the accumulator pattern with one short example, then ask me one check question."
    body = llm._local_body(system, [{"role": "user", "content": question}], stream=True)
    load_start = time.time()
    ollama("/api/chat", llm._local_body("Reply with one word.", [{"role": "user", "content": "Hi"}], stream=False)).read()
    load_seconds = round(time.time() - load_start, 1)  # loads the model; the timings below are with it loaded
    start = time.time()
    first = None
    final: dict = {}
    with ollama("/api/chat", body) as response:
        for line in response:
            chunk = json.loads(line)
            if first is None and (chunk.get("message") or {}).get("content"):
                first = time.time() - start
            if chunk.get("done"):
                final = chunk
    tokens, nanos = final.get("eval_count", 0), final.get("eval_duration", 0) or 1
    loaded = json.loads(ollama("/api/ps", timeout=10).read()).get("models") or [{}]
    entry = next((m for m in loaded if m.get("name") == model or m.get("model") == model), loaded[0])
    size, vram = entry.get("size", 0) or 1, entry.get("size_vram", 0)
    card = None  # what the graphics card itself reports (Ollama's own figure is wrong for some models)
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=10,
            ).stdout.splitlines()[0]  # fmt: skip
            used, total = (int(v) for v in out.split(","))
            card = f"{used / 1024:.1f} of {total / 1024:.1f} GB"
        except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
            card = None
    return {
        "tokens_per_second": round(tokens / (nanos / 1e9), 1),
        "first_word_seconds": round(first or 0, 1),
        "load_seconds": load_seconds,
        "prompt_tokens": final.get("prompt_eval_count", 0),
        "graphics_memory_in_use": card or f"{size / 1e9:.1f} GB (Ollama's figure)",
        "gpu_percent": round(100 * vram / size),
    }


def sandbox_check(exercise: dict) -> dict:
    """Run one generated exercise in the Pyodide sandbox (scripts/sandbox_check.cjs, needs Node).
    Returns a dict with "solution_passes" and "starter_fails", and "error" when something went wrong."""
    node = shutil.which("node")
    if not node:
        return {"solution_passes": False, "starter_fails": False, "error": "node is not installed"}
    try:
        done = subprocess.run(
            [node, str(ROOT / "scripts" / "sandbox_check.cjs")],
            input=json.dumps(exercise), capture_output=True, text=True, encoding="utf-8", timeout=45,
        )  # fmt: skip
        return json.loads(done.stdout)
    except subprocess.TimeoutExpired:
        return {"solution_passes": False, "starter_fails": False, "error": "time limit (infinite loop?)"}
    except ValueError:
        return {"solution_passes": False, "starter_fails": False, "error": "the sandbox gave no result"}


def measure_exercises(count: int) -> dict:
    """Generate `count` exercises (the first ones of EXERCISE_PLAN) and count the ones that work:
    the solution passes the tests and the starter does not."""
    working, details, seconds = 0, [], []
    for lesson_id, level in EXERCISE_PLAN[:count]:
        start = time.time()
        result = generate_exercise(CONTENT.lesson(lesson_id), level)
        seconds.append(time.time() - start)
        if "error" in result:
            details.append({"lesson": lesson_id, "ok": False, "why": result["error"][:160]})
            continue
        check = sandbox_check(result["exercise"])
        ok = bool(check.get("solution_passes") and check.get("starter_fails"))
        working += ok
        why = "" if ok else (check.get("error") or "the starter already passes the tests")
        details.append({"lesson": lesson_id, "ok": ok, "title": result["exercise"]["title"], "why": why[:160]})
    return {"working": working, "of": count, "seconds_each": round(statistics.mean(seconds), 1), "details": details}


def measure_pointing() -> dict:
    """Ask each question of POINT_CASES and check the [POINT:id:label] tags in the reply: one to three tags,
    only IDs from the list of targets, and at least one of the expected IDs."""
    good, details = 0, []
    for targets, question, expected in POINT_CASES:
        system = tutor.build_system("tutor", None, None)
        system.append({"type": "text", "text": f"{POINT_RULES}\n<targets>\n{targets}\n</targets>"})
        text = reply_text(system, question)
        ids = [m.group(1) for m in POINT_RE.finditer(text)]
        known = {line.split(":", 1)[0] for line in targets.splitlines()}
        ok = bool(ids) and all(i in known for i in ids) and bool(set(ids) & expected) and len(ids) <= 3
        good += ok
        details.append({"question": question, "pointed": ids, "ok": ok})
    return {"correct": good, "of": len(POINT_CASES), "details": details}


def measure_grading() -> dict:
    """Let the model grade the prepared answers. Counts the replies with a readable score and the scores inside
    the band of their answer (BANDS), and checks that the mean scores are in the order strong > medium > poor."""
    scores: dict[str, list[float]] = {"strong": [], "medium": [], "poor": []}
    in_band = parsed = 0
    for band, answer in GRADING_ANSWERS:
        text = reply_text(
            tutor.build_system("review", None, GRADING_TASK), f'Grade my answer. Start with a line "Score: N/10".\n\n{answer}'
        )
        match = SCORE_RE.search(text)
        if not match:
            continue
        parsed += 1
        score = float(match.group(1))
        scores[band].append(score)
        low, high = BANDS[band]
        in_band += low <= score <= high
    means = {band: round(statistics.mean(values), 1) if values else None for band, values in scores.items()}
    ordered = all(v is not None for v in means.values()) and means["strong"] > means["medium"] > means["poor"]  # type: ignore[operator]
    return {"parsed": parsed, "in_band": in_band, "of": len(GRADING_ANSWERS), "means": means, "right_order": ordered}


def _captured_prompt(mode: str, chat: list[dict], lesson: dict | None, context: str | None, targets: list[dict]) -> dict:
    """What the app would send for this question, without sending it."""
    sent: dict = {}
    real = llm.stream_chat
    llm.stream_chat = lambda feature, label, system, messages, temperature=None: (  # type: ignore[assignment]
        sent.update(system=llm.flatten(system), messages=messages) or iter(())
    )
    try:
        list(tutor.stream_reply(mode, chat, lesson, context, targets))
    finally:
        llm.stream_chat = real  # type: ignore[assignment]
    return sent


def measure_long() -> dict:
    """The hard cases for a small window, through the same code path as the app's tutor."""
    ask = lambda question: [{"role": "user", "content": question}]  # noqa: E731
    right, details = 0, []
    for lesson_id, question, groups in LONG_CASES:
        text = "".join(tutor.stream_reply("tutor", ask(question), CONTENT.lesson(lesson_id), None)).lower()
        ok = all(any(word in text for word in group) for group in groups)
        right += ok
        details.append({"question": question, "ok": ok, "reply": text[:200]})

    # The largest prompt the app can build: the longest lesson, the learner's code, a long chat, 40 things to point at.
    lesson = CONTENT.lesson(PROJECTS + "04-project-3-agent-with-guardrails")
    context = "Exercise: The agent loop with guardrails\n" + "result.append(handlers[name](**input))  # my code\n" * 60
    chat: list[dict] = []
    for i in range(8):
        chat.append({"role": "user", "content": f"Question {i}: " + "why does this step fail? " * 20})
        chat.append({"role": "assistant", "content": "Check the loop and the list of results. " * 30})
    chat += [
        {"role": "user", "content": "Remember this for later: my project code name is BLUE HERON."},
        {"role": "assistant", "content": "OK. I will remember it."},
        {"role": "user", "content": "Which limits must every agent task have?"},
        {"role": "assistant", "content": "A maximum number of steps and a maximum cost per task."},
        {"role": "user", "content": "What is my project code name? Answer in one sentence."},
    ]
    targets = [{"id": f"code-line-{i}", "what": "`    result.append(handlers[name](**input))`"} for i in range(40)]
    sent = _captured_prompt("tutor", chat, lesson, context, targets)
    body = llm._local_body(sent["system"], sent["messages"], stream=False)
    body["options"]["num_predict"] = 1
    prompt_tokens = json.loads(ollama("/api/chat", body).read()).get("prompt_eval_count", 0)
    room = config.local_context() - config.local_max_tokens()
    recall = "".join(tutor.stream_reply("tutor", chat, lesson, context, targets))
    return {
        "answers": right,
        "of": len(LONG_CASES),
        "prompt_tokens": prompt_tokens,
        "room": room,
        "fits": 0 < prompt_tokens <= room,
        "remembers": "heron" in recall.lower() and "cut off at the length limit" not in recall,
        "details": details,
    }


def overall(r: dict) -> float:
    """0-100. Exercises that work matter most; then honest grading, pointing, speed and the long cases."""
    exercises = r["exercises"]["working"] / max(1, r["exercises"]["of"])
    grading = r["grading"]["in_band"] / r["grading"]["of"] * (1.0 if r["grading"]["right_order"] else 0.5)
    pointing = r["pointing"]["correct"] / r["pointing"]["of"]
    speed = min(1.0, r["speed"]["tokens_per_second"] / 40) * (1.0 if r["speed"]["gpu_percent"] >= 95 else 0.5)
    if "long" not in r:  # a result saved before this measurement existed
        return round(100 * (0.40 * exercises + 0.25 * grading + 0.20 * pointing + 0.15 * speed), 1)
    long = 0.6 * r["long"]["answers"] / r["long"]["of"] + 0.25 * r["long"]["fits"] + 0.15 * r["long"]["remembers"]
    return round(100 * (0.35 * exercises + 0.25 * grading + 0.15 * pointing + 0.15 * speed + 0.10 * long), 1)


# ---------- main ----------


def bench(model: str, exercises: int) -> dict:
    """Run every measurement for one model and print each result. Returns the results with the overall score.
    The model is unloaded at the end."""
    os.environ["LOCAL_MODEL"] = model
    print(f"\n=== {model}", flush=True)
    result: dict = {"model": model}
    for name, measure in (
        ("speed", lambda: measure_speed(model)),
        ("pointing", measure_pointing),
        ("grading", measure_grading),
        ("long", measure_long),
        ("exercises", lambda: measure_exercises(exercises)),
    ):
        start = time.time()
        result[name] = measure()
        short = {k: v for k, v in result[name].items() if k != "details"}
        print(f"  {name:10} {short}  ({time.time() - start:.0f}s)", flush=True)
    result["score"] = overall(result)
    unload(model)
    return result


def write_env(model: str) -> None:
    """Set LOCAL_MODEL in the project's .env file. Every other line stays."""
    path = ROOT / ".env"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    lines = [line for line in lines if not line.startswith("LOCAL_MODEL=")] + [f"LOCAL_MODEL={model}"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """Test each model given on the command line, print the table (best first) and save the results
    to data/bench_local.json. With --write, the best model goes into .env."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("models", nargs="+", help="Ollama model names, for example qwen3.5:9b")
    parser.add_argument("--exercises", type=int, default=6, help="exercises to generate per model (1-6)")
    parser.add_argument("--write", action="store_true", help="write the best model to .env as LOCAL_MODEL")
    args = parser.parse_args()
    # Every feature uses the local model in this run, also when .env sends a feature to another backend.
    os.environ.update({"AI_BACKEND": "local"})
    for feature in llm.FEATURES:
        os.environ.pop(f"AI_BACKEND_{feature.upper()}", None)

    results = []
    with tempfile.TemporaryDirectory(prefix="fde-bench-") as scratch:
        config.DATA_DIR = Path(scratch)  # keep benchmark calls out of your real usage file
        for model in args.models:
            try:
                results.append(bench(model, max(1, min(6, args.exercises))))
            except Exception as exc:  # one model that fails must not lose the results of the others
                print(f"  could not test {model}: {exc}")

    if not results:
        sys.exit("No model could be tested. Is Ollama running, and are the models downloaded?")
    results.sort(key=lambda r: r["score"], reverse=True)
    print(
        "\nmodel                 score  tok/s  first word  on GPU  exercises  pointing  long lessons and chats        grading (strong/medium/poor)"
    )
    for r in results:
        s, e, p, g, lo = r["speed"], r["exercises"], r["pointing"], r["grading"], r["long"]
        long = (
            f"{lo['answers']}/{lo['of']}, {'fits' if lo['fits'] else 'TOO LONG'}, {'recalls' if lo['remembers'] else 'forgets'}"
        )
        means = "/".join(str(g["means"][b]) for b in ("strong", "medium", "poor"))
        print(
            f"{r['model']:20} {r['score']:6} {s['tokens_per_second']:6} {s['first_word_seconds']:9}s {s['gpu_percent']:6}% "
            f"{e['working']:>5}/{e['of']:<4} {p['correct']:>5}/{p['of']:<3}   {long:<29} {g['in_band']}/{g['of']} in band, {means}"
            f"{'' if g['right_order'] else ' (wrong order)'}"
        )
    REAL_DATA_DIR.mkdir(exist_ok=True)
    (REAL_DATA_DIR / "bench_local.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nBest on this computer: {results[0]['model']}  (details: data/bench_local.json)")
    if args.write:
        write_env(results[0]["model"])
        print("Written to .env as LOCAL_MODEL. Set AI_BACKEND=local (or per feature) and restart the app.")


if __name__ == "__main__":
    main()
