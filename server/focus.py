"""Make a lesson fit a small model's window: keep the parts that matter for this question.

A local model sees a few thousand tokens at once. A long lesson, the learner's code, the chat and
the reply do not all fit, and text that does not fit is cut off without a warning. So for a local
model the app (1) works out how much room each part can have, and (2) sends the sections of the
lesson that match the question, not the first N characters.
"""

from __future__ import annotations

import re

from server import config

BLOCK_RE = re.compile(r"^:::(\w+)[ \t]*(.*?)\n(.*?)^:::[ \t]*$", re.S | re.M)
HEADING_RE = re.compile(r"^#{1,3} +(.+)$", re.M)
ID_RE = re.compile(r"\s*\{#[a-z0-9-]+\}\s*$")
WORD_RE = re.compile(r"[a-z_][a-z0-9_]{2,}")
STOP = frozenset(
    WORD_RE.findall(
        "the and for you your with this that what why how does not can are was from have has but when then than into "
        "its use used using one two get give make made want need know more most some any all each also only just "
        "about there here will would should could please explain show tell lesson exercise question answer code"
    )
)
CHARS_PER_TOKEN = 3  # a careful estimate: code and symbols need more tokens than plain text


def words(text: str) -> set[str]:
    """The words used to match a question to a lesson piece: lower case, 3 or more characters, no common words (STOP)."""
    return {w for w in WORD_RE.findall(text.lower()) if w not in STOP}


def split(raw: str) -> list[dict]:
    """The lesson as pieces in order: text sections (cut at headings) and ::: blocks.
    Each piece is {"kind", "title", "text"}; kind is "text" or the block kind."""
    pieces: list[dict] = []

    def add_text(text: str) -> None:
        """Add the text between two blocks as one piece per heading. Text before the first heading is a piece too."""
        starts = [m.start() for m in HEADING_RE.finditer(text)]
        if not starts or starts[0] != 0:
            starts.insert(0, 0)
        for begin, end in zip(starts, [*starts[1:], len(text)], strict=True):
            part = text[begin:end].strip()
            if part:
                heading = HEADING_RE.match(part)
                pieces.append({"kind": "text", "title": heading.group(1).strip() if heading else "", "text": part})

    at = 0
    for block in BLOCK_RE.finditer(raw):
        add_text(raw[at : block.start()])
        pieces.append({"kind": block.group(1), "title": ID_RE.sub("", block.group(2)).strip(), "text": block.group(0)})
        at = block.end()
    add_text(raw[at:])
    return pieces


def without_solution(block_text: str) -> str:
    """A ::: block with its reference solution removed (less text, and nothing to leak)."""
    head, mark, _ = block_text.partition("\n--- solution ---")
    return head + "\n:::" if mark else block_text


def focus_lesson(raw: str, query: str, budget: int) -> str:
    """The lesson in at most about `budget` characters. All of it when it fits; otherwise the
    introduction and the pieces that match `query` best, in lesson order, with one line for
    each piece that was left out. Only the block the query names keeps its solution."""
    pieces = split(raw)
    asked = words(query)
    lowered = " ".join(query.lower().split())
    for i, piece in enumerate(pieces):
        title = " ".join(piece["title"].lower().split())
        named = len(title) >= 4 and title in lowered and piece["kind"] != "text"
        piece["score"] = (
            (50 if named else 0)
            + 3 * len(asked & words(piece["title"]))
            + len(asked & words(piece["text"]))
            + (0.5 if piece["kind"] == "text" else 0)  # with no match, explanations before practice blocks
        )
        if not named:
            piece["text"] = without_solution(piece["text"])
        piece["at"] = i
    if sum(len(p["text"]) + 2 for p in pieces) <= budget:
        return "\n\n".join(p["text"] for p in pieces)

    keep: dict[int, str] = {}
    left = budget
    note_room = budget // 5
    if pieces and pieces[0]["kind"] == "text":  # the title and introduction say what the lesson is about
        intro = pieces[0]["text"]
        share = budget if len(pieces) == 1 else max(200, budget // 4)  # a lesson with no headings is one piece
        keep[0] = intro if len(intro) <= share else intro[:share] + "\n[...]"
        left -= len(keep[0])
    for piece in sorted(pieces, key=lambda p: (-p["score"], p["at"])):
        if piece["at"] in keep:
            continue
        note = min(60 * (len(pieces) - len(keep)), budget // 5)  # room for the "left out" lines
        if len(piece["text"]) <= left - note:
            keep[piece["at"]] = piece["text"]
            left -= len(piece["text"])
        elif len(keep) <= 1 and left - note > 400:  # the best match alone is too long: send its start
            keep[piece["at"]] = piece["text"][: left - note] + "\n[...]"
            left = note
    out: list[str] = []
    notes = 0
    for piece in pieces:
        if piece["at"] in keep:
            out.append(keep[piece["at"]])
        elif piece["title"]:
            notes += 1
            if notes * 60 <= max(note_room, 60):  # in a small budget, only the first few are named
                name = "section" if piece["kind"] == "text" else piece["kind"]
                out.append(f"[Not shown here: {name} '{piece['title'][:50]}']")
    return "\n\n".join(out)


def for_generation(raw: str, budget: int) -> str:
    """The lesson for writing a new exercise: the explanations, and each existing exercise as its
    title and task only (to match the level and to not repeat it). No tests, solutions, quizzes or cards."""
    out = []
    for piece in split(raw):
        if piece["kind"] == "text":
            out.append(piece["text"])
        elif piece["kind"] == "exercise":
            task = piece["text"].split("\n--- ", 1)[0].split("\n", 1)[-1].strip()
            out.append(f"Existing exercise '{piece['title']}': {task[:300]}")
    return "\n\n".join(out)[:budget]


def local_room(reserved_chars: int = 0) -> int:
    """Characters of prompt a local model can take, after the reply and `reserved_chars` have their place."""
    window = config.local_context()
    reply = min(config.local_max_tokens(), window // 3)
    return max(1500, (window - reply - 200) * CHARS_PER_TOKEN - reserved_chars)


def trim_history(messages: list[dict], budget: int) -> list[dict]:
    """The newest turns that fit in `budget` characters. The newest message always stays
    (shortened in the middle if it alone is too long). The result starts with a user turn."""
    if not messages:
        return messages
    budget = max(budget, 200)
    last = dict(messages[-1])
    if len(last["content"]) > budget:
        half = budget // 2
        last["content"] = last["content"][:half] + "\n[... shortened ...]\n" + last["content"][-half:]
    kept = [last]
    used = len(last["content"])
    # The opening exchange (in a mock: the problem statement) stays when it fits in a third of the budget.
    head: list[dict] = []
    if len(messages) > 3 and messages[0]["role"] == "user" and messages[1]["role"] == "assistant":
        size = len(messages[0]["content"]) + len(messages[1]["content"])
        if used + size <= budget and size <= budget // 3:
            head, used = messages[:2], used + size
    rest = messages[len(head) : -1]
    for message in reversed(rest):
        if used + len(message["content"]) > budget:
            break
        kept.insert(0, message)
        used += len(message["content"])
    while len(kept) > 1 and kept[0]["role"] != "user":
        kept = kept[1:]
    return head + kept  # kept starts with a user turn, so the turns still alternate after the opening
