from concurrent.futures import ThreadPoolExecutor

from backend.schemas.llm import Classification, InsightItem, InsightText
from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as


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
        lambda *args: Classification(
            topic_name="Derivatives",
            representative_question="How does differentiation work?",
        ),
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
        lambda *args: InsightText(
            summary="Unsupported",
            topics_needing_attention=[
                InsightItem(topic_id="unknown", observation="Invalid")
            ],
            topics_with_stronger_understanding=[],
        ),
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
