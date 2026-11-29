from uuid import uuid4
from unittest.mock import Mock

import pytest

from backend.services.llm import LLM
from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN, chat, enroll, login_as, material_question


@pytest.fixture
def enrolled(client):
    user_id = login_as(client)
    enroll(client, user_id)
    return user_id


def source(client, text, collection="sub_math", index=True):
    result = client.post(
        "/api/knowledge/files",
        headers=ADMIN,
        data={"collection": collection},
        files={"files": ("notes.txt", text.encode(), "text/plain")},
    )
    assert result.status_code == 202, result.text
    document = result.json()["results"][0]["document"]
    if index:
        service = client.app.state.knowledge
        worker = IndexWorker(service.database, service.embeddings, service.settings)
        while row := worker.claim():
            worker.process(row)
    return document["id"]


def create_chat(client, selection, **kwargs):
    response = client.post(
        "/api/subjects/sub_math/chats",
        json={"source_document_ids": selection, **kwargs},
    )
    assert response.status_code == 201, response.text
    return response.json()


def set_sources(client, chat_id, selection):
    return client.patch(
        f"/api/chats/{chat_id}/sources", json={"source_document_ids": selection}
    )


def capture_tutor(monkeypatch):
    calls = []

    def complete(self, task, payload):
        calls.append((task, payload))
        if task == "extract_questions":
            return {"questions": []}
        assert task == "tutor"
        return {"content": "Tutor response", "questions": []}

    monkeypatch.setattr(LLM, "complete", complete)
    return calls


def send(client, cid, key="message", content="Explain cats"):
    result = client.post(
        f"/api/chats/{cid}/messages",
        json={"content": content, "client_message_id": key},
    )
    assert result.status_code in (200, 201), result.text
    return result


def test_selected_retrieval_and_default_all_sources(client, enrolled, monkeypatch):
    allowed = source(client, "Cats ALLOWED_SOURCE")
    excluded = source(client, "Cats EXCLUDED_SOURCE")
    source(client, "Cats PRIVATE_OTHER_SUBJECT", collection="private-subject")
    selected = create_chat(client, [allowed, allowed])
    cid = selected["id"]
    assert selected["source_document_ids"] == [allowed]
    assert client.get(f"/api/chats/{cid}/sources").json() == {
        "source_document_ids": [allowed]
    }
    listed = client.get("/api/subjects/sub_math/chats").json()["items"]
    assert listed[0]["source_document_ids"] == [allowed]
    calls = capture_tutor(monkeypatch)
    send(client, cid)
    for task, payload in calls:
        if task == "extract_questions":
            assert {p["document_id"] for p in payload["passages"]} == {allowed}
        else:
            assert "ALLOWED_SOURCE" in "".join(payload["materials"])
            assert "EXCLUDED_SOURCE" not in str(payload)
            assert "PRIVATE_OTHER_SUBJECT" not in str(payload)
            assert payload["source_scope"] == "selected_sources"
    calls.clear()
    all_id = chat(client)
    send(client, all_id)
    payload = calls[-1][1]
    assert "ALLOWED_SOURCE" in str(payload["materials"])
    assert "EXCLUDED_SOURCE" in str(payload["materials"])
    assert "PRIVATE_OTHER_SUBJECT" not in str(payload)
    assert payload["source_scope"] == "all_subject_sources"
    assert (
        client.get(f"/api/chats/{all_id}/sources").json()["source_document_ids"] is None
    )


def test_none_unready_deleted_and_empty_scopes_never_fall_back(
    client, enrolled, monkeypatch, provider
):
    allowed = source(client, "Cats ALLOWED_SOURCE")
    source(client, "Cats EXCLUDED_SOURCE")
    unready = source(client, "Cats UNREADY_SOURCE", index=False)
    calls = capture_tutor(monkeypatch)
    for selection in ([], [unready]):
        cid = create_chat(client, selection)["id"]
        provider["fail"] = True  # No embedding query should be made for these scopes.
        send(client, cid)
        payload = calls[-1][1]
        assert (
            payload["materials"]
            == payload["passages"]
            == payload["teacher_questions"]
            == []
        )
    provider["fail"] = False
    cid = create_chat(client, [allowed])["id"]
    assert (
        client.delete(f"/api/knowledge/documents/{allowed}", headers=ADMIN).status_code
        == 204
    )
    provider["fail"] = True
    send(client, cid)
    assert calls[-1][1]["materials"] == []
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        allowed
    ]
    provider["fail"] = False
    assert set_sources(client, cid, None).status_code == 200
    send(client, cid, "all-again")
    assert "EXCLUDED_SOURCE" in str(calls[-1][1]["materials"])


def test_scope_change_preserves_visible_history_but_fences_model_context(
    client, enrolled, monkeypatch
):
    first = source(client, "Cats FIRST_SOURCE")
    second = source(client, "Cats SECOND_SOURCE")
    cid = create_chat(client, [first])["id"]
    calls = capture_tutor(monkeypatch)
    send(client, cid, "old", "OLD_USER_CONTEXT")
    assert set_sources(client, cid, [second]).status_code == 200
    send(client, cid, "new", "Cats NEW_USER_CONTEXT")
    history = calls[-1][1]["conversation"]
    assert history == [{"role": "user", "content": "Cats NEW_USER_CONTEXT"}]
    assert "FIRST_SOURCE" not in str(calls[-1][1])
    assert "SECOND_SOURCE" in str(calls[-1][1]["materials"])
    assert len(client.get(f"/api/chats/{cid}/messages").json()["items"]) == 4
    assert set_sources(client, cid, [second, second]).status_code == 200
    send(client, cid, "third", "SAME_SCOPE_CONTEXT")
    assert "NEW_USER_CONTEXT" in str(calls[-1][1]["conversation"])
    assert "OLD_USER_CONTEXT" not in str(calls[-1][1]["conversation"])
    count = len(calls)
    assert send(client, cid, "old", "OLD_USER_CONTEXT").status_code == 200
    assert len(calls) == count


def test_selection_access_validation_and_atomic_updates(client, enrolled):
    allowed = source(client, "Cats allowed")
    foreign = source(client, "Cats foreign", collection="private-subject")
    cid = create_chat(client, [allowed])["id"]
    url = f"/api/chats/{cid}/sources"
    for invalid in [[foreign], [allowed, str(uuid4())], [str(uuid4())]]:
        response = set_sources(client, cid, invalid)
        assert response.status_code == 404, response.text
        assert client.get(url).json()["source_document_ids"] == [allowed]
        assert (
            client.post(
                "/api/subjects/sub_math/chats", json={"source_document_ids": invalid}
            ).status_code
            == 404
        )
    for invalid in [
        {},
        {"source_document_ids": ["invalid"]},
        {"source_document_ids": [], "unexpected": True},
        {"source_document_ids": [allowed] * 101},
    ]:
        assert client.patch(url, json=invalid).status_code == 422
    login_as(client, "other@example.edu")
    assert client.get(url).status_code == 404
    assert set_sources(client, cid, []).status_code == 404
    login_as(client, "teacher@example.edu", "teacher")
    assert client.get(url).status_code == 404
    assert set_sources(client, cid, []).status_code == 404
    teacher_chat = create_chat(client, [allowed])["id"]
    assert set_sources(client, teacher_chat, []).status_code == 200
    client.headers.pop("X-CSRF-Token")
    assert set_sources(client, teacher_chat, None).status_code == 403
    client.cookies.clear()
    assert client.get(f"/api/chats/{teacher_chat}/sources").status_code == 401
    assert set_sources(client, teacher_chat, []).status_code == 401


def test_cached_teacher_questions_respect_selection_without_passages(
    client, enrolled, monkeypatch
):
    material_question(client)
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        document_id = str(conn.execute("SELECT id FROM documents").fetchone()["id"])
    other = source(client, "Unready source", index=False)
    monkeypatch.setattr(
        LLM, "complete", Mock(side_effect=AssertionError("No model call needed"))
    )
    for selection in ([], [other]):
        cid = create_chat(client, selection)["id"]
        result = client.post(
            f"/api/chats/{cid}/tests",
            json={"client_request_id": "test", "source_preference": "course_material"},
        )
        assert result.status_code == 404, result.text
    cid = create_chat(client, [document_id])["id"]
    result = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "test", "source_preference": "course_material"},
    )
    assert result.status_code == 201, result.text
    assert result.json()["source"]["material_id"] == document_id


def test_previous_exercises_cannot_feed_grading_after_scope_change(
    client, enrolled, monkeypatch
):
    material_question(client, free_text=True)
    cid = chat(client)
    result = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "test", "source_preference": "course_material"},
    )
    assert result.status_code == 201, result.text
    test_id = result.json()["test_id"]
    assert set_sources(client, cid, []).status_code == 200
    mock = Mock(side_effect=AssertionError("Excluded exercise must not reach a model"))
    monkeypatch.setattr(LLM, "complete", mock)
    result = client.post(
        f"/api/chats/{cid}/tests/{test_id}/attempts",
        json={"client_attempt_id": "answer", "answer": {"text": "My answer"}},
    )
    assert result.status_code == 409, result.text
    assert result.json()["error"]["code"] == "source_selection_changed"
    assert client.get(f"/api/chats/{cid}/tests/{test_id}").status_code == 200
    mock.assert_not_called()


def test_source_change_serializes_with_generation(client, enrolled):
    from backend.core.helpers import generation_lock

    cid = chat(client)
    with generation_lock(client.app.state.knowledge.database, "chat:" + cid):
        assert set_sources(client, cid, []).status_code == 409
    assert set_sources(client, cid, []).status_code == 200


def test_project_attached_conversation_uses_same_selected_context(
    client, enrolled, monkeypatch
):
    allowed = source(client, "Cats ALLOWED_SOURCE")
    source(client, "Cats EXCLUDED_SOURCE")
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES ('project',%s,'Demo')",
            (enrolled,),
        )
    cid = create_chat(client, [allowed], connection_id="project")["id"]
    captured = []

    async def reply(connection_id, user_id, payload):
        captured.append(payload)
        return {"content": "Project reply", "questions": []}

    monkeypatch.setattr(client.app.state.project_tutor, "reply", reply)
    capture_tutor(monkeypatch)
    send(client, cid)
    assert "ALLOWED_SOURCE" in str(captured[0]["materials"])
    assert "EXCLUDED_SOURCE" not in str(captured[0])


def test_pending_grading_does_not_restore_an_older_source_scope(
    client, enrolled, monkeypatch
):
    from psycopg.types.json import Jsonb
    from backend.core.helpers import uid
    from backend.workers.tutor import TutorWorker

    material_question(client, free_text=True)
    cid = chat(client)
    presented = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "test", "source_preference": "course_material"},
    ).json()
    db = client.app.state.knowledge.database
    attempt_id = uid("attempt")
    with db.connection() as conn:
        conn.execute(
            """INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,answer,attempt_number,grading_method)
            VALUES (%s,%s,%s,%s,1,'pending',%s,1,'ai')""",
            (
                attempt_id,
                presented["test_id"],
                enrolled,
                presented["question_id"],
                Jsonb({"text": "Answer"}),
            ),
        )
    assert set_sources(client, cid, []).status_code == 200
    mock = Mock(side_effect=AssertionError("Old exercise must not reach grading"))
    monkeypatch.setattr(LLM, "complete", mock)
    TutorWorker(db, client.app.state.llm).grade_one()
    with db.connection() as conn:
        assert (
            conn.execute(
                "SELECT grading_status FROM test_attempts WHERE id=%s", (attempt_id,)
            ).fetchone()["grading_status"]
            == "failed"
        )
    mock.assert_not_called()


def test_generated_practice_receives_only_selected_material(
    client, enrolled, monkeypatch
):
    allowed = source(client, "Cats ALLOWED_SOURCE")
    source(client, "Cats EXCLUDED_SOURCE")
    cid = create_chat(client, [allowed], title="Cats")["id"]
    captured = []

    def complete(self, task, payload):
        assert task == "question"
        captured.append(payload)
        return {
            "topic_id": "topic_derivatives",
            "question_text": "Explain ALLOWED_SOURCE",
            "answer_type": "free_text",
            "options": [],
            "answer_key": None,
            "rubric": "Use the selected material",
        }

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "practice", "source_preference": "ai_generated"},
    )
    assert result.status_code == 201, result.text
    assert captured[0]["source_scope"] == "selected_sources"
    assert "ALLOWED_SOURCE" in str(captured[0]["materials"])
    assert "EXCLUDED_SOURCE" not in str(captured[0])


def test_source_scope_upgrade_and_persistence(client, enrolled):
    document_id = source(client, "Cats allowed")
    cid = create_chat(client, [document_id])["id"]
    db = client.app.state.knowledge.database
    db.initialize()
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        document_id
    ]
    # Simulate a legacy conversation created before source selection existed.
    with db.connection() as conn:
        conn.execute("ALTER TABLE chats DROP COLUMN source_document_ids")
        conn.execute("ALTER TABLE chats DROP COLUMN source_context_since")
    db.initialize()
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] is None
    assert set_sources(client, cid, [document_id]).status_code == 200
    db.initialize()
    assert client.get(f"/api/chats/{cid}/sources").json()["source_document_ids"] == [
        document_id
    ]
