import pytest

from backend.schemas.llm import GeneratedQuestion, Grade, TutorReply
from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as, material_question


def tutor_reply(content: str = "What made this approach work?") -> TutorReply:
    return TutorReply(content=content, questions=[], teacher_question_ids=[])


def test_material_questions_free_text_failed_grading_and_cross_chat_attempts(
    client, monkeypatch
):
    from backend.core.helpers import ApiError
    from backend.services.llm import LLM

    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    url = f"/api/chats/{cid}/tests"
    body = {"client_request_id": "p1", "source_preference": "course_material"}
    assert client.post(url, json=body).status_code == 404
    material_question(client, True)
    test = client.post(url, json=body)
    assert test.status_code == 201
    tid = test.json()["test_id"]
    assert client.post(url, json=body).status_code == 200
    assert (
        client.post(url, json={**body, "source_preference": "auto"}).status_code == 409
    )
    aurl = f"{url}/{tid}/attempts"
    assert (
        client.post(
            aurl,
            json={"client_attempt_id": "a1", "answer": {"selected_option_id": "b"}},
        ).status_code
        == 422
    )

    def fail(*args):
        raise ApiError(502, "llm_unavailable", "Unavailable")

    monkeypatch.setattr(LLM, "complete", fail)
    answer = {"client_attempt_id": "a1", "answer": {"text": "Multiply by exponent"}}
    failed = client.post(aurl, json=answer)
    assert failed.status_code == 202
    assert (
        failed.json()["result"] is None and failed.json()["grading_status"] == "failed"
    )
    assert client.post(aurl, json=answer).status_code == 200
    assert (
        client.get(f"{url}/{tid}").json()["attempts"][0]["grading_status"] == "failed"
    )
    def complete(self, task, payload):
        if task == "grade":
            return Grade(result="correct", feedback="Good reasoning.")
        assert task == "tutor"
        return tutor_reply()

    monkeypatch.setattr(LLM, "complete", complete)
    cid2 = chat(client)
    assert client.post(f"/api/chats/{cid2}/tests", json=body).status_code == 404
    # Historical presentations may still share a question across chats.
    tid2 = "test_historical"
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            """INSERT INTO test_presentations(id,chat_id,question_id,question_version,request)
            SELECT %s,%s,question_id,question_version,'{}'::jsonb
            FROM test_presentations WHERE id=%s""",
            (tid2, cid2, tid),
        )
    second = client.post(f"/api/chats/{cid2}/tests/{tid2}/attempts", json=answer)
    assert second.json()["attempt_number"] == 2
    assert second.json()["result"] == "correct"


def test_material_selection_requires_usable_subject_material(
    client, monkeypatch
) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    material_question(client)
    db = client.app.state.knowledge.database
    url = f"/api/chats/{cid}/tests"
    body = {"client_request_id": "material", "source_preference": "course_material"}
    with db.connection() as conn:
        conn.execute("UPDATE documents SET collection='other_subject'")
    result = client.post(url, json=body)
    assert (
        result.status_code == 404
        and result.json()["error"]["code"] == "question_unavailable"
    )
    with db.connection() as conn:
        conn.execute("UPDATE documents SET collection='sub_math', status='failed'")
    assert client.post(url, json=body).status_code == 404
    with db.connection() as conn:
        conn.execute("UPDATE documents SET status='ready'")

    def unexpected_call(*args):
        raise AssertionError("Auto selection should prefer available material")

    monkeypatch.setattr(LLM, "complete", unexpected_call)
    result = client.post(url, json={**body, "source_preference": "auto"})
    assert result.status_code == 201, result.text
    assert result.json()["source"]["type"] == "course_material"


def test_invalid_generated_topic_rolls_back_and_can_retry(client, monkeypatch) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    question = {
        "topic_id": "foreign_topic",
        "question_text": "Explain the rule.",
        "answer_type": "free_text",
        "options": [],
        "answer_key": None,
        "rubric": "Describe the rule.",
    }
    monkeypatch.setattr(
        LLM, "complete", lambda *args: GeneratedQuestion.model_validate(question)
    )
    url = f"/api/chats/{cid}/tests"
    body = {"client_request_id": "retry-question", "source_preference": "ai_generated"}
    assert client.post(url, json=body).status_code == 502
    assert client.get(f"/api/chats/{cid}/messages").json()["items"] == []
    question["topic_id"] = "topic_derivatives"
    assert client.post(url, json=body).status_code == 201
    assert client.post(url, json=body).status_code == 200
    assert len(client.get(f"/api/chats/{cid}/messages").json()["items"]) == 1


def test_generated_practice_question_can_be_answered_and_retried(client, monkeypatch):
    enroll(client, login_as(client))
    chat_id = chat(client)
    question = {
        "question_text": "Derivative of x²?",
        "answer_type": "single_choice",
        "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
        "answer_key": "b",
        "rubric": "Apply the power rule.",
        "topic_id": "topic_derivatives",
    }
    def complete(self, task, payload):
        if task == "question":
            return GeneratedQuestion.model_validate(question)
        if task == "grade":
            return Grade(result="correct", feedback="The power rule gives **2x**.")
        assert task == "tutor"
        return tutor_reply("What does the option you chose represent?")

    monkeypatch.setattr(LLM, "complete", complete)
    test = client.post(
        f"/api/chats/{chat_id}/tests",
        json={
            "client_request_id": "test1",
            "topic_id": "topic_derivatives",
            "source_preference": "ai_generated",
        },
    )
    assert test.status_code == 201, test.text
    assert "answer_key" not in test.text and "rubric" not in test.text
    test_id = test.json()["test_id"]
    attempts_url = f"/api/chats/{chat_id}/tests/{test_id}/attempts"
    answer = {"client_attempt_id": "a1", "answer": {"selected_option_id": "a"}}
    first = client.post(attempts_url, json=answer)
    assert first.status_code == 201, first.text
    assert first.json()["result"] == "incorrect"
    assert (
        client.post(attempts_url, json=answer).json()["attempt_id"]
        == first.json()["attempt_id"]
    )
    retry = client.post(
        attempts_url,
        json={"client_attempt_id": "a2", "answer": {"selected_option_id": "b"}},
    )
    assert retry.json()["attempt_number"] == 2 and retry.json()["result"] == "correct"
    assert (
        len(client.get(f"/api/chats/{chat_id}/tests/{test_id}").json()["attempts"]) == 2
    )


def test_practice_question_follows_free_text_request(client, monkeypatch):
    user = login_as(client)
    enroll(client, user)
    chat_id = chat(client)
    payloads = []

    def complete(self, task, payload):
        assert task == "question"
        payloads.append(payload)
        return GeneratedQuestion.model_validate(
            {
                "question_text": "Which MQTT QoS level guarantees exactly-once delivery?",
                "answer_type": "single_choice",
                "options": [
                    {"id": "a", "text": "QoS 0"},
                    {"id": "b", "text": "QoS 2"},
                ],
                "answer_key": "b",
                "rubric": "QoS 2 is exactly once.",
                "topic_id": "topic_derivatives",
            }
        )

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{chat_id}/tests"
    body = {"client_request_id": "free1", "request": "  questions about MQTT QoS  "}
    created = client.post(url, json=body)
    assert created.status_code == 201, created.text
    assert payloads[0]["student_request"] == "questions about MQTT QoS"
    assert payloads[0]["requested_topic_id"] is None
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json={**body, "request": "limits"}).status_code == 409
    plain = client.post(url, json={"client_request_id": "plain1"})
    assert plain.status_code == 201, plain.text
    assert "student_request" not in payloads[-1]


@pytest.mark.parametrize("free_text", [False, True])
@pytest.mark.parametrize("result", ["correct", "incorrect"])
def test_grading_feedback_stays_with_attempt_without_new_chat_messages(
    client, monkeypatch, free_text, result
):
    enroll(client, login_as(client))
    cid = chat(client)
    material_question(client, free_text)
    calls = []

    feedback = (
        "**Correct answer: 2x.** The power rule multiplies by the exponent and "
        "subtracts one from it: d(x²)/dx = 2x. The option x misses the factor of 2."
    )

    def complete(self, task, payload):
        calls.append(task)
        assert task == "grade"
        if not free_text:
            assert payload["answer_key"] == "b"
            assert payload["verified_result"] == result
        return Grade(result=result, feedback=feedback)

    monkeypatch.setattr(LLM, "complete", complete)

    base = f"/api/chats/{cid}"
    test = client.post(
        f"{base}/tests",
        json={"client_request_id": "feedback", "source_preference": "course_material"},
    )
    assert test.status_code == 201, test.text
    tid = test.json()["test_id"]
    before = client.get(f"{base}/messages").json()["items"]
    value = "2x" if result == "correct" else "x"
    answer = (
        {"text": value}
        if free_text
        else {"selected_option_id": "b" if result == "correct" else "a"}
    )
    body = {"client_attempt_id": "feedback-answer", "answer": answer}
    response = client.post(f"{base}/tests/{tid}/attempts", json=body)
    assert response.status_code == 201, response.text
    assert response.json()["result"] == result
    grade_feedback = response.json()["feedback"]
    assert grade_feedback == feedback
    assert (
        client.get(f"{base}/tests/{tid}").json()["attempts"][-1]["feedback"] == grade_feedback
    )
    assert client.get(f"{base}/messages").json()["items"] == before
    assert calls == ["grade"]
    replay = client.post(f"{base}/tests/{tid}/attempts", json=body)
    assert replay.status_code == 200
    assert replay.json()["feedback"] == feedback
    assert calls == ["grade"]


def test_single_choice_grading_survives_unavailable_explanations(client, monkeypatch):
    from backend.core.helpers import ApiError

    enroll(client, login_as(client))
    cid = chat(client)
    material_question(client)
    base = f"/api/chats/{cid}"
    test = client.post(
        f"{base}/tests",
        json={"client_request_id": "fallback", "source_preference": "course_material"},
    )
    tid = test.json()["test_id"]
    before = client.get(f"{base}/messages").json()["items"]

    def fail(*args):
        raise ApiError(502, "llm_unavailable", "Unavailable")

    monkeypatch.setattr(LLM, "complete", fail)
    response = client.post(
        f"{base}/tests/{tid}/attempts",
        json={
            "client_attempt_id": "fallback-answer",
            "answer": {"selected_option_id": "a"},
        },
    )
    assert response.status_code == 201, response.text
    assert response.json()["grading_status"] == "completed"
    assert response.json()["result"] == "incorrect"
    assert "2x" in response.json()["feedback"]
    assert client.get(f"{base}/messages").json()["items"] == before


@pytest.mark.parametrize("source", ["course_material", "ai_generated"])
def test_shuffled_choices_stay_consistent_in_replays_history_and_grading(
    client, monkeypatch, source
):
    from unittest.mock import Mock

    enroll(client, login_as(client))
    cid = chat(client)
    material_question(client)
    random = Mock()
    random.shuffle.side_effect = lambda items: items.reverse()
    monkeypatch.setattr("backend.services.practice_options.SystemRandom", lambda: random)

    def complete(self, task, payload):
        if task == "question":
            return GeneratedQuestion(
                topic_id="topic_derivatives",
                question_text="What is the derivative of x²?",
                answer_type="single_choice",
                options=[{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
                answer_key="b",
                rubric="The power rule gives 2x.",
            )
        assert task == "grade"
        assert [o["id"] for o in payload["question"]["options"]] == ["b", "a"]
        assert payload["option_labels"] == {"b": "Option A", "a": "Option B"}
        return Grade(result="correct", feedback="Option A is 2x, by the power rule.")

    monkeypatch.setattr(LLM, "complete", complete)
    base = f"/api/chats/{cid}"
    body = {"client_request_id": "shuffle", "source_preference": source}
    created = client.post(f"{base}/tests", json=body)
    assert created.status_code == 201, created.text
    shown = created.json()
    assert [o["id"] for o in shown["options"]] == ["b", "a"]
    assert client.post(f"{base}/tests", json=body).json() == shown
    test_url = f"{base}/tests/{shown['test_id']}"
    assert client.get(test_url).json()["test"] == shown
    assert client.get(f"{base}/messages").json()["items"][-1]["test"] == shown
    graded = client.post(
        f"{test_url}/attempts",
        json={"client_attempt_id": "shuffled-answer", "answer": {"selected_option_id": "b"}},
    )
    assert graded.status_code == 201, graded.text
    assert graded.json()["result"] == "correct"
    assert "Option A" in graded.json()["feedback"]
