from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from backend.core.helpers import ApiError
from backend.schemas.llm import Grade
from backend.services.practice_grading import single_choice_grade


@pytest.fixture
def question():
    return {
        "public": {
            "question_text": "Derivative of x²?",
            "answer_type": "single_choice",
            "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
        },
        "answer_key": "b",
        "rubric": "The power rule gives d(x²)/dx = 2x, not x.",
    }


@pytest.mark.parametrize("selected,result", [("a", "incorrect"), ("b", "correct")])
def test_choice_feedback_uses_question_context_and_keeps_answer_key_result(
    question, selected, result
):
    feedback = "**2x** is correct by the power rule. The option x omits the factor 2."
    llm = Mock()
    # Even a contradictory model result cannot change answer-key grading.
    llm.complete.return_value = Grade(result="partially_correct", feedback=feedback)

    grade = single_choice_grade(llm, question, {"selected_option_id": selected})

    assert grade.result == result
    assert grade.feedback == feedback
    payload = llm.complete.call_args.args[1]
    assert payload["question"] == question["public"]
    assert payload["answer"] == {"selected_option_id": selected}
    assert payload["rubric"] == question["rubric"]
    assert payload["answer_key"] == "b"
    assert payload["verified_result"] == result


@pytest.mark.parametrize("selected,result", [("a", "incorrect"), ("b", "correct")])
@pytest.mark.parametrize("invalid_output", [False, True])
def test_choice_explanation_failure_keeps_grade_and_saved_explanation(
    question, selected, result, invalid_output
):
    llm = Mock()
    llm.complete.side_effect = (
        ValidationError.from_exception_data("Grade", [])
        if invalid_output
        else ApiError(502, "llm_unavailable", "Unavailable")
    )

    grade = single_choice_grade(llm, question, {"selected_option_id": selected})

    assert grade.result == result
    assert "**Correct answer:** Option B — 2x" in grade.feedback
    assert question["rubric"] in grade.feedback


def test_explanation_uses_display_labels_after_shuffling(question):
    question["public"]["options"].reverse()
    llm = Mock()
    llm.complete.return_value = Grade(
        result="correct",
        feedback="Option (a) is 2x; option (b) is missing the factor 2.",
    )

    grade = single_choice_grade(llm, question, {"selected_option_id": "b"})

    assert grade.result == "correct"
    assert grade.feedback == "Option A is 2x; Option B is missing the factor 2."
    assert llm.complete.call_args.args[1]["option_labels"] == {
        "b": "Option A",
        "a": "Option B",
    }
