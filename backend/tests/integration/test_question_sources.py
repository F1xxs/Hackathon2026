from uuid import uuid4

import pytest

from tests.helpers import enroll, login_as

from backend.core.helpers import ApiError
from backend.services.llm import LLM
from tests.integration.test_chat_sources import (
    capture_tutor,
    create_chat,
    set_sources,
    source,
)


@pytest.fixture(autouse=True)
def enroll_question_user(client):
    enroll(client, login_as(client))


def ask(client, cid, key, selection, content="Explain cats"):
    return client.post(
        f"/api/chats/{cid}/messages",
        json={
            "content": content,
            "client_message_id": key,
            "source_document_ids": selection,
        },
    )


def test_each_question_has_independent_scope_and_compatible_history(
    client, monkeypatch
):
    first = source(client, "Cats FIRST_SOURCE")
    second = source(client, "Cats SECOND_SOURCE")
    cid = create_chat(client, None)["id"]
    calls = capture_tutor(monkeypatch)
    response = ask(client, cid, "first", [first], "Cats FIRST_QUESTION")
    assert response.status_code == 201, response.text
    assert response.json()["user_message"]["source_document_ids"] == [first]
    assert response.json()["assistant_message"]["source_document_ids"] == [first]
    assert "FIRST_SOURCE" in str(calls[-1][1]["materials"])
    assert "SECOND_SOURCE" not in str(calls[-1][1])

    response = ask(client, cid, "second", [second], "Cats SECOND_QUESTION")
    assert response.status_code == 201, response.text
    payload = calls[-1][1]
    assert "SECOND_SOURCE" in str(payload["materials"])
    assert "FIRST_SOURCE" not in str(payload)
    assert payload["conversation"] == [
        {"role": "user", "content": "Cats SECOND_QUESTION"}
    ]

    response = ask(client, cid, "both", [first, second], "Cats BOTH_QUESTION")
    assert response.status_code == 201, response.text
    payload = calls[-1][1]
    assert "FIRST_QUESTION" in str(payload["conversation"])
    assert "SECOND_QUESTION" in str(payload["conversation"])
    assert "FIRST_SOURCE" in str(payload["materials"])
    assert "SECOND_SOURCE" in str(payload["materials"])

    response = ask(client, cid, "first-again", [first], "Cats FIRST_AGAIN")
    assert response.status_code == 201, response.text
    assert "FIRST_QUESTION" in str(calls[-1][1]["conversation"])
    assert "SECOND_QUESTION" not in str(calls[-1][1]["conversation"])
    assert "BOTH_QUESTION" not in str(calls[-1][1]["conversation"])
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] is None
    saved = client.get(f"/api/chats/{cid}/messages").json()["items"]
    assert len(saved) == 8
    assert saved[0]["source_document_ids"] == [first]
    assert saved[2]["source_document_ids"] == [second]


def test_omitted_inherits_default_but_empty_and_null_override_only_one_question(
    client, monkeypatch, provider
):
    first = source(client, "Cats FIRST_SOURCE")
    source(client, "Cats SECOND_SOURCE")
    cid = create_chat(client, [first])["id"]
    calls = capture_tutor(monkeypatch)
    provider["fail"] = True
    empty = ask(client, cid, "none", [])
    assert empty.status_code == 201, empty.text
    assert calls[-1][1]["materials"] == []
    assert calls[-1][1]["source_scope"] == "selected_sources"
    provider["fail"] = False
    assert ask(client, cid, "all", None).status_code == 201
    assert "SECOND_SOURCE" in str(calls[-1][1]["materials"])
    inherited = client.post(
        f"/api/chats/{cid}/messages",
        json={"content": "Cats INHERITED", "client_message_id": "inherit"},
    )
    assert inherited.status_code == 201, inherited.text
    assert inherited.json()["user_message"]["source_document_ids"] == [first]
    assert "FIRST_SOURCE" in str(calls[-1][1]["materials"])
    assert "SECOND_SOURCE" not in str(calls[-1][1])
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        first
    ]


def test_question_scope_validation_and_idempotency(client, monkeypatch):
    first = source(client, "Cats FIRST_SOURCE")
    second = source(client, "Cats SECOND_SOURCE")
    foreign = source(client, "Cats PRIVATE_SOURCE", collection="private")
    cid = create_chat(client, None)["id"]
    calls = capture_tutor(monkeypatch)
    for invalid in [[foreign], [first, str(uuid4())]]:
        assert ask(client, cid, "bad", invalid).status_code == 404
    assert ask(client, cid, "bad", ["invalid"]).status_code == 422
    assert client.get(f"/api/chats/{cid}/messages").json()["items"] == []
    assert ask(client, cid, "once", [first, second]).status_code == 201
    count = len(calls)
    assert ask(client, cid, "once", [second, first, first]).status_code == 200
    assert len(calls) == count
    assert ask(client, cid, "once", [first]).status_code == 409
    assert ask(client, cid, "once", None).status_code == 409
    assert (
        client.post(
            f"/api/chats/{cid}/messages",
            json={"content": "Explain cats", "client_message_id": "once"},
        ).status_code
        == 409
    )


def test_failed_retry_keeps_original_sources_after_default_changes(client, monkeypatch):
    first = source(client, "Cats FIRST_SOURCE")
    second = source(client, "Cats SECOND_SOURCE")
    cid = create_chat(client, [first])["id"]
    calls = []
    failed = False

    def complete(self, task, payload):
        nonlocal failed
        if task == "extract_questions":
            return {"questions": []}
        calls.append(payload)
        if not failed:
            failed = True
            raise ApiError(502, "llm_unavailable", "Temporary failure")
        return {"content": "Reply", "questions": []}

    monkeypatch.setattr(LLM, "complete", complete)
    body = {"content": "Cats ORIGINAL_QUESTION", "client_message_id": "retry"}
    assert client.post(f"/api/chats/{cid}/messages", json=body).status_code == 502
    assert set_sources(client, cid, [second]).status_code == 200
    assert (
        ask(client, cid, "future", [first], "Cats FUTURE_QUESTION").status_code == 201
    )
    retried = client.post(f"/api/chats/{cid}/messages", json=body)
    assert retried.status_code == 201, retried.text
    assert retried.json()["user_message"]["source_document_ids"] == [first]
    assert "FIRST_SOURCE" in str(calls[-1]["materials"])
    assert "SECOND_SOURCE" not in str(calls[-1])
    assert calls[-1]["conversation"] == [
        {"role": "user", "content": "Cats ORIGINAL_QUESTION"}
    ]
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        second
    ]


def test_practice_override_is_persisted_and_controls_later_answer_feedback(
    client, monkeypatch
):
    first = source(client, "Cats FIRST_SOURCE")
    second = source(client, "Cats SECOND_SOURCE")
    cid = create_chat(client, [second], title="Cats")["id"]
    calls = []

    def complete(self, task, payload):
        calls.append((task, payload))
        if task == "grade":
            return {"result": "correct", "feedback": "Good answer"}
        assert "FIRST_SOURCE" in str(payload["materials"])
        assert "SECOND_SOURCE" not in str(payload)
        if task == "question":
            return {
                "topic_id": "topic_derivatives",
                "question_text": "Explain cats",
                "answer_type": "free_text",
                "options": [],
                "answer_key": None,
                "rubric": "Explain FIRST_SOURCE",
            }
        assert task == "tutor"
        return {"content": "Feedback", "questions": []}

    monkeypatch.setattr(LLM, "complete", complete)
    body = {
        "client_request_id": "practice",
        "source_preference": "ai_generated",
        "source_document_ids": [first],
    }
    result = client.post(f"/api/chats/{cid}/tests", json=body)
    assert result.status_code == 201, result.text
    exercise = result.json()
    assert exercise["source_document_ids"] == [first]
    assert (
        client.post(
            f"/api/chats/{cid}/tests",
            json={**body, "source_document_ids": [first, first]},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/chats/{cid}/tests", json={**body, "source_document_ids": [second]}
        ).status_code
        == 409
    )
    # A later question chooses B without changing the saved exercise's scope.
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: (
            {"questions": []}
            if args[1] == "extract_questions"
            else {"content": "SECOND_CONTEXT", "questions": []}
        ),
    )
    assert ask(client, cid, "later", [second]).status_code == 201
    monkeypatch.setattr(LLM, "complete", complete)
    answer = client.post(
        f"/api/chats/{cid}/tests/{exercise['test_id']}/attempts",
        json={"client_attempt_id": "answer", "answer": {"text": "Cats FIRST_SOURCE"}},
    )
    assert answer.status_code == 201, answer.text
    assert answer.json()["grading_status"] == "completed"
    assert calls[-1][0] == "tutor" and "answer_check" in calls[-1][1]
    assert "SECOND_CONTEXT" not in str(calls[-1][1])
    saved = client.get(f"/api/chats/{cid}/messages").json()["items"]
    assert saved[-1]["source_document_ids"] == [first]
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        second
    ]


def test_message_generated_exercises_keep_the_question_source_scope(
    client, monkeypatch
):
    first = source(client, "Cats FIRST_SOURCE")
    cid = create_chat(client, [])["id"]

    def complete(self, task, payload):
        if task == "extract_questions":
            return {"questions": []}
        return {
            "content": "Practice",
            "questions": [
                {
                    "topic_id": "topic_derivatives",
                    "question_text": "Explain cats",
                    "answer_type": "free_text",
                    "options": [],
                    "answer_key": None,
                    "rubric": "Explain cats",
                }
            ],
        }

    monkeypatch.setattr(LLM, "complete", complete)
    result = ask(client, cid, "practice", [first])
    assert result.status_code == 201, result.text
    assert result.json()["assistant_message"]["test"]["source_document_ids"] == [first]
    db = client.app.state.knowledge.database
    db.initialize()
    assert client.get(f"/api/chats/{cid}/messages").json()["items"][-1][
        "source_document_ids"
    ] == [first]


def test_legacy_unknown_scopes_do_not_widen_retrieval_on_retry(client, monkeypatch):
    first = source(client, "Cats FIRST_SOURCE")
    cid = create_chat(client, [first])["id"]
    capture_tutor(monkeypatch)
    body = {"content": "Explain cats", "client_message_id": "legacy"}
    initial = client.post(f"/api/chats/{cid}/messages", json=body)
    assert initial.status_code == 201
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        conn.execute(
            "UPDATE chat_messages SET source_override=NULL,source_document_ids=NULL WHERE chat_id=%s",
            (cid,),
        )
    assert client.post(f"/api/chats/{cid}/messages", json=body).status_code == 200
    with db.connection() as conn:
        conn.execute(
            "DELETE FROM chat_messages WHERE id=%s",
            (initial.json()["assistant_message"]["id"],),
        )
    retried = client.post(f"/api/chats/{cid}/messages", json=body)
    assert retried.status_code == 409
    assert retried.json()["error"]["code"] == "source_selection_unavailable"
    assert ask(client, cid, "new-question", [first]).status_code == 201


def test_legacy_exercise_without_recorded_sources_requires_new_question(client):
    from tests.helpers import material_question

    material_question(client, free_text=True)
    cid = create_chat(client, None)["id"]
    result = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "legacy", "source_preference": "course_material"},
    )
    assert result.status_code == 201, result.text
    test_id = result.json()["test_id"]
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "UPDATE test_presentations SET source_scope_recorded=false,source_document_ids=NULL WHERE id=%s",
            (test_id,),
        )
    attempt = client.post(
        f"/api/chats/{cid}/tests/{test_id}/attempts",
        json={"client_attempt_id": "answer", "answer": {"text": "My answer"}},
    )
    assert attempt.status_code == 409
    assert attempt.json()["error"]["code"] == "source_selection_unavailable"
    assert client.get(f"/api/chats/{cid}/tests/{test_id}").status_code == 200
