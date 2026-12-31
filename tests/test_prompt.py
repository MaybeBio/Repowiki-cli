from repowiki.shared.prompt import build_history_prompt


def test_no_history_returns_question():
    assert build_history_prompt("q?", []) == "q?"


def test_includes_recent_turns_and_question():
    out = build_history_prompt(
        "follow up?",
        [("first?", "first answer"), ("second?", "second answer")],
    )
    assert out.startswith("[Conversation history]")
    assert "first?" in out and "second?" in out
    assert out.endswith("[Question]\nfollow up?")


def test_respects_max_turns():
    history = [(f"q{i}", f"a{i}") for i in range(1, 6)]
    out = build_history_prompt("now?", history, max_turns=2)
    assert "q4" in out and "q5" in out
    assert "q1" not in out


def test_respects_max_chars_and_truncates_newest_when_needed():
    out = build_history_prompt(
        "now?",
        [("q1", "a1"), ("q2", "x" * 1000)],
        max_turns=4,
        max_chars=200,
    )
    assert len(out) < 260
    assert "truncated" in out
    assert "q2" in out


def test_disabled_when_budget_zero():
    assert build_history_prompt("q?", [("a", "b")], max_chars=0) == "q?"
