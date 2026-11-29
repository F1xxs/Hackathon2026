from unittest.mock import Mock

import pytest

from backend.schemas.llm import ExtractedQuestions, TutorReply
from backend.services.practice_questions import chat_questions


def question(index):
    return {
        "topic_id": "topic_math",
        "question_text": f"Differentiate x raised to {index + 2}.",
        "answer_type": "free_text",
        "rubric": "Apply the power rule.",
    }


@pytest.mark.parametrize("count", [1, 5, 15, 30])
def test_all_generated_questions_are_saved(count, monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    reply = TutorReply.model_validate(
        {
            "content": "Try these exercises.",
            "teacher_question_ids": [],
            "questions": [question(i) for i in range(count)],
        }
    )

    selected = chat_questions(Mock(), {"subject_id": "math"}, reply, [])

    assert [q["question_text"] for q in selected] == [
        question(i)["question_text"] for i in range(count)
    ]
    assert save.call_count == count


def test_teacher_questions_and_generated_questions_share_requested_total(monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    candidates = [
        {"id": f"teacher_{i}", "topic_id": "topic_math", "public": question(i + 20)}
        for i in range(12)
    ]
    reply = TutorReply.model_validate(
        {
            "content": "Here are fifteen exercises.",
            "teacher_question_ids": [q["id"] for q in candidates],
            "questions": [question(i) for i in range(3)],
        }
    )

    selected = chat_questions(Mock(), {"subject_id": "math"}, reply, candidates)

    assert len(selected) == 15
    assert selected[:12] == candidates
    assert save.call_count == 3


def test_matching_teacher_exercises_do_not_truncate_large_requests(monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    candidates = [
        {"id": f"teacher_{i}", "topic_id": "topic_math", "public": question(i)}
        for i in range(12)
    ]
    reply = TutorReply.model_validate(
        {
            "content": "Here are fifteen exercises.",
            "questions": [question(i) for i in range(15)],
            "teacher_question_ids": [],
        }
    )

    selected = chat_questions(Mock(), {"subject_id": "math"}, reply, candidates)

    assert len(selected) == 15
    assert selected[:12] == candidates
    assert save.call_count == 3


def test_extraction_accepts_more_than_ten_source_exercises():
    extracted = ExtractedQuestions.model_validate(
        {
            "questions": [
                {**question(i), "source_chunk_id": "chunk_1"} for i in range(15)
            ],
        }
    )
    assert len(extracted.questions) == 15


def test_shared_topic_does_not_replace_requested_question(monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    candidate = {"id": "unrelated", "topic_id": "topic_math", "public": question(20)}
    reply = TutorReply.model_validate(
        {"content": "Try this.", "questions": [question(1)], "teacher_question_ids": []}
    )

    selected = chat_questions(Mock(), {"subject_id": "math"}, reply, [candidate])

    assert selected[0]["question_text"] == question(1)["question_text"]
    assert save.call_count == 1


def test_repeated_and_template_questions_are_not_presented(monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    reply = TutorReply.model_validate(
        {
            "content": "Try these.",
            "teacher_question_ids": [],
            "questions": [
                question(0),
                question(1),
                question(1),
                {**question(2), "question_text": "Publish to <base_topic>/info."},
            ],
        }
    )

    selected = chat_questions(
        Mock(),
        {"subject_id": "math"},
        reply,
        [],
        [question(0)["question_text"].upper()],
    )

    assert [q["question_text"] for q in selected] == [question(1)["question_text"]]
    assert save.call_count == 1


def test_generated_question_keeps_only_available_source_images(monkeypatch):
    save = Mock(side_effect=lambda conn, subject, item: item.model_dump())
    monkeypatch.setattr("backend.services.practice_questions.save_question", save)
    allowed = "/api/subjects/math/materials/example/images/original"
    reply = TutorReply.model_validate(
        {
            "content": "Use the illustration.",
            "teacher_question_ids": [],
            "questions": [
                {
                    **question(1),
                    "image_urls": [allowed, "https://example.com/invented.png"],
                }
            ],
        }
    )

    selected = chat_questions(
        Mock(), {"subject_id": "math"}, reply, [], image_urls={allowed}
    )

    assert selected[0]["image_urls"] == [allowed]
