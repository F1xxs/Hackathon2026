from backend.schemas.llm import AnalyticsReply
from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as

URL = "/api/subjects/sub_math/analytics/assistant"
PERIOD = {"from": "2020-01-01T00:00:00Z", "to": "2100-01-01T00:00:00Z"}


def test_teacher_asks_about_aggregated_statistics(client, monkeypatch):
    from backend.core.helpers import uid

    student = login_as(client)
    enroll(client, student)
    cid = chat(client)
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content,analytics_status) VALUES (%s,%s,'user','My secret wording',%s)",
            (uid("msg"), cid, "completed"),
        )

    calls = []

    def complete(self, task, payload):
        calls.append((task, payload))
        return AnalyticsReply(content="Derivatives need the most attention.")

    monkeypatch.setattr(LLM, "complete", complete)
    question = {"messages": [{"role": "user", "content": "What should I revisit?"}]}

    # Students cannot use the teacher assistant.
    assert client.post(URL, params=PERIOD, json=question).status_code == 403

    login_as(client, "teacher@example.edu", "teacher")
    answer = client.post(URL, params=PERIOD, json=question)
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"content": "Derivatives need the most attention."}

    task, payload = calls[0]
    assert task == "analytics_chat"
    assert payload["subject_name"] == "Calculus"
    assert payload["conversation"] == question["messages"]
    statistics = payload["statistics"]
    assert {"topics", "frequent_questions", "tests", "weekly_activity"} <= statistics.keys()
    assert statistics["weekly_activity"]["summary"]["student_prompt_count"] == 1
    # Only aggregates reach the model: no raw student wording or identities.
    assert "My secret wording" not in str(payload)
    assert student not in str(payload)


def test_assistant_requires_a_teacher_question_last(client, monkeypatch):
    student = login_as(client)
    enroll(client, student)
    login_as(client, "teacher@example.edu", "teacher")
    monkeypatch.setattr(
        LLM, "complete", lambda *args: AnalyticsReply(content="unused")
    )
    ends_with_reply = {
        "messages": [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello"},
        ]
    }
    assert client.post(URL, params=PERIOD, json=ends_with_reply).status_code == 422
    bad_zone = {"messages": [{"role": "user", "content": "Hi"}], "timezone": "Mars/Base"}
    assert client.post(URL, params=PERIOD, json=bad_zone).status_code == 422
