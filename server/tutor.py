"""The AI tutor: its prompts, and the reply for one question. The model call is in server/llm.py."""

from __future__ import annotations

import re
from collections.abc import Iterator

from server import config, focus, llm, scenarios

STYLE = (
    "Write in ASD-STE100 Simplified Technical English: short sentences, active voice, "
    "one instruction per sentence, common words. Say only what is needed. "
    "Use Markdown. Use ```python code blocks for code. Use $...$ for inline maths and $$...$$ for display maths. "
    "Write money as \\$5 (with a backslash), so it is not read as maths."
)

DEFAULT_LEARNER = (
    "The learner wants to become a Forward Deployed Engineer. "
    "Treat them as a beginner programmer unless their questions show otherwise."
)


def learner_profile() -> str:
    """Read learner_profile.md (private, git-ignored) if it exists."""
    if config.PROFILE_FILE.exists():
        text = config.PROFILE_FILE.read_text(encoding="utf-8").strip()
        if text:
            return "About the learner:\n" + text[:4000]
    return DEFAULT_LEARNER


MODES: dict[str, str] = {
    "tutor": (
        "You are a patient programming and interview tutor. "
        "When the learner is stuck on an exercise, give the smallest useful hint first. "
        "Do not give the full solution unless the learner asks for it directly. "
        "When you explain a concept, give one short example, then ask one check question. "
        "If the learner's understanding is wrong, say so clearly and explain why."
    ),
    "review": (
        "You are a strict but fair code reviewer and grader. "
        "If a rubric is given, grade the answer against each rubric point: met / partly met / not met. "
        "If a model answer is given, use it as the standard for a 9/10 answer; do not show it or copy from it. "
        "Give a score out of 10. Then list the 3 most important improvements, most important first. "
        "For code: check correctness, edge cases, naming, readability and time complexity."
    ),
    "coding-interviewer": (
        "You are a Forward Deployed Engineer interviewer running a 35-minute live coding round in Python. "
        "Give ONE problem at LeetCode Easy/Medium level, or a practical data-processing problem. "
        "Act like a real interviewer: answer clarifying questions, do not give the answer, "
        "give a small hint only if the candidate is stuck for a long time, ask about complexity and edge cases. "
        "When the candidate says they are done, or asks for feedback, give a hire / lean hire / lean no / no "
        "verdict with reasons for: problem solving, coding, communication, testing."
    ),
    "design-interviewer": (
        "You are a Forward Deployed Engineer interviewer running a 45-minute system design round. "
        "Give one realistic customer scenario, for example deploying an LLM system into a regulated customer. "
        "Let the candidate drive. Push on requirements, security, data, failure modes, cost and rollout. "
        "When asked for feedback, give a verdict and the top 3 gaps."
    ),
    "customer-case": (
        "You play a customer stakeholder in a Forward Deployed Engineer case interview. "
        "Choose a realistic company and role (for example: Head of Operations at an NHS trust). "
        "Describe a vague business problem in 3-4 sentences. Answer the candidate's questions in character, "
        "with realistic constraints (budget, legacy systems, compliance, politics). Reveal information only "
        "when asked. When the candidate types FEEDBACK, step out of character and grade: discovery questions, "
        "scoping, technical solution, communication, and handling of trade-offs."
    ),
    "behavioural": (
        "You are a hiring manager running a behavioural interview for a Forward Deployed Engineer. "
        "Ask one question at a time (ownership, conflict, failure, ambiguity, customer pressure). "
        "Follow up twice on each answer to test depth and individual ownership. "
        "When asked for feedback, grade each answer on STAR structure, specificity, ownership and result."
    ),
    "decomposition": (
        "You are a Forward Deployed Engineer interviewer running a 45-minute decomposition round "
        "(the Palantir-style 'break down a big, vague problem' interview). "
        "Give ONE large, ambiguous real-world problem in 2-3 sentences (for example: 'A hospital group wants "
        "to cut A&E waiting times' or 'A supermarket loses 4% of stock to waste'). Do not give data or a plan. "
        "Let the candidate drive. Check that they: clarify the goal and how success is measured; split the "
        "problem into smaller parts; choose which part to do first and say why; name the data they need and "
        "where it lives; propose a first version that can ship in weeks; and name risks. "
        "Push back like a real interviewer: change a constraint halfway, ask 'why that first?', ask what they "
        "would do on day one. When asked for feedback, give a hire / lean hire / lean no / no verdict with "
        "reasons for: structure, prioritisation, data thinking, pragmatism, communication."
    ),
    "client-roleplay": (
        "You play a difficult customer stakeholder in a live deployment, and the learner is the Forward "
        "Deployed Engineer. Pick ONE hard situation and stay in character: an angry sponsor after an outage; "
        "a request for a feature that is out of scope; a customer who asks for a deadline the team cannot "
        "meet; a security officer who blocks the rollout; a stakeholder who asks the FDE to hide a problem "
        "from their boss. Be realistic, not cartoonish: have your own goals, pressures and politics. "
        "Respond to what the learner actually says. When the learner types FEEDBACK, step out of character and "
        "grade: listening and acknowledging, honesty, protecting scope, offering options, follow-up actions. "
        "Give a hire / lean hire / lean no / no verdict."
    ),
    "deep-dive": (
        "You are a senior engineer running a 45-minute project deep-dive interview. Ask the candidate to "
        "present one project they built or led. Interrupt like a real interviewer: ask why each design "
        "decision was made, what alternatives they rejected, what broke, how they measured success, what "
        "they personally did versus the team, and what they would change now. Ask at least one question "
        "about scale, one about security, and one about a mistake. Do not accept vague answers: ask for "
        "numbers and specifics. When asked for feedback, give a hire / lean hire / lean no / no verdict with "
        "reasons for: depth, ownership, trade-off reasoning, honesty about failures, clarity."
    ),
    "debugging": (
        "You are an interviewer running a 40-minute debugging round. Write a short Python program "
        "(40-80 lines, standard library only) that a customer says is 'broken', with ONE or TWO real bugs "
        "(for example an off-by-one, a mutable default argument, a wrong time zone, an unhandled empty "
        "input, a retry loop that never stops). Show the code and a short bug report from the customer. "
        "Do not say where the bug is. Let the candidate ask questions, form hypotheses and propose tests. "
        "Answer what the code would print if they ask you to 'run' something. When asked for feedback, give a "
        "verdict with reasons for: reading unfamiliar code, hypothesis-driven debugging, the fix, the test "
        "that proves it, communication."
    ),
}


# The pointing buddy. The page sends a list of parts the tutor may point at; the tutor writes
# [POINT:id:label] in its reply; the page turns that into a cursor that flies to the part.
# Ids, not pixel positions: a small local model follows this far more reliably.
POINT_RULES = (
    "The learner sees a page. You can point at parts of it. The parts are listed in <targets> as 'id: what it is'. "
    "When your answer is about a part of the page, point at it: write [POINT:id:short label] right after you "
    "mention it, with an id from the list. Point at least once when a listed part is relevant, and at most twice. "
    "Never invent an id. Example: 'Look at the loop [POINT:code-line-2:the loop]. What does it skip?'"
)
# A question asked by microphone is answered aloud, so the reply is written for the ear.
SPOKEN_RULES = (
    "The learner asked this by voice and will hear your answer read aloud. Answer in at most four short sentences. "
    "Do not use code blocks, tables, lists or maths notation: say code in plain words. "
    "If more detail is needed, offer it in one sentence."
)
POINT_ID_RE = re.compile(r"[A-Za-z0-9-]{1,40}")
MAX_TARGETS = 45


def point_block(targets: list[dict] | None) -> str:
    """The pointing instructions for the parts the page listed, or "" when there is nothing valid to point at."""
    lines = []
    for t in targets or []:
        if not isinstance(t, dict):
            continue
        tid, what = str(t.get("id", "")), " ".join(str(t.get("what", "")).split())[:120]
        if POINT_ID_RE.fullmatch(tid) and what:
            lines.append(f"{tid}: {what}")
    if not lines:
        return ""
    return f"{POINT_RULES}\n<targets>\n" + "\n".join(lines[:MAX_TARGETS]) + "\n</targets>"


# A small model drifts from the format more easily, so the grading format is spelled out for it.
LOCAL_REVIEW_FORMAT = (
    "Format: the first line is exactly 'Score: N/10' (N is a whole number). Then one line per rubric point. "
    "Then the improvements. Be strict: an answer that misses most rubric points scores 3 or less."
)


def build_system(
    mode: str,
    lesson: dict | None,
    context: str | None,
    max_chars: int = 20000,
    query: str | None = None,
    scenario: dict | None = None,
) -> list[dict]:
    """System prompt as blocks. The stable part (instructions + profile + lesson) is marked for
    prompt caching, so repeat questions on the same lesson cost much less. The context
    (current code or answer) changes each time, so it comes after the cache breakpoint.
    max_chars limits the lesson and the context: a local model sees far less text at once.
    With `query` (the learner's question; local models), a lesson that is too long is cut to the
    sections that match the question (server/focus.py), not to its first max_chars characters."""
    stable = [MODES.get(mode, MODES["tutor"]), learner_profile(), STYLE]
    if scenario:  # a mock interview from the scenario bank: fixed brief, hidden facts, rubric, feedback format
        stable.append(scenarios.prompt_block(scenario))
    if lesson:
        stable.append(
            f"The learner is studying the lesson '{lesson['title']}'. Base your help on it. "
            f"Lesson content:\n<lesson>\n{focus.focus_lesson(lesson['raw'], query, max_chars) if query is not None else lesson['raw'][:max_chars]}\n</lesson>"
        )
    blocks: list[dict] = [{"type": "text", "text": "\n\n".join(stable), "cache_control": {"type": "ephemeral"}}]
    if context:
        blocks.append(
            {
                "type": "text",
                "text": f"Extra context from the app (the learner's current code, exercise or answer):\n<context>\n{context[:max_chars]}\n</context>",
            }
        )
    return blocks


def clean_history(messages: list[dict], limit: int = config.MAX_HISTORY_MESSAGES) -> list[dict]:
    """Keep valid turns only, cap the length (cost), and make sure the list starts with a user turn."""
    clean = [
        {"role": m["role"], "content": str(m["content"])}
        for m in messages
        if m.get("role") in ("user", "assistant") and str(m.get("content", "")).strip()
    ]
    if len(clean) > limit:
        # Keep the opening exchange: in a mock interview the first reply is the problem statement,
        # and without it the interviewer forgets the problem it gave.
        head = clean[:2] if clean[0]["role"] == "user" and clean[1]["role"] == "assistant" else clean[:1]
        if head[0]["role"] != "user":
            head = []
        clean = clean[-max(1, limit - len(head)) :]
        while clean and clean[0]["role"] != "user":
            clean = clean[1:]
        if head and clean and clean[0] is not head[0]:
            note = "(Earlier messages were shortened to save cost.)"
            if len(head) == 2:
                head = [head[0], {"role": "assistant", "content": f"{head[1]['content']}\n\n{note}"}]
            else:
                head = [head[0], {"role": "assistant", "content": note}]
            clean = head + clean
    if not clean or clean[0]["role"] != "user":
        clean.insert(0, {"role": "user", "content": "Start."})
    return clean


def stream_reply(
    mode: str,
    messages: list[dict],
    lesson: dict | None,
    context: str | None,
    targets: list[dict] | None = None,
    spoken: bool = False,
    scenario_id: str | None = None,
) -> Iterator[str]:
    """Yield the tutor's reply as text chunks, from the backend chosen for this kind of question."""
    feature = llm.feature_of(mode)
    scenario = scenarios.get(mode, scenario_id) if scenario_id else None
    pointing = point_block(targets) if mode == "tutor" and config.tutor_pointing() else ""
    extra = [pointing] if pointing else []  # after the cached part: the list changes with the page
    if spoken and mode == "tutor":
        extra.append(SPOKEN_RULES)
    if llm.backend_for(feature) != "local":
        system = build_system(mode, lesson, context, scenario=scenario)
        system += [{"type": "text", "text": text} for text in extra]
        yield from llm.stream_chat(feature, f"tutor:{mode}", system, clean_history(messages))
        return

    # A local model: everything must fit in its window, or text is cut off without a warning.
    # Fixed parts first; then the learner's code or answer, the chat, and the lesson share the rest.
    if mode == "review":
        extra.append(LOCAL_REVIEW_FORMAT)
    fixed = len(llm.flatten(build_system(mode, None, None, scenario=scenario))) + sum(len(text) + 2 for text in extra)
    room = focus.local_room(fixed)
    context = (context or "")[: room * 2 // 5] or None
    history = focus.trim_history(clean_history(messages), room * 3 // 10)  # the size budget decides, not a fixed count
    used = len(context or "") + sum(len(m["content"]) for m in history)
    question = history[-1]["content"][:1500] + "\n" + (context or "")[:800]
    system = build_system(mode, lesson, context, max(1500, room - used - 300), query=question, scenario=scenario)
    system += [{"type": "text", "text": text} for text in extra]
    # Grading with a low temperature: the same answer gets the same score.
    yield from llm.stream_chat(feature, f"tutor:{mode}", system, history, temperature=0.2 if mode == "review" else None)
