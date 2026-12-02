"""Small-model tuning: the lesson is cut to what the question needs, and the prompt fits the window."""

from server import focus, generate, llm, tutor

LESSON = (
    "# Loops\n\nA loop repeats work.\n\n"
    "## The for loop\n\n" + "A for loop visits each item of a list. " * 40 + "\n\n"
    "## The while loop\n\n" + "A while loop repeats until its condition is false. Beware of the infinite zebra. " * 30 + "\n\n"
    ":::exercise Sum the list\nWrite `total(nums)`.\n--- starter ---\ndef total(nums):\n    pass\n"
    "--- tests ---\nassert total([1, 2]) == 3\n--- solution ---\ndef total(nums):\n    return sum(nums)\n:::\n\n"
    ":::exercise Count down {#count-down}\nWrite `down(n)`.\n--- starter ---\ndef down(n):\n    pass\n"
    "--- tests ---\nassert down(2) == [2, 1]\n--- solution ---\ndef down(n):\n    return list(range(n, 0, -1))\n:::\n\n"
    ":::cards Loops\nWhat repeats work? :: A loop.\n:::\n"
)


def test_split_finds_sections_and_blocks():
    pieces = focus.split(LESSON)
    assert [(p["kind"], p["title"]) for p in pieces] == [
        ("text", "Loops"),
        ("text", "The for loop"),
        ("text", "The while loop"),
        ("exercise", "Sum the list"),
        ("exercise", "Count down"),  # the {#id} is not part of the title
        ("cards", "Loops"),
    ]


def test_a_lesson_that_fits_is_sent_whole_but_without_solutions():
    text = focus.focus_lesson(LESSON, "what is a loop?", 50000)
    assert "## The for loop" in text and "## The while loop" in text and ":::cards Loops" in text
    assert "assert total([1, 2]) == 3" in text
    assert "return sum(nums)" not in text and "--- solution ---" not in text


def test_the_named_exercise_keeps_its_solution():
    text = focus.focus_lesson(LESSON, "Give me a hint.\nExercise: Count down\nWrite `down(n)`.", 50000)
    assert "return list(range(n, 0, -1))" in text  # the tutor needs it to give a correct hint
    assert "return sum(nums)" not in text


def test_a_long_lesson_is_cut_to_the_matching_section():
    text = focus.focus_lesson(LESSON, "Why does my while loop never stop? Is it the zebra?", 4000)
    assert len(text) <= 4000
    assert text.startswith("# Loops")  # the introduction stays
    assert "infinite zebra" in text  # the section the question is about, although it is not the first
    assert "A for loop visits" not in text
    assert "[Not shown here: section 'The for loop']" in text  # the model knows what it cannot see
    order = [text.index("# Loops"), text.index("[Not shown here: section 'The for loop']"), text.index("## The while loop")]
    assert order == sorted(order)  # lesson order is kept


def test_one_section_longer_than_the_budget_is_shortened():
    text = focus.focus_lesson("# T\n\nIntro.\n\n## Big\n\n" + "word " * 5000, "big", 2000)
    assert "## Big" in text and len(text) <= 2100


def test_lesson_for_generation_has_tasks_but_no_tests_or_solutions():
    text = focus.for_generation(LESSON, 50000)
    assert "## The for loop" in text
    assert "Existing exercise 'Sum the list': Write `total(nums)`." in text
    assert "assert" not in text and "return sum" not in text and "cards" not in text
    assert len(focus.for_generation(LESSON, 300)) == 300


def test_trim_history_keeps_the_newest_turns():
    chat = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"{i}" * 100} for i in range(9)]
    kept = focus.trim_history(chat, 350)
    assert [m["content"][0] for m in kept] == ["6", "7", "8"]
    assert kept[0]["role"] == "user"
    kept = focus.trim_history(chat, 250)  # "7", "8" fit, but the list must start with the learner
    assert [m["content"][0] for m in kept] == ["8"]
    long = focus.trim_history([{"role": "user", "content": "a" * 500 + "b" * 500}], 200)
    assert len(long) == 1 and long[0]["content"].startswith("a" * 100) and long[0]["content"].endswith("b" * 100)
    assert len(chat[-1]["content"]) == 100  # the caller's list is not changed


def test_local_prompt_always_fits_the_window(monkeypatch):
    monkeypatch.setenv("AI_BACKEND", "local")
    monkeypatch.setenv("LOCAL_CONTEXT", "4096")
    monkeypatch.setenv("LOCAL_MAX_TOKENS", "1000")
    monkeypatch.delenv("AI_BACKEND_TUTOR", raising=False)
    sent: dict = {}

    def fake(feature, label, system, messages, temperature=None):
        sent.update(system=llm.flatten(system), messages=messages, temperature=temperature)
        return iter(())

    monkeypatch.setattr(llm, "stream_chat", fake)
    lesson = {"title": "Loops", "raw": LESSON * 6}
    chat = []
    for i in range(10):
        chat += [{"role": "user", "content": f"q{i} " + "why? " * 150}, {"role": "assistant", "content": "because " * 200}]
    chat.append({"role": "user", "content": "Is it the infinite zebra?"})
    targets = [{"id": f"code-line-{i}", "what": "`x = 1`"} for i in range(45)]
    list(tutor.stream_reply("tutor", chat, lesson, "my code\n" * 800, targets))
    size = len(sent["system"]) + sum(len(m["content"]) for m in sent["messages"])
    assert size <= (4096 - 1000) * focus.CHARS_PER_TOKEN  # the reply has its place too
    assert sent["messages"][-1]["content"] == "Is it the infinite zebra?"
    assert sent["messages"][0]["role"] == "user"
    assert "infinite zebra" in sent["system"]  # the matching section, not the start of the lesson
    assert "<targets>" in sent["system"] and "<context>" in sent["system"]
    assert sent["temperature"] is None

    list(tutor.stream_reply("review", chat[-1:], None, "Task: explain loops"))
    assert sent["temperature"] == 0.2 and "Score: N/10" in sent["system"]  # grading: steady and in a fixed format


def test_api_prompt_is_unchanged_by_the_tuning(monkeypatch):
    monkeypatch.setenv("AI_BACKEND", "api")
    for name in ("AI_BACKEND_TUTOR", "AI_BACKEND_GRADING"):
        monkeypatch.delenv(name, raising=False)
    sent: dict = {}
    monkeypatch.setattr(
        llm, "stream_chat", lambda feature, label, system, messages, **more: sent.update(system=system, more=more) or iter(())
    )
    list(tutor.stream_reply("review", [{"role": "user", "content": "grade"}], {"title": "Loops", "raw": LESSON}, "x"))
    assert LESSON in sent["system"][0]["text"]  # the whole lesson, as before: it is cached
    assert sent["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert sent["more"] == {} and "Score: N/10" not in llm.flatten(sent["system"])


def test_schema_problems():
    schema = generate.EXERCISE_TOOL["input_schema"]
    good = {k: "x" for k in schema["required"]}
    assert llm.schema_problems(good, schema) == []
    assert llm.schema_problems({**good, "tests": 5}, schema) == ["'tests' must be string"]
    assert llm.schema_problems({**good, "extra": "x"}, schema) == ["reply has an unknown field 'extra'"]
    missing = dict(good)
    del missing["hint"]
    assert llm.schema_problems(missing, schema) == ["reply has no 'hint'"]
    assert llm.schema_problems([good], schema) == ["reply must be object"]
    nested = {
        "type": "object",
        "properties": {"n": {"type": "integer"}, "tags": {"type": "array", "items": {"enum": ["a", "b"]}}},
    }
    assert llm.schema_problems({"n": True, "tags": ["a", "c"]}, nested) == [
        "'n' must be integer",
        "'tags'[1] must be one of ['a', 'b']",
    ]


def test_local_json_reads_the_first_object_and_names_a_bad_reply(monkeypatch):
    import io
    import json

    import pytest

    monkeypatch.setenv("LOCAL_MODEL", "tiny")
    monkeypatch.setattr(llm, "local_capabilities", lambda model: [])
    content = {"text": '{"a": 1}\n{"a": 2}'}
    monkeypatch.setattr(
        llm.urllib.request,
        "urlopen",
        lambda request, timeout=0: io.BytesIO(json.dumps({"message": {"content": content["text"]}}).encode()),
    )
    assert llm.local_json("s", "u", {}) == {"a": 1}  # text after the object is ignored
    content["text"] = "Sure! Here it is"
    with pytest.raises(llm.BadReply, match="not valid JSON"):
        llm.local_json("s", "u", {})

    monkeypatch.setenv("AI_BACKEND_GENERATE", "local")
    good = {
        "title": "T",
        "prompt": "p",
        "starter": "def f():\n    pass",
        "tests": "assert f() == 1",
        "solution": "def f():\n    return 1",
        "hint": "h",
    }
    replies = iter(["not json at all", json.dumps(good)])
    monkeypatch.setattr(
        llm.urllib.request,
        "urlopen",
        lambda request, timeout=0: io.BytesIO(json.dumps({"message": {"content": next(replies)}}).encode()),
    )
    assert generate.generate_exercise(None, "same") == {"exercise": good}  # a bad reply is asked again, not shown as an error


def test_local_generation_uses_the_short_prompt_and_checks_the_schema(monkeypatch):
    monkeypatch.setenv("AI_BACKEND_GENERATE", "local")
    monkeypatch.setenv("LOCAL_MODEL", "tiny")
    good = {
        "title": "T",
        "prompt": "Write f.",
        "starter": "def f():\n    pass",
        "tests": "assert f() == 1",
        "solution": "def f():\n    return 1",
        "hint": "h",
    }
    replies = [{**good, "hint": None}, good]  # the first reply breaks the schema
    asked = []

    def fake(system, user, schema):
        asked.append(user)
        return replies[len(asked) - 1]

    monkeypatch.setattr(llm, "local_json", fake)
    result = generate.generate_exercise({"title": "Loops", "raw": LESSON}, "same")
    assert result == {"exercise": good}
    assert (
        "- tests: 4 to 6 lines" in asked[0] and '"additionalProperties"' not in asked[0]
    )  # a field list, not the schema as JSON
    assert "Existing exercise 'Sum the list'" in asked[0] and "return sum(nums)" not in asked[0]
    assert "'hint' must be string" in asked[1]  # the retry says what was wrong


def test_a_lesson_without_headings_uses_the_whole_budget():
    text = focus.focus_lesson("plain words " * 1000, "anything", 3000)
    assert 2900 <= len(text) <= 3010 and text.endswith("[...]")


def test_a_small_budget_is_not_spent_on_left_out_notes():
    raw = (
        "# T\n\nIntro.\n\n"
        + "".join(f"## Part {i}\n\n" + "filler " * 80 + "\n\n" for i in range(40))
        + "## Zebra\n\nThe zebra fact.\n"
    )
    text = focus.focus_lesson(raw, "zebra", 1500)
    assert "The zebra fact." in text and len(text) <= 1600
    assert text.count("[Not shown here") <= 5


def test_trim_history_with_a_tiny_budget_still_shortens():
    kept = focus.trim_history([{"role": "user", "content": "x" * 5000}], 0)
    assert len(kept[0]["content"]) < 300


def test_trim_history_keeps_the_opening_exchange_when_it_fits():
    chat = [{"role": "user", "content": "Start."}, {"role": "assistant", "content": "PROBLEM"}]
    for _ in range(20):
        chat += [{"role": "user", "content": "q" * 50}, {"role": "assistant", "content": "a" * 50}]
    chat.append({"role": "user", "content": "last"})
    kept = focus.trim_history(chat, 400)
    assert kept[0]["content"] == "Start." and kept[1]["content"] == "PROBLEM"
    assert kept[-1]["content"] == "last" and kept[2]["role"] == "user"
    assert sum(len(m["content"]) for m in kept) <= 400
    # An opening that is too long for a third of the budget is not kept.
    chat[1] = {"role": "assistant", "content": "P" * 300}
    assert focus.trim_history(chat, 400)[0]["content"] != "Start."
