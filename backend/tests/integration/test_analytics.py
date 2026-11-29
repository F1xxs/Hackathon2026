from uuid import uuid4

from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as, material_question


def test_dashboard_metrics_periods_and_background_analysis(client, monkeypatch):

    from psycopg.types.json import Jsonb

    from backend.core.helpers import uid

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
    assert client.delete(f"/api/chats/{chat_id}").status_code == 204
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

    def complete(self, task, payload):
        if task == "classify":
            from backend.schemas.llm import Classification

            return Classification(
                topic_name="Derivatives",
                representative_question="When should I use derivatives?",
            )
        if task == "insights":
            from backend.schemas.llm import InsightItem, InsightText

            return InsightText(
                summary="Review derivatives.",
                topics_needing_attention=[
                    InsightItem(
                        topic_id="topic_derivatives",
                        observation="One incorrect first answer.",
                        suggested_action="Practice the power rule.",
                    )
                ],
                topics_with_stronger_understanding=[],
            )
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


def test_teacher_clears_old_statistics_without_removing_chats(client, monkeypatch):
    from datetime import UTC, datetime

    from backend.api import analytics

    monkeypatch.setattr(analytics, "now", lambda: datetime(2026, 11, 29, tzinfo=UTC))
    user = login_as(client)
    enroll(client, user)
    cid = chat(client)
    material_question(client)
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        for name, timestamp in (("old", "2026-11-01T12:00:00Z"), ("new", "2026-11-15T00:00:00Z")):
            conn.execute(
                "INSERT INTO chat_messages(id,chat_id,role,content,created_at,analytics_status,topic_id) VALUES (%s,%s,'user','Question',%s,'completed','topic_derivatives')",
                (name, cid, timestamp),
            )
            conn.execute(
                "INSERT INTO test_presentations(id,chat_id,question_id,question_version,request,presented_at) VALUES (%s,%s,'q1',1,'{}',%s)",
                (name, cid, timestamp),
            )
        conn.execute(
            """INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,
            answer,attempt_number,submitted_at,grading_status,result,grading_method)
            VALUES ('old','old',%s,'q1',1,'old','{}',1,'2026-11-02','completed','incorrect','answer_key'),
                   ('late','old',%s,'q1',1,'late','{}',2,'2026-11-16','completed','correct','answer_key'),
                   ('new','new',%s,'q1',1,'new','{}',3,'2026-11-16','completed','correct','answer_key')""",
            (user, user, user),
        )
    url = "/api/subjects/sub_math/analytics"
    cutoff = {"before": "2026-11-15T00:00:00Z"}
    assert client.delete(url, params=cutoff).status_code == 403
    login_as(client, "another-teacher@example.edu", "teacher")
    assert client.delete(url, params=cutoff).status_code == 404
    login_as(client, "teacher@example.edu", "teacher")
    params = {"from": "2026-11-01T00:00:00Z", "to": "2026-12-01T00:00:00Z"}
    before = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert before["topics"]["total_student_prompts"] == 2
    assert before["tests"]["summary"]["first_attempt"]["accuracy"] == 0
    # A completed cached summary must disappear as soon as cleanup commits.
    with db.connection() as conn:
        conn.execute("UPDATE teaching_insights SET status='ready',data='{\"summary\":\"Stale summary\"}'")
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.delete(url, params=cutoff).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    for value in ("2026-11-15", "2026-11-15T00:00:00", "2100-01-01T00:00:00Z"):
        assert client.delete(url, params={"before": value}).status_code == 422
    assert client.delete(url, params=cutoff).status_code == 204
    # An earlier cutoff cannot restore previously cleared statistics.
    assert client.delete(url, params={"before": params["from"]}).status_code == 204
    after = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert after["topics"]["total_student_prompts"] == 1
    assert after["tests"]["summary"]["first_attempt"]["accuracy"] == 1
    assert after["activity"]["summary"]["student_prompt_count"] == 1
    assert after["insights"]["status"] == "pending"
    assert after["insights"]["summary"] is None
    questions = client.get(url + "/tests/questions", params=params).json()["data"]["items"]
    assert questions[0]["retry"]["students_retried"] == 0
    assert client.delete(url, params={"before": "2026-11-29T00:00:00Z"}).status_code == 204
    cleared = client.get("/api/subjects/sub_math/dashboard", params=params).json()["data"]
    assert cleared["topics"]["total_student_prompts"] == 0
    assert cleared["tests"]["summary"]["presented_count"] == 0
    login_as(client)
    assert len(client.get(f"/api/chats/{cid}/messages").json()["items"]) == 2
    assert client.get(f"/api/chats/{cid}/tests/old").status_code == 200
