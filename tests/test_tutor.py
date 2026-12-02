from datetime import date

from server import config, llm, tutor, usage
from server.tutor import build_system, clean_history


def test_system_prompt_marks_stable_part_for_caching():
    blocks = build_system("tutor", {"title": "Loops", "raw": "# Loops"}, "my code")
    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "<lesson>" in blocks[0]["text"]
    assert "cache_control" not in blocks[1] and "my code" in blocks[1]["text"]
    assert len(build_system("tutor", None, None)) == 1


def test_history_is_capped_and_starts_with_user():
    msgs = []
    for i in range(40):
        msgs += [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": f"a{i}"}]
    out = clean_history(msgs, limit=10)
    assert out[0]["content"] == "q0"  # the opening question is kept
    assert out[-1]["content"] == "a39"
    assert len(out) <= 12
    assert clean_history([{"role": "assistant", "content": "hi"}])[0]["role"] == "user"
    assert clean_history([{"role": "system", "content": "x"}, {"role": "user", "content": " "}]) == [
        {"role": "user", "content": "Start."}
    ]


def test_usage_cost_and_budget(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setenv("MONTHLY_BUDGET_USD", "0.01")
    for name in ("PRICE_INPUT_PER_MTOK", "PRICE_OUTPUT_PER_MTOK", "PRICE_CACHE_WRITE_PER_MTOK", "PRICE_CACHE_READ_PER_MTOK"):
        monkeypatch.delenv(name, raising=False)
    cost = usage.cost_of({"input_tokens": 1000, "output_tokens": 200, "cache_read_input_tokens": 10000})
    assert round(cost, 6) == 0.005  # default prices: $2 in, $10 out, $0.10 cache read per MTok
    today = date(2026, 11, 26)
    usage.record({"input_tokens": 1000, "output_tokens": 200}, "tutor:tutor", today)
    state = usage.this_month(today)
    assert state["calls"] == 1 and state["cost"] == 0.004 and not state["over_budget"]
    usage.record({"output_tokens": 1000}, "generate", today)
    assert usage.this_month(today)["over_budget"]


def test_point_block_keeps_only_valid_targets():
    targets = [
        {"id": "code-line-2", "what": "`for n in\n   range(3):`"},
        {"id": "bad id]", "what": "x"},  # an id the tag format cannot carry
        {"id": "empty", "what": "  "},
        "not a dict",
        *({"id": f"heading-{i}", "what": "section"} for i in range(100)),
    ]
    text = tutor.point_block(targets)
    assert "[POINT:id:short label]" in text
    assert "code-line-2: `for n in range(3):`" in text  # one line per target
    assert "bad id" not in text and "empty" not in text
    assert text.count("\n") == tutor.MAX_TARGETS + 2  # the rules, <targets>, the capped list
    assert tutor.point_block(None) == "" and tutor.point_block([{"id": "x y", "what": "z"}]) == ""


def test_pointing_is_only_for_the_tutor_and_can_be_switched_off(monkeypatch):
    seen = []
    monkeypatch.setattr(llm, "stream_chat", lambda feature, label, system, history: seen.append(system) or iter(["ok"]))
    targets = [{"id": "test-1", "what": "FAILED, add(1, 2) == 3"}]
    ask = [{"role": "user", "content": "Why?"}]
    list(tutor.stream_reply("tutor", ask, None, "my code", targets))
    assert "test-1: FAILED" in seen[-1][-1]["text"] and "cache_control" not in seen[-1][-1]
    list(tutor.stream_reply("review", ask, None, "my code", targets))  # grading does not point
    assert "<targets>" not in "".join(b["text"] for b in seen[-1])
    monkeypatch.setenv("TUTOR_POINTING", "off")
    list(tutor.stream_reply("tutor", ask, None, "my code", targets))
    assert "<targets>" not in "".join(b["text"] for b in seen[-1])


def test_history_keeps_the_problem_statement_of_a_mock():
    msgs = [{"role": "user", "content": "Start."}, {"role": "assistant", "content": "PROBLEM: two sum"}]
    for i in range(40):
        msgs += [{"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": f"a{i}"}]
    out = clean_history(msgs, limit=10)
    assert out[0]["content"] == "Start." and out[1]["content"].startswith("PROBLEM: two sum")
    assert out[-1]["content"] == "a39" and len(out) <= 10
    assert [m["role"] for m in out] == ["user", "assistant"] * (len(out) // 2)  # still alternates
    short = clean_history(msgs[:6], limit=10)
    assert short == msgs[:6]  # nothing is changed when nothing is cut
