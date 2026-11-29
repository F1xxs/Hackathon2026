from copy import deepcopy
from random import Random

import pytest

from backend.services.practice_options import (
    normalize_option_references,
    option_labels,
    option_order,
    presented_question,
)


@pytest.fixture
def public():
    return {
        "question_text": "What is the derivative of x²?",
        "answer_type": "single_choice",
        "options": [
            {"id": "a", "text": "x"},
            {"id": "b", "text": "2x"},
            {"id": "c", "text": "x²"},
            {"id": "d", "text": "2"},
        ],
    }


def test_answer_positions_vary_but_a_presented_test_keeps_its_order(
    public, monkeypatch
):
    # A fixed seed makes this distribution regression repeatable.
    random = Random(42)
    monkeypatch.setattr(
        "backend.services.practice_options.SystemRandom", lambda: random
    )
    original = deepcopy(public)
    positions = set()
    for _ in range(40):
        request = {"_option_order": option_order(public)}
        shown = presented_question(public, request)
        ids = [option["id"] for option in shown["options"]]
        positions.add(ids.index("b"))
        assert sorted(ids) == ["a", "b", "c", "d"]
        assert presented_question(public, request) == shown
        assert presented_question(shown, request) == shown
        assert next(o["text"] for o in shown["options"] if o["id"] == "b") == "2x"
        assert option_labels(shown)["b"] == f"Option {chr(65 + ids.index('b'))}"
    assert positions == {0, 1, 2, 3}
    assert public == original


def test_existing_presentations_keep_original_order(public):
    assert presented_question(public, {}) == public


def test_ordinary_question_references_to_code_below_allow_shuffling(
    public, monkeypatch
):
    public["question_text"] = "What does the code below return? `return x * x`"
    random = Random(42)
    monkeypatch.setattr(
        "backend.services.practice_options.SystemRandom", lambda: random
    )
    assert option_order(public) != ["a", "b", "c", "d"]


@pytest.mark.parametrize(
    "text", ["All of the above", "Both A and C", "Options A and B", "Both (A) and (C)"]
)
def test_position_dependent_source_answers_are_not_shuffled(public, text):
    public["options"][-1]["text"] = text
    assert option_order(public) == ["a", "b", "c", "d"]


@pytest.mark.parametrize(
    "text,expected",
    [
        (
            "To answer a question, apply the power rule.",
            "To answer a question, apply the power rule.",
        ),
        ("Option (c) is correct.", "Option C is correct."),
        (
            "variant (B) is wrong; answer a) is right.",
            "Option B is wrong; Option A is right.",
        ),
        ("- **(c)**: exactly once", "- **Option C**: exactly once"),
        (
            "(A) first\nB) second\n© third\nD. fourth",
            "Option A first\nOption B second\nOption C third\nOption D fourth",
        ),
        (
            "Option © is wrong. (c) is correct.",
            "Option C is wrong. Option C is correct.",
        ),
        (
            "Use `f(c)` and `(c)`.\n```python\n(c)\n```\n© 2026",
            "Use `f(c)` and `(c)`.\n```python\n(c)\n```\n© 2026",
        ),
    ],
)
def test_option_reference_formatting(text, expected):
    assert normalize_option_references(text) == expected
