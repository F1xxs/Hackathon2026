from uuid import uuid4

from backend.schemas.llm import (
    ExtractedQuestion,
    ExtractedQuestions,
    GeneratedQuestion,
    TutorReply,
)
from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as


QUESTION = {
    "topic_id": "topic_derivatives",
    "question_text": "Differentiate x squared.",
    "answer_type": "free_text",
    "options": [],
    "answer_key": None,
    "rubric": "The derivative is 2x.",
}


def extracted(*items):
    return ExtractedQuestions(
        questions=[ExtractedQuestion.model_validate(item) for item in items]
    )


def generated(item=None):
    return GeneratedQuestion.model_validate(item or QUESTION)


def tutor_reply(content, questions=(), teacher_question_ids=()):
    return TutorReply(
        content=content,
        questions=[generated(item) for item in questions],
        teacher_question_ids=list(teacher_question_ids),
    )


def setup_exercise(client):
    enroll(client, login_as(client))
    cid = chat(client)
    document, chunk = uuid4(), 1
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO documents(id,kind,title,collection,status) VALUES (%s,'file','Worksheet','sub_math','ready')",
            (document,),
        )
        chunk = conn.execute(
            "INSERT INTO chunks(document_id,ordinal,text,embedding) VALUES (%s,0,%s,'[0,0,1]') RETURNING id",
            (document, "Differentiate x squared. Answer: 2x."),
        ).fetchone()["id"]
    return cid, str(document), str(chunk)


def test_uploaded_question_is_retrieved_before_generation(client, monkeypatch):
    cid, document, chunk = setup_exercise(client)
    calls = []

    def complete(self, task, payload):
        calls.append(task)
        if task == "extract_questions":
            assert payload["passages"][0]["chunk_id"] == chunk
            return extracted({**QUESTION, "source_chunk_id": chunk})
        raise AssertionError(f"Unexpected generation: {task}")

    monkeypatch.setattr(LLM, "complete", complete)
    body = {"client_request_id": "first", "source_preference": "course_material"}
    result = client.post(f"/api/chats/{cid}/tests", json=body)
    assert result.status_code == 201, result.text
    assert result.json()["question_text"] == "Differentiate x squared."
    assert result.json()["source"] == {
        "type": "course_material",
        "material_id": document,
        "title": "Worksheet",
    }
    assert "rubric" not in result.text and "answer_key" not in result.text
    assert client.post(f"/api/chats/{cid}/tests", json=body).status_code == 200
    assert calls == ["extract_questions"]


def test_chat_prefers_retrieved_question(client, monkeypatch):
    cid, document, chunk = setup_exercise(client)
    calls = []

    def complete(self, task, payload):
        calls.append(task)
        if task == "extract_questions":
            return extracted({**QUESTION, "source_chunk_id": chunk})
        assert (
            payload["teacher_questions"][0]["question_text"]
            == QUESTION["question_text"]
        )
        assert "rubric" not in payload["teacher_questions"][0]
        return tutor_reply("Try this exercise.", questions=[QUESTION])

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/messages",
        json={
            "client_message_id": "first",
            "content": "Give me a derivative exercise.",
        },
    )
    assert result.status_code == 201, result.text
    assert (
        result.json()["assistant_message"]["test"]["source"]["material_id"] == document
    )
    assert calls == ["extract_questions", "tutor"]


def test_invented_source_question_cannot_be_marked_teacher_authored(
    client, monkeypatch
):
    cid, _, chunk = setup_exercise(client)
    calls = []

    def complete(self, task, payload):
        calls.append(task)
        if task == "extract_questions":
            return extracted(
                {
                    **QUESTION,
                    "question_text": "Invented question?",
                    "source_chunk_id": chunk,
                }
            )
        return generated()

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{cid}/tests"
    assert (
        client.post(
            url,
            json={
                "client_request_id": "strict",
                "source_preference": "course_material",
            },
        ).status_code
        == 404
    )
    result = client.post(url, json={"client_request_id": "auto"})
    assert result.status_code == 201, result.text
    assert result.json()["source"]["type"] == "ai_generated"
    assert calls == ["extract_questions", "extract_questions", "question"]


def test_ai_only_bypasses_extraction(client, monkeypatch):
    cid, _, _ = setup_exercise(client)
    calls = []

    def complete(self, task, payload):
        calls.append(task)
        return generated()

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/tests",
        json={"client_request_id": "ai", "source_preference": "ai_generated"},
    )
    assert result.status_code == 201, result.text
    assert result.json()["source"]["type"] == "ai_generated"
    assert calls == ["question"]


def test_retrieved_exercise_is_not_repeated_in_same_chat(client, monkeypatch):
    cid, _, chunk = setup_exercise(client)

    def complete(self, task, payload):
        if task == "extract_questions":
            return extracted({**QUESTION, "source_chunk_id": chunk})
        return generated()

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{cid}/tests"
    first = client.post(url, json={"client_request_id": "one"})
    assert first.status_code == 201, first.text
    assert first.json()["source"]["type"] == "course_material"
    second = client.post(
        url, json={"client_request_id": "two", "source_preference": "course_material"}
    )
    assert second.status_code == 404


def test_other_subject_material_cannot_supply_questions(client, monkeypatch):
    cid, _, chunk = setup_exercise(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute("UPDATE documents SET collection='another-subject'")

    def complete(self, task, payload):
        assert task == "question"
        assert payload["passages"] == []
        return generated()

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(f"/api/chats/{cid}/tests", json={"client_request_id": "one"})
    assert result.status_code == 201, result.text
    assert result.json()["source"]["type"] == "ai_generated"


def test_unknown_chunk_is_rejected_and_extraction_failure_is_retryable(
    client, monkeypatch
):
    from backend.core.helpers import ApiError

    cid, _, chunk = setup_exercise(client)
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: extracted({**QUESTION, "source_chunk_id": "999999"}),
    )
    url = f"/api/chats/{cid}/tests"
    body = {"client_request_id": "retry", "source_preference": "course_material"}
    assert client.post(url, json=body).status_code == 404

    def fail(*args):
        raise ApiError(504, "llm_timeout", "Timeout")

    monkeypatch.setattr(LLM, "complete", fail)
    assert client.post(url, json=body).status_code == 504
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: extracted({**QUESTION, "source_chunk_id": chunk}),
    )
    assert client.post(url, json=body).status_code == 201


def test_chat_selects_teacher_id_without_generating(client, monkeypatch):
    cid, _, chunk = setup_exercise(client)

    def complete(self, task, payload):
        if task == "extract_questions":
            return extracted({**QUESTION, "source_chunk_id": chunk})
        return tutor_reply(
            "Try this.",
            teacher_question_ids=[payload["teacher_questions"][0]["id"]],
        )

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/messages",
        json={"client_message_id": "one", "content": "Give me practice."},
    )
    assert result.status_code == 201, result.text
    assert (
        result.json()["assistant_message"]["test"]["source"]["type"]
        == "course_material"
    )


def test_chat_persists_all_requested_questions_and_replay_does_not_duplicate(client, monkeypatch):
    cid, _, chunk = setup_exercise(client)
    calls = []

    def complete(self, task, payload):
        calls.append(task)
        if task == "extract_questions":
            return extracted({**QUESTION, "source_chunk_id": chunk})
        return tutor_reply(
            "Here are fifteen questions.",
            teacher_question_ids=[payload["teacher_questions"][0]["id"]],
            questions=[
                {
                    **QUESTION,
                    "question_text": f"Differentiate x raised to {i}.",
                    "rubric": f"The derivative is {i} times x raised to {i - 1}.",
                }
                for i in range(3, 17)
            ],
        )

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{cid}/messages"
    body = {"client_message_id": "fifteen", "content": "Create a test with fifteen questions."}
    result = client.post(url, json=body)
    assert result.status_code == 201, result.text
    assert client.post(url, json=body).status_code == 200
    assert calls == ["extract_questions", "tutor"]
    history = client.get(url).json()["items"]
    tests = [m["test"] for m in history if m["test"]]
    assert len(tests) == 15
    assert len({q["test_id"] for q in tests}) == 15
    assert sum(q["source"]["type"] == "course_material" for q in tests) == 1
    for test in tests:
        assert "rubric" not in test and "answer_key" not in test
        detail = client.get(f"/api/chats/{cid}/tests/{test['test_id']}")
        assert detail.status_code == 200


def test_cached_question_does_not_prevent_extracting_more_exercises(
    client, monkeypatch
):
    from psycopg.types.json import Jsonb

    cid, document, chunk = setup_exercise(client)
    second = {**QUESTION, "question_text": "Differentiate x cubed."}
    public = {k: v for k, v in QUESTION.items() if k not in ("answer_key", "rubric")}
    public["source"] = {
        "type": "course_material",
        "material_id": document,
        "title": "Worksheet",
    }
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "UPDATE chunks SET text=text || ' Differentiate x cubed.' WHERE id=%s",
            (int(chunk),),
        )
        conn.execute(
            "INSERT INTO practice_questions VALUES ('cached',1,'sub_math','topic_derivatives',%s,NULL,'Derivative is 2x.')",
            (Jsonb(public),),
        )

    def complete(self, task, payload):
        if task == "extract_questions":
            return extracted({**second, "source_chunk_id": chunk})
        assert len(payload["teacher_questions"]) == 2
        return tutor_reply(
            "Try these two.",
            teacher_question_ids=[q["id"] for q in payload["teacher_questions"]],
        )

    monkeypatch.setattr(LLM, "complete", complete)
    result = client.post(
        f"/api/chats/{cid}/messages",
        json={"client_message_id": "two", "content": "Give me two exercises."},
    )
    assert result.status_code == 201, result.text
    messages = client.get(f"/api/chats/{cid}/messages").json()["items"]
    assert (
        len(
            [
                m
                for m in messages
                if m["test"] and m["test"]["source"]["type"] == "course_material"
            ]
        )
        == 2
    )


def test_cached_question_outside_retrieved_passage_is_not_selected(client, monkeypatch):
    from psycopg.types.json import Jsonb

    cid, document, chunk = setup_exercise(client)
    public = {k: v for k, v in QUESTION.items() if k not in ("answer_key", "rubric")}
    public["question_text"] = "An unrelated exercise from a different chapter."
    public["source"] = {
        "type": "course_material",
        "material_id": document,
        "title": "Worksheet",
    }
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO practice_questions VALUES ('cached',1,'sub_math','topic_derivatives',%s,NULL,'Other rubric.')",
            (Jsonb(public),),
        )
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: extracted({**QUESTION, "source_chunk_id": chunk}),
    )
    result = client.post(f"/api/chats/{cid}/tests", json={"client_request_id": "one"})
    assert result.status_code == 201, result.text
    assert result.json()["question_text"] == QUESTION["question_text"]


def test_extraction_does_not_repeat_preseeded_question_under_a_new_id(
    client, monkeypatch
):
    from psycopg.types.json import Jsonb

    cid, document, chunk = setup_exercise(client)
    public = {k: v for k, v in QUESTION.items() if k not in ("answer_key", "rubric")}
    public["source"] = {
        "type": "course_material",
        "material_id": document,
        "title": "Worksheet",
    }
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO practice_questions VALUES ('seeded',1,'sub_math','topic_derivatives',%s,NULL,'Derivative is 2x.')",
            (Jsonb(public),),
        )
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: extracted({**QUESTION, "source_chunk_id": chunk}),
    )
    url = f"/api/chats/{cid}/tests"
    first = client.post(
        url, json={"client_request_id": "one", "source_preference": "course_material"}
    )
    assert first.status_code == 201, first.text
    assert first.json()["question_id"] == "seeded"
    second = client.post(
        url, json={"client_request_id": "two", "source_preference": "course_material"}
    )
    assert second.status_code == 404


def test_recent_exercises_are_not_reused_across_own_chats(client, monkeypatch):
    cid, _, chunk = setup_exercise(client)
    fresh = {**QUESTION, "question_text": "Differentiate x cubed.", "rubric": "The derivative is 3x squared."}
    tutor_calls = []

    def complete(self, task, payload):
        if task == "extract_questions":
            return extracted({**QUESTION, "source_chunk_id": chunk})
        tutor_calls.append(payload)
        if not payload["previous_questions"]:
            return tutor_reply("Try this.", teacher_question_ids=[payload["teacher_questions"][0]["id"]])
        assert QUESTION["question_text"] in payload["previous_questions"]
        assert payload["teacher_questions"] == []
        return tutor_reply("Try a different exercise.", questions=[QUESTION, fresh, fresh])

    monkeypatch.setattr(LLM, "complete", complete)
    first = client.post(f"/api/chats/{cid}/messages", json={"content": "Create a test.", "client_message_id": "first"})
    assert first.status_code == 201, first.text
    second_chat = chat(client)
    second = client.post(f"/api/chats/{second_chat}/messages", json={"content": "Create a test.", "client_message_id": "second"})
    assert second.status_code == 201, second.text
    history = client.get(f"/api/chats/{second_chat}/messages").json()["items"]
    assert [m["test"]["question_text"] for m in history if m["test"]] == [fresh["question_text"]]
    other = login_as(client, "other@example.edu")
    enroll(client, other)
    other_chat = chat(client)
    response = client.post(f"/api/chats/{other_chat}/messages", json={"content": "Create a test.", "client_message_id": "other"})
    assert response.status_code == 201, response.text
    assert tutor_calls[-1]["previous_questions"] == []
