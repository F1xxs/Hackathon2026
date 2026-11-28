"""Regression checks for the complete public contract in backend/docs/spec.md."""

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from backend.core.config import Settings
from backend.main import create_app
from backend.services.llm import LLM
from backend.workers.indexer import IndexWorker
from tests.helpers import (
    ADMIN,
    chat,
    enroll,
    knowledge_subject,
    login_as,
    material_question,
)


def test_every_spec_operation_has_a_response_contract() -> None:
    spec = (Path(__file__).parents[2] / "docs/spec.md").read_text()
    tables = "\n".join(line for line in spec.splitlines() if line.startswith("|"))
    operations = set(re.findall(r"`(GET|POST|PATCH|PUT|DELETE) (/api/[^`?]+)`", tables))
    operations.update(
        re.findall(r"\| (GET|POST|PATCH|PUT|DELETE) \| `(/api/[^`]+)`", tables)
    )
    # Table entries are canonical; concrete examples appear in HTTP code fences.
    assert len(operations) >= 21
    schema = create_app(Settings(_env_file=None)).openapi()
    for method, path in operations:
        operation = schema["paths"][path][method.lower()]
        code = "200"
        if method == "DELETE" or path.endswith("/logout"):
            code = "204"
        elif method == "POST":
            if path.endswith(("/materials", "/links", "/retry")):
                code = "202"
            elif path != "/api/auth/login" and not path.endswith("/search"):
                code = "201"
        assert code in operation["responses"], (method, path)
        if path.endswith(("/download", "/image")):
            content = operation["responses"][code]["content"]
            assert any(
                value.get("schema", {}).get("format") == "binary"
                for value in content.values()
            )
        elif code != "204":
            response_schema = operation["responses"][code]["content"][
                "application/json"
            ]["schema"]
            assert "$ref" in response_schema or response_schema.get("type") in (
                "array",
                "object",
            ), (method, path)
        if path not in ("/api/auth/register", "/api/auth/login"):
            assert operation["security"] == [{"APIKeyCookie": []}], (method, path)
        assert operation["responses"]["422"]["content"]["application/json"]["schema"][
            "$ref"
        ].endswith("/ErrorResponse")


def test_all_protected_contract_operations_require_a_session(client) -> None:
    schema = client.app.openapi()
    for path, methods in schema["paths"].items():
        if not path.startswith(
            ("/api/auth", "/api/subjects", "/api/chats")
        ) or path in ("/api/auth/login", "/api/auth/register"):
            continue
        for method in methods:
            if method not in ("get", "post", "patch", "put", "delete"):
                continue
            url = re.sub(r"\{[^}]+\}", "unknown", path)
            result = client.request(
                method,
                url,
                json={} if method in ("post", "patch", "put") else None,
                params={"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"},
            )
            assert result.status_code == 401, (method, path, result.text)
            assert result.json()["error"]["code"] == "unauthenticated"
            assert result.headers["cache-control"] == "no-store"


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
            data={
                "collection": collection,
                "subject_id": knowledge_subject(client, collection),
            },
            files={"files": ("notes.txt", text)},
        )
        assert response.status_code == 202
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while document := worker.claim():
        worker.process(document)

    def complete(self, task, payload):
        assert task == "tutor"
        material = "\n".join(payload["materials"])
        assert "SUBJECT_MATERIAL" in material
        assert "PRIVATE_OTHER_SUBJECT" not in material
        assert "[document:" in material
        assert payload["conversation"][-1]["content"] == "  Explain cats\n"
        return {"content": "Let us work through it.", "question": None}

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
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: {"content": "Try this question.", "question": question},
    )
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
    assert client.get(f"/api/chats/{cid}/messages").status_code == 403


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
    monkeypatch.setattr(LLM, "complete", lambda *args: question)
    url = f"/api/chats/{cid}/tests"
    body = {"client_request_id": "retry-question", "source_preference": "ai_generated"}
    assert client.post(url, json=body).status_code == 502
    assert client.get(f"/api/chats/{cid}/messages").json()["items"] == []
    question["topic_id"] = "topic_derivatives"
    assert client.post(url, json=body).status_code == 201
    assert client.post(url, json=body).status_code == 200
    assert len(client.get(f"/api/chats/{cid}/messages").json()["items"]) == 1


def test_cohort_first_answers_ungraded_and_retries(client) -> None:
    first_user = login_as(client)
    enroll(client, first_user)
    first_chat = chat(client)
    material_question(client)
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        for index in range(4):
            user_id, chat_id = (
                (first_user, first_chat)
                if index == 0
                else (f"student_{index}", f"chat_{index}")
            )
            if index:
                conn.execute(
                    "INSERT INTO app_users SELECT %s,%s,password_hash,'Student','student' FROM app_users WHERE id=%s",
                    (user_id, f"{index}@example.edu", first_user),
                )
                conn.execute(
                    "INSERT INTO chats(id,subject_id,user_id,title) VALUES (%s,'sub_math',%s,'Practice')",
                    (chat_id, user_id),
                )
            conn.execute(
                """INSERT INTO test_presentations(id,chat_id,question_id,question_version,request,presented_at)
                         VALUES (%s,%s,'q1',1,'{}',%s)""",
                (
                    f"presentation_{index}",
                    chat_id,
                    "2026-10-20T10:00:00Z" if index == 0 else "2026-11-10T10:00:00Z",
                ),
            )
            if index < 3:
                conn.execute(
                    """INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,
                             answer,attempt_number,submitted_at,grading_status,result,grading_method)
                             VALUES (%s,%s,%s,'q1',1,'first','{}',1,'2026-11-10T11:00:00Z',%s,%s,'ai')""",
                    (
                        f"attempt_{index}",
                        f"presentation_{index}",
                        user_id,
                        "failed" if index == 2 else "completed",
                        None
                        if index == 2
                        else ("correct" if index == 0 else "partially_correct"),
                    ),
                )
        # Repeat the same question without inflating the student/question cohort.
        conn.execute("""INSERT INTO test_presentations(id,chat_id,question_id,question_version,request,presented_at)
                     VALUES ('repeat','chat_1','q1',1,'{}','2026-11-11T10:00:00Z')""")
        conn.execute("""INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,
                     answer,attempt_number,submitted_at,grading_status,result,grading_method)
                     VALUES ('retry','repeat','student_1','q1',1,'retry','{}',2,'2026-11-11T11:00:00Z','completed','correct','ai')""")
    login_as(client, "teacher@example.edu", "teacher")
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    data = client.get("/api/subjects/sub_math/analytics/tests", params=params).json()[
        "data"
    ]
    assert data["summary"] == {
        "unique_students_tested": 3,
        "presented_count": 3,
        "answered_count": 2,
        "unanswered_count": 1,
        "first_attempt": {
            "correct_count": 0,
            "incorrect_count": 0,
            "partially_correct_count": 1,
            "ungraded_count": 1,
            "accuracy": 0,
        },
    }
    question = client.get(
        "/api/subjects/sub_math/analytics/tests/questions", params=params
    ).json()["data"]["items"][0]
    assert question["retry"] == {
        "students_retried": 1,
        "students_correct_after_retry": 1,
    }


def test_timezone_buckets_include_dst_and_empty_weeks(client) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        for timestamp in ("2026-10-25T00:30:00Z", "2026-10-25T01:30:00Z"):
            conn.execute(
                "INSERT INTO chat_messages(id,chat_id,role,content,created_at) VALUES (%s,%s,'user','Question',%s)",
                (str(uuid4()), cid, timestamp),
            )
    login_as(client, "teacher@example.edu", "teacher")
    params = {
        "from": "2026-10-24T22:00:00Z",
        "to": "2026-10-26T23:00:00Z",
        "timezone": "Europe/Budapest",
    }
    result = client.get(
        "/api/subjects/sub_math/analytics/activity", params=params
    ).json()["data"]
    assert [bucket["date"] for bucket in result["series"]] == [
        "2026-10-25",
        "2026-10-26",
    ]
    assert [bucket["student_prompt_count"] for bucket in result["series"]] == [2, 0]
    assert result["summary"]["active_students"] == 1
    result = client.get(
        "/api/subjects/sub_math/analytics/activity", params={**params, "bucket": "week"}
    ).json()["data"]
    assert [bucket["date"] for bucket in result["series"]] == [
        "2026-10-19",
        "2026-10-26",
    ]
    for start in ("1792886400", "2026-10-25T00:00:00"):
        assert (
            client.get(
                "/api/subjects/sub_math/analytics/activity",
                params={**params, "from": start},
            ).status_code
            == 422
        )


def test_failed_insights_leave_dashboard_usable(client, monkeypatch) -> None:
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            """INSERT INTO chat_messages(id,chat_id,role,content,created_at,analytics_status,topic_id)
                     VALUES ('analyzed',%s,'user','Question','2026-11-10T00:00:00Z','completed','topic_derivatives')""",
            (cid,),
        )
    login_as(client, "teacher@example.edu", "teacher")
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    url = "/api/subjects/sub_math/dashboard"
    assert (
        client.get(url, params=params).json()["data"]["insights"]["status"] == "pending"
    )
    # A supplied, invalid evidence reference must not be exposed as a ready summary.
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO question_clusters VALUES ('cluster','topic_derivatives','How does differentiation work?')"
        )
        conn.execute(
            "UPDATE chat_messages SET cluster_id='cluster' WHERE id='analyzed'"
        )
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: {
            "summary": "Unsupported",
            "topics_needing_attention": [
                {"topic_id": "unknown", "observation": "Invalid"}
            ],
        },
    )
    client.app.state.tutor_worker.summarize_one()
    data = client.get(url, params=params).json()["data"]
    assert data["topics"]["total_student_prompts"] == 1
    assert data["insights"]["status"] == "failed"
    assert data["insights"]["summary"] is None
    assert data["insights"]["topics_needing_attention"] == []


def test_pending_insight_lock_does_not_block_dashboard(client) -> None:
    user = login_as(client)
    enroll(client, user)
    login_as(client, "teacher@example.edu", "teacher")
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    url = "/api/subjects/sub_math/dashboard"
    initial = client.get(url, params=params).json()["data"]
    assert initial["topics"]["items"] == [
        {
            "topic_id": "topic_derivatives",
            "name": "Derivatives",
            "prompt_count": 0,
            "unique_students": 0,
        }
    ]
    with (
        ThreadPoolExecutor(max_workers=1) as executor,
        client.app.state.knowledge.database.connection() as conn,
    ):
        # The summarizer holds this lock while its provider works.
        conn.execute("SELECT * FROM teaching_insights FOR UPDATE")
        future = executor.submit(client.get, url, params=params)
        try:
            response = future.result(timeout=2)
        finally:
            conn.rollback()
    assert response.status_code == 200
    assert response.json()["data"]["insights"]["status"] == "pending"
