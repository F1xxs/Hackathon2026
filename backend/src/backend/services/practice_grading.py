"""Explain multiple-choice answers while grading against the saved answer key."""

from pydantic import ValidationError

from backend.core.helpers import ApiError
from backend.schemas.llm import Grade
from backend.services.llm import LLM
from backend.services.practice_options import normalize_option_references, option_labels


def single_choice_grade(llm: LLM, question: dict, answer: dict) -> Grade:
    labels = option_labels(question["public"])
    result = (
        "correct"
        if answer["selected_option_id"] == question["answer_key"]
        else "incorrect"
    )
    correct_option = next(
        option
        for option in question["public"]["options"]
        if option["id"] == question["answer_key"]
    )
    try:
        explanation = llm.complete(
            "grade",
            {
                "question": question["public"],
                "rubric": question["rubric"],
                "answer": answer,
                "answer_key": question["answer_key"],
                "verified_result": result,
                "option_labels": labels,
            },
        )
        feedback = normalize_option_references(explanation.feedback)
    except (ApiError, ValidationError):
        # An unavailable explanation must not prevent answer-key grading.
        feedback = (
            f"**Correct answer:** {labels[correct_option['id']]} — {correct_option['text']}\n\n"
            f"**Explanation:** {normalize_option_references(question['rubric'])}"
        )[:5000]
    return Grade(result=result, feedback=feedback)
