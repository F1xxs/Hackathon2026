from tests.helpers import enroll, login_as


def test_teacher_create_rename_upload_and_material_scope(client):
    teacher_id = login_as(client, "owner@example.edu", "teacher")
    created = client.post("/api/subjects", json={"name": " Biology "})
    assert created.status_code == 201, created.text
    subject = created.json()
    subject_id = subject["id"]
    assert subject["name"] == "Biology"
    assert subject["teacher"]["id"] == teacher_id
    assert subject["join_code"]
    assert client.get("/api/subjects").json()["items"] == [
        {key: value for key, value in subject.items() if key != "join_code"}
    ]
    assert client.get(f"/api/subjects/{subject_id}/materials").json()["items"] == []
    join_code = client.get(f"/api/subjects/{subject_id}/join-code")
    assert join_code.status_code == 200, join_code.text
    assert join_code.json() == {"join_code": subject["join_code"]}

    upload = client.post(
        f"/api/subjects/{subject_id}/materials",
        files=[
            (
                "files",
                ("notes.txt", b"Plants use sunlight to make glucose.", "text/plain"),
            ),
            (
                "files",
                ("unsupported.exe", b"not supported", "application/octet-stream"),
            ),
        ],
    )
    assert upload.status_code == 202, upload.text
    results = upload.json()["results"]
    assert results[0]["document"]["collection"] == subject_id
    assert results[1]["error"]
    material_id = results[0]["document"]["id"]

    renamed = client.patch(
        f"/api/subjects/{subject_id}", json={"name": "Plant biology"}
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Plant biology"
    listed = client.get(f"/api/subjects/{subject_id}/materials").json()["items"]
    assert [item["id"] for item in listed] == [material_id]

    second = client.post("/api/subjects", json={"name": "History"}).json()["id"]
    assert client.get(f"/api/subjects/{second}/materials").json()["items"] == []
    assert (
        client.patch(f"/api/subjects/{subject_id}", json={"name": " "}).status_code
        == 422
    )

    login_as(client)
    joined = client.post("/api/subjects/join", json={"code": subject["join_code"]})
    assert joined.status_code == 201, joined.text
    assert joined.json()["id"] == subject_id
    assert joined.json()["name"] == "Plant biology"
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 200


def test_student_and_other_teacher_cannot_manage_subjects(client):
    login_as(client, "owner@example.edu", "teacher")
    subject_id = client.post("/api/subjects", json={"name": "Biology"}).json()["id"]
    login_as(client, "other@example.edu", "teacher")
    assert (
        client.patch(
            f"/api/subjects/{subject_id}", json={"name": "Changed"}
        ).status_code
        == 404
    )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 404
    assert client.get(f"/api/subjects/{subject_id}/join-code").status_code == 404
    assert (
        client.post(
            f"/api/subjects/{subject_id}/materials",
            files={"files": ("notes.txt", b"notes", "text/plain")},
        ).status_code
        == 404
    )

    student_id = login_as(client)
    assert client.get(f"/api/subjects/{subject_id}/join-code").status_code == 403
    assert client.post("/api/subjects", json={"name": "Not allowed"}).status_code == 403
    assert (
        client.patch(
            f"/api/subjects/{subject_id}", json={"name": "Changed"}
        ).status_code
        == 403
    )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 404
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO memberships(subject_id,user_id) VALUES (%s,%s)",
            (subject_id, student_id),
        )
    assert client.get(f"/api/subjects/{subject_id}/materials").status_code == 200
    assert (
        client.post(
            f"/api/subjects/{subject_id}/materials",
            files={"files": ("notes.txt", b"notes", "text/plain")},
        ).status_code
        == 403
    )
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/subjects", json={"name": "No CSRF"}).status_code == 403


def test_teacher_chat_keeps_student_conversations_private(client, monkeypatch):
    from backend.services.llm import LLM
    from tests.helpers import chat, enroll

    student_id = login_as(client)
    enroll(client, student_id)
    student_chat = chat(client)
    login_as(client, "teacher@example.edu", "teacher")
    created = client.post(
        "/api/subjects/sub_math/chats", json={"title": "Teacher preparation"}
    )
    assert created.status_code == 201
    teacher_chat = created.json()["id"]
    monkeypatch.setattr(
        LLM, "complete", lambda *args: {"content": "A teaching hint.", "question": None}
    )
    reply = client.post(
        f"/api/chats/{teacher_chat}/messages",
        json={
            "content": "Help prepare a lesson",
            "client_message_id": "teacher-message",
        },
    )
    assert reply.status_code == 201
    assert reply.json()["assistant_message"]["content"] == "A teaching hint."
    from datetime import UTC, datetime, timedelta

    current = datetime.now(UTC)
    period = {
        "from": (current - timedelta(days=1)).isoformat(),
        "to": (current + timedelta(days=1)).isoformat(),
    }
    dashboard = client.get("/api/subjects/sub_math/dashboard", params=period)
    assert dashboard.status_code == 200
    assert dashboard.json()["data"]["activity"]["summary"]["student_prompt_count"] == 0
    assert dashboard.json()["data"]["activity"]["summary"]["active_students"] == 0
    assert [
        row["id"] for row in client.get("/api/subjects/sub_math/chats").json()["items"]
    ] == [teacher_chat]
    assert client.get(f"/api/chats/{student_chat}/messages").status_code == 404
    login_as(client)
    assert client.get(f"/api/chats/{teacher_chat}/messages").status_code == 404
    login_as(client, "other-teacher@example.edu", "teacher")
    assert client.post("/api/subjects/sub_math/chats", json={}).status_code == 404


def test_teacher_cannot_view_another_teachers_dashboard(client):
    enroll(client, login_as(client))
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
