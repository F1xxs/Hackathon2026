from backend.schemas.llm import ExtractedQuestions, GeneratedQuestion, Grade, TutorReply
from backend.services.llm import LLM
from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN, chat, enroll, login_as


def test_yoda_override_applies_only_to_the_request_that_supplies_it(client, monkeypatch):
    enroll(client, login_as(client))
    cid = chat(client)
    personas = []

    def complete(self, task, payload):
        assert task == "tutor"
        personas.append(payload.get("tutor_persona"))
        return TutorReply(content="Ready to study.", questions=[], teacher_question_ids=[])

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{cid}/messages"
    response = client.post(url, json={
        "content": "Hello", "client_message_id": "yoda", "tutor_persona": "yoda"
    })
    assert response.status_code == 201, response.text
    response = client.post(url, json={"content": "Hello again", "client_message_id": "normal"})
    assert response.status_code == 201, response.text
    assert personas == ["yoda", None]
    assert client.post(url, json={
        "content": "Hello", "client_message_id": "invalid", "tutor_persona": "other"
    }).status_code == 422


def test_chat_messages_are_saved_once_and_scoped_to_owner(client, monkeypatch):
    user = login_as(client)
    enroll(client, user)
    assert client.get("/api/subjects").json()["items"][0]["id"] == "sub_math"
    chat_id = chat(client)
    from backend.services.llm import LLM

    calls = []

    def complete(self, task, payload):
        calls.append((task, payload))
        if task == "tutor":
            return TutorReply(
                content="What does the power rule tell you?",
                questions=[],
                teacher_question_ids=[],
            )
        raise AssertionError(task)

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{chat_id}/messages"
    payload = {"content": "Help with derivatives", "client_message_id": "prompt1"}
    response = client.post(url, json=payload)
    assert response.status_code == 201, response.text
    assert (
        response.json()["assistant_message"]["content"]
        == "What does the power rule tell you?"
    )
    assert client.post(url, json=payload).status_code == 200
    assert len(calls) == 1
    assert client.post(url, json={**payload, "content": "different"}).status_code == 409
    assert len(client.get(url).json()["items"]) == 2
    login_as(client, "other@example.edu")
    assert client.get(url).status_code == 404
    assert client.post(url, json=payload).status_code == 404


def test_provider_failure_preserves_prompt_and_concurrent_generation_conflicts(
    client, monkeypatch
):
    from backend.core.helpers import ApiError, generation_lock
    from backend.services.llm import LLM

    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    url = f"/api/chats/{cid}/messages"
    body = {"content": "Explain derivatives", "client_message_id": "retry1"}

    def fail(self, task, payload):
        raise ApiError(504, "llm_timeout", "Timeout")

    monkeypatch.setattr(LLM, "complete", fail)
    failed = client.post(url, json=body)
    assert failed.status_code == 504
    saved = failed.json()["error"]["details"]["user_message_id"]
    assert client.get(url).json()["items"][0]["id"] == saved
    with generation_lock(client.app.state.knowledge.database, "chat:" + cid):
        assert client.post(url, json=body).status_code == 409
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: TutorReply(
            content="Try the power rule.", questions=[], teacher_question_ids=[]
        ),
    )
    assert client.post(url, json=body).status_code == 201
    assert len(client.get(url).json()["items"]) == 2
    assert client.post(url, json=body).status_code == 200


def test_tutor_retrieves_only_subject_material_and_preserves_prompt(
    client, monkeypatch
) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    for collection, text in [
        ("sub_math", b"Cats are household pets. SUBJECT_MATERIAL"),
        ("private_subject", b"PRIVATE_OTHER_SUBJECT"),
    ]:
        response = client.post(
            "/api/knowledge/files",
            headers=ADMIN,
            data={"collection": collection},
            files={"files": ("notes.txt", text)},
        )
        assert response.status_code == 202
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while document := worker.claim():
        worker.process(document)

    def complete(self, task, payload):
        if task == "extract_questions":
            passages = "\n".join(p["text"] for p in payload["passages"])
            assert "SUBJECT_MATERIAL" in passages
            assert "PRIVATE_OTHER_SUBJECT" not in passages
            return ExtractedQuestions(questions=[])
        assert task == "tutor"
        material = "\n".join(payload["materials"])
        assert "SUBJECT_MATERIAL" in material
        assert "PRIVATE_OTHER_SUBJECT" not in material
        assert "[document:" in material
        assert payload["conversation"][-1]["content"] == "  Explain cats\n"
        return TutorReply(
            content="Let us work through it.",
            questions=[],
            teacher_question_ids=[],
        )

    monkeypatch.setattr(LLM, "complete", complete)
    body = {"content": "  Explain cats\n", "client_message_id": "preserve"}
    url = f"/api/chats/{cid}/messages"
    assert client.post(url, json=body).status_code == 201
    assert client.post(url, json=body).status_code == 200
    assert (
        client.post(url, json={**body, "content": body["content"].strip()}).status_code
        == 409
    )
    assert client.post(url, json={**body, "role": "system"}).status_code == 422


def test_automatic_question_is_saved_atomically_and_keys_stay_private(
    client, monkeypatch
) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    question = {
        "topic_id": "topic_derivatives",
        "question_text": "Derivative of x²?",
        "answer_type": "single_choice",
        "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
        "answer_key": "b",
        "rubric": "PRIVATE_GRADING_CRITERIA",
    }
    def complete(self, task, payload):
        if task == "grade":
            return Grade(result="correct", feedback="The power rule gives 2x.")
        return TutorReply(
            content="Try this question.",
            questions=[GeneratedQuestion.model_validate(question)],
            teacher_question_ids=[],
        )

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/messages",
        json={"content": "Help", "client_message_id": "auto"},
    )
    assert result.status_code == 201, result.text
    assert (
        "answer_key" not in result.text
        and "PRIVATE_GRADING_CRITERIA" not in result.text
    )
    presented = result.json()["assistant_message"]["test"]
    assert (
        client.get(f"/api/chats/{cid}/messages").json()["items"][-1]["test"]
        == presented
    )
    assert (
        client.get(f"/api/chats/{cid}/tests/{presented['test_id']}").json()["test"]
        == presented
    )
    answer_url = f"/api/chats/{cid}/tests/{presented['test_id']}/attempts"
    answer = {"client_attempt_id": "a1", "answer": {"selected_option_id": "b"}}
    assert client.post(answer_url, json=answer).json()["result"] == "correct"
    assert (
        client.post(
            answer_url, json={**answer, "answer": {"selected_option_id": "a"}}
        ).status_code
        == 409
    )
    assert (
        client.post(
            answer_url,
            json={
                **answer,
                "client_attempt_id": "a2",
                "answer": {"selected_option_id": "unknown"},
            },
        ).status_code
        == 422
    )
    login_as(client, "teacher@example.edu", "teacher")
    assert client.get(f"/api/chats/{cid}/messages").status_code == 404


def test_chat_pagination_rejects_invalid_and_wrong_scope_cursors(client):
    user = login_as(client)
    enroll(client, user)
    for i in range(3):
        assert (
            client.post(
                "/api/subjects/sub_math/chats", json={"title": str(i)}
            ).status_code
            == 201
        )
    first = client.get("/api/subjects/sub_math/chats?limit=2").json()
    second = client.get(
        "/api/subjects/sub_math/chats",
        params={"limit": 2, "cursor": first["next_cursor"]},
    ).json()
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    assert len({c["id"] for c in first["items"] + second["items"]}) == 3
    assert (
        client.get("/api/subjects", params={"cursor": first["next_cursor"]}).status_code
        == 422
    )
    assert client.get("/api/subjects", params={"cursor": "garbage"}).status_code == 422


def test_delete_chat_requires_owner_csrf_and_preserves_teacher_statistics(
    client, monkeypatch
):
    from backend.core.helpers import generation_lock
    from tests.helpers import material_question

    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    kept = chat(client)
    material_question(client)

    def complete(self, task, payload):
        if task == "grade":
            return Grade(result="correct", feedback="The power rule gives 2x.")
        return TutorReply(content="Keep practising.", questions=[], teacher_question_ids=[])

    monkeypatch.setattr(LLM, "complete", complete)
    test = client.post(
        f"/api/chats/{cid}/tests", json={"client_request_id": "delete-practice"}
    )
    assert test.status_code == 201, test.text
    test_id = test.json()["test_id"]
    attempt = client.post(
        f"/api/chats/{cid}/tests/{test_id}/attempts",
        json={
            "client_attempt_id": "delete-attempt",
            "answer": {"selected_option_id": "b"},
        },
    )
    assert attempt.status_code == 201, attempt.text
    params = {"from": "2000-01-01T00:00:00Z", "to": "2100-01-01T00:00:00Z"}
    login_as(client, "teacher@example.edu", "teacher")
    before = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert before["tests"]["summary"]["answered_count"] == 1
    login_as(client)
    url = f"/api/chats/{cid}"
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.delete(url).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    login_as(client, "other@example.edu")
    assert client.delete(url).status_code == 404
    login_as(client)
    with generation_lock(client.app.state.knowledge.database, "chat:" + cid):
        assert client.delete(url).status_code == 409
    assert client.delete(url).status_code == 204
    assert [
        row["id"] for row in client.get("/api/subjects/sub_math/chats").json()["items"]
    ] == [kept]
    assert client.get(f"{url}/messages").status_code == 404
    assert client.get(f"{url}/tests/{test_id}").status_code == 404
    assert client.post(f"{url}/messages", json={"content": "Hello", "client_message_id": "new"}).status_code == 404
    assert client.post(f"{url}/tests/{test_id}/attempts", json={
        "client_attempt_id": "hidden", "answer": {"selected_option_id": "a"},
    }).status_code == 404
    assert client.delete(url).status_code == 404
    login_as(client, "teacher@example.edu", "teacher")
    after = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert after == before
