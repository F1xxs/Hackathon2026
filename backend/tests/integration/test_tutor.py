from fastapi.testclient import TestClient

from tests.helpers import chat, enroll, login_as, material_question


def test_auth_lifecycle_and_public_role_rejection(client: TestClient) -> None:
    payload = {
        "email": "student@example.edu",
        "password": "correct-password-123",
        "display_name": "Student",
    }
    assert (
        client.post(
            "/api/auth/register",
            json={**payload, "role": "teacher"},
            headers={"Origin": "http://testserver"},
        ).status_code
        == 422
    )
    response = client.post(
        "/api/auth/register", json=payload, headers={"Origin": "http://testserver"}
    )
    assert response.status_code == 201, response.text
    assert response.json()["user"]["role"] == "student"
    assert "password" not in response.text
    assert client.get("/api/auth/me").status_code == 401
    login = client.post(
        "/api/auth/login",
        json={"email": payload["email"], "password": payload["password"]},
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200, login.text
    token = login.json()["session"]["csrf_token"]
    assert "httponly" in login.headers["set-cookie"].lower()
    assert client.get("/api/auth/me").json() == login.json()
    assert client.post("/api/auth/logout").status_code == 403
    assert (
        client.post(
            "/api/auth/logout",
            headers={"Origin": "http://testserver", "X-CSRF-Token": token},
        ).status_code
        == 204
    )
    assert client.get("/api/auth/me").status_code == 401


def test_chat_retry_tests_and_ownership(client, monkeypatch):
    user = login_as(client)
    enroll(client, user)
    assert client.get("/api/subjects").json()["items"][0]["id"] == "sub_math"
    chat_id = chat(client)
    from backend.services.llm import LLM

    calls = []

    def complete(self, task, payload):
        calls.append((task, payload))
        if task == "tutor":
            return {"content": "What does the power rule tell you?", "question": None}
        if task == "question":
            return {
                "question_text": "Derivative of x²?",
                "answer_type": "single_choice",
                "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
                "answer_key": "b",
                "rubric": "Apply the power rule.",
                "topic_id": "topic_derivatives",
            }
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
    login_as(client, "other@example.edu")
    assert client.get(url).status_code == 404
    assert client.post(url, json=payload).status_code == 404


def test_dashboard_metrics_periods_and_background_analysis(client, monkeypatch):

    from backend.core.helpers import uid
    from psycopg.types.json import Jsonb

    user = login_as(client)
    enroll(client, user)
    chat_id = chat(client)
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content,created_at) VALUES (%s,%s,'user','When do I use derivatives?','2026-11-10T10:00:00Z')",
            (uid("msg"), chat_id),
        )
        q = {
            "topic_id": "topic_derivatives",
            "question_text": "Derivative of x²?",
            "answer_type": "single_choice",
            "options": [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
            "source": {
                "type": "course_material",
                "material_id": "material1",
                "title": "Exercises",
            },
        }
        conn.execute(
            "INSERT INTO practice_questions VALUES ('q1',1,'sub_math','topic_derivatives',%s,'b','Power rule')",
            (Jsonb(q),),
        )
        conn.execute(
            "INSERT INTO test_presentations(id,chat_id,question_id,question_version,request,presented_at) VALUES ('t1',%s,'q1',1,'{}','2026-11-10T10:01:00Z')",
            (chat_id,),
        )
        conn.execute(
            "INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,answer,attempt_number,submitted_at,grading_status,result,grading_method) VALUES ('a1','t1',%s,'q1',1,'a1','{}',1,'2026-11-10T10:02:00Z','completed','incorrect','answer_key'),('a2','t1',%s,'q1',1,'a2','{}',2,'2026-11-10T10:03:00Z','completed','correct','answer_key')",
            (user, user),
        )
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    assert (
        client.get("/api/subjects/sub_math/dashboard", params=params).status_code == 403
    )
    login_as(client, "teacher@example.edu", "teacher")
    response = client.get("/api/subjects/sub_math/dashboard", params=params)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["activity"]["summary"] == {
        "active_students": 1,
        "active_chats": 1,
        "student_prompt_count": 1,
    }
    assert data["tests"]["summary"]["first_attempt"]["accuracy"] == 0
    assert data["tests"]["summary"]["presented_count"] == 1
    assert data["topics"]["pending_student_prompts"] == 1
    for endpoint in [
        "topics",
        "question-clusters",
        "tests",
        "tests/questions",
        "activity",
        "insights",
    ]:
        response = client.get(
            "/api/subjects/sub_math/analytics/" + endpoint, params=params
        )
        assert response.status_code == 200, response.text
    questions = client.get(
        "/api/subjects/sub_math/analytics/tests/questions", params=params
    ).json()["data"]["items"]
    assert questions[0]["retry"]["students_correct_after_retry"] == 1
    assert (
        client.get(
            "/api/subjects/sub_math/dashboard",
            params={**params, "timezone": "Invalid/Zone"},
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/subjects/sub_math/dashboard", params={**params, "from": params["to"]}
        ).status_code
        == 422
    )
    from backend.services.llm import LLM

    def complete(self, task, payload):
        if task == "classify":
            return {
                "topic_name": "Derivatives",
                "representative_question": "When should I use derivatives?",
            }
        if task == "insights":
            return {
                "summary": "Review derivatives.",
                "topics_needing_attention": [
                    {
                        "topic_id": "topic_derivatives",
                        "observation": "One incorrect first answer.",
                        "suggested_action": "Practice the power rule.",
                    }
                ],
                "topics_with_stronger_understanding": [],
            }
        raise AssertionError(task)

    monkeypatch.setattr(LLM, "complete", complete)
    client.app.state.tutor_worker.run_once()
    data = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert data["topics"]["analyzed_student_prompts"] == 1
    assert data["topics"]["items"][0]["prompt_count"] == 1
    assert data["question_clusters"]["items"][0]["question_count"] == 1
    assert data["insights"]["status"] == "ready"
    assert (
        data["insights"]["topics_needing_attention"][0]["evidence"][
            "first_attempt_accuracy"
        ]
        == 0
    )
    assert (
        data["insights"]["topics_needing_attention"][0]["evidence"][
            "unique_students_tested"
        ]
        == 1
    )


def test_origins_expiry_roles_rate_limits_and_pagination(client):
    user = login_as(client)
    enroll(client, user)
    assert (
        client.post(
            "/api/subjects/sub_math/chats",
            json={},
            headers={"Origin": "https://evil.example"},
        ).status_code
        == 403
    )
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
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute("UPDATE app_sessions SET expires_at=now()-interval '1 second'")
    assert client.get("/api/auth/me").status_code == 401
    login_as(client, "teacher@example.edu", "teacher")
    assert client.post("/api/subjects/sub_math/chats", json={}).status_code == 201
    login_as(client, "unrelated@example.edu", "teacher")
    assert (
        client.get(
            "/api/subjects/sub_math/dashboard",
            params={"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"},
        ).status_code
        == 404
    )
    client.app.state.settings.auth_rate_limit = 1
    assert (
        client.post(
            "/api/auth/login",
            json={"email": "bad@example.edu", "password": "incorrect-password"},
        ).status_code
        == 429
    )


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
        lambda *args: {"content": "Try the power rule.", "question": None},
    )
    assert client.post(url, json=body).status_code == 201
    assert len(client.get(url).json()["items"]) == 2
    assert client.post(url, json=body).status_code == 200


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
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: {"result": "correct", "feedback": "Good reasoning."},
    )
    cid2 = chat(client)
    tid2 = client.post(f"/api/chats/{cid2}/tests", json=body).json()["test_id"]
    second = client.post(f"/api/chats/{cid2}/tests/{tid2}/attempts", json=answer)
    assert second.json()["attempt_number"] == 2
    assert second.json()["result"] == "correct"


def test_llm_transport_validates_response_and_hides_provider_errors():
    import httpx
    import pytest
    from backend.core.config import Settings
    from backend.core.helpers import ApiError
    from backend.services.llm import LLM

    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.client.close()

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"content":"A hint","question":null}'}}
                ]
            },
        )

    llm.client = httpx.Client(transport=httpx.MockTransport(respond))
    assert llm.complete("tutor", {"conversation": []})["content"] == "A hint"
    llm.client.close()
    llm.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, text="secret provider details")
        )
    )
    with pytest.raises(ApiError) as exc:
        llm.complete("tutor", {})
    assert exc.value.status == 502 and "secret" not in exc.value.message
    llm.close()


def test_empty_dashboard_and_exclusive_period_boundary(client):
    from backend.core.helpers import uid

    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content,created_at) VALUES (%s,%s,'user','At boundary','2026-11-02T00:00:00Z')",
            (uid("msg"), cid),
        )
    login_as(client, "teacher@example.edu", "teacher")
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-11-02T00:00:00Z"}
    result = client.get("/api/subjects/sub_math/dashboard", params=params)
    assert result.status_code == 200, result.text
    data = result.json()["data"]
    assert data["topics"]["total_student_prompts"] == 0
    assert data["tests"]["summary"]["first_attempt"]["accuracy"] is None
    assert data["activity"]["series"] == [
        {
            "date": "2026-11-01",
            "active_students": 0,
            "active_chats": 0,
            "student_prompt_count": 0,
        }
    ]
    client.app.state.tutor_worker.summarize_one()
    insights = client.get(
        "/api/subjects/sub_math/analytics/insights", params=params
    ).json()["data"]
    assert insights["status"] == "insufficient_data"
    assert insights["generated_at"] is None


def test_password_whitespace_is_significant(client):
    body = {
        "email": "spaces@example.edu",
        "password": "  password-123  ",
        "display_name": "  Alex  ",
    }
    assert (
        client.post(
            "/api/auth/register", json=body, headers={"Origin": "http://testserver"}
        ).status_code
        == 201
    )
    trimmed = client.post(
        "/api/auth/login",
        json={"email": body["email"], "password": body["password"].strip()},
        headers={"Origin": "http://testserver"},
    )
    assert trimmed.status_code == 401
    good = client.post(
        "/api/auth/login",
        json={"email": body["email"], "password": body["password"]},
        headers={"Origin": "http://testserver"},
    )
    assert good.status_code == 200
    assert good.json()["user"]["display_name"] == "Alex"


def test_trusted_provisioning_and_restart_persistence(client, settings, monkeypatch):
    from backend.cli.seed import SeedData, provision
    from backend.db.database import Database

    monkeypatch.setenv("TEST_TEACHER_PASSWORD", "teacher-password-123")
    monkeypatch.setenv("TEST_STUDENT_PASSWORD", "student-password-123")
    data = SeedData.model_validate(
        {
            "users": [
                {
                    "id": "t1",
                    "email": "teacher1@example.edu",
                    "display_name": "Teacher",
                    "role": "teacher",
                    "password_env": "TEST_TEACHER_PASSWORD",
                },
                {
                    "id": "s1",
                    "email": "student1@example.edu",
                    "display_name": "Student",
                    "role": "student",
                    "password_env": "TEST_STUDENT_PASSWORD",
                },
            ],
            "subjects": [
                {
                    "id": "sub_seed",
                    "name": "Course",
                    "teacher_id": "t1",
                    "collection": "course",
                }
            ],
            "memberships": [{"subject_id": "sub_seed", "user_id": "s1"}],
        }
    )
    provision(client.app.state.knowledge.database, data)
    provision(client.app.state.knowledge.database, data)
    login = client.post(
        "/api/auth/login",
        json={"email": "student1@example.edu", "password": "student-password-123"},
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200
    assert client.get("/api/subjects").json()["items"][0]["id"] == "sub_seed"
    reopened = Database(settings)
    reopened.open()
    try:
        with reopened.connection() as conn:
            assert (
                conn.execute("SELECT count(*) AS n FROM memberships").fetchone()["n"]
                == 1
            )
            assert (
                conn.execute("SELECT count(*) AS n FROM app_sessions").fetchone()["n"]
                == 1
            )
    finally:
        reopened.pool.close()


def test_analysis_failures_are_visible_and_pending_jobs_recover(client, monkeypatch):
    from backend.core.helpers import ApiError, uid
    from backend.services.llm import LLM
    from backend.workers.tutor import TutorWorker

    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content) VALUES (%s,%s,'user','A question')",
            (uid("msg"), cid),
        )

    def fail(*args):
        raise ApiError(502, "llm_unavailable", "Unavailable")

    monkeypatch.setattr(LLM, "complete", fail)
    worker = TutorWorker(client.app.state.knowledge.database, client.app.state.llm)
    worker.classify_one()
    with client.app.state.knowledge.database.connection() as conn:
        assert (
            conn.execute(
                "SELECT analytics_status FROM chat_messages WHERE chat_id=%s", (cid,)
            ).fetchone()["analytics_status"]
            == "failed"
        )
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content) VALUES (%s,%s,'user','A new question')",
            (uid("msg"), cid),
        )
    monkeypatch.setattr(
        LLM,
        "complete",
        lambda *args: {
            "topic_name": "Derivatives",
            "representative_question": "How does differentiation work?",
        },
    )
    restarted = TutorWorker(client.app.state.knowledge.database, client.app.state.llm)
    restarted.classify_one()
    with client.app.state.knowledge.database.connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM chat_messages WHERE analytics_status='completed'"
            ).fetchone()["n"]
            == 1
        )


def test_practice_question_follows_free_text_request(client, monkeypatch):
    user = login_as(client)
    enroll(client, user)
    chat_id = chat(client)
    from backend.services.llm import LLM

    payloads = []

    def complete(self, task, payload):
        assert task == "question"
        payloads.append(payload)
        return {
            "question_text": "Which MQTT QoS level guarantees exactly-once delivery?",
            "answer_type": "single_choice",
            "options": [{"id": "a", "text": "QoS 0"}, {"id": "b", "text": "QoS 2"}],
            "answer_key": "b",
            "rubric": "QoS 2 is exactly once.",
            "topic_id": "topic_derivatives",
        }

    monkeypatch.setattr(LLM, "complete", complete)
    url = f"/api/chats/{chat_id}/tests"
    body = {"client_request_id": "free1", "request": "  questions about MQTT QoS  "}
    created = client.post(url, json=body)
    assert created.status_code == 201, created.text
    assert payloads[0]["student_request"] == "questions about MQTT QoS"
    assert payloads[0]["requested_topic_id"] is None
    # Replays are idempotent; a different request under the same ID conflicts.
    assert client.post(url, json=body).status_code == 200
    assert client.post(url, json={**body, "request": "limits"}).status_code == 409
    # Without free text the old payload shape still works.
    plain = client.post(url, json={"client_request_id": "plain1"})
    assert plain.status_code == 201, plain.text
    assert "student_request" not in payloads[-1]
