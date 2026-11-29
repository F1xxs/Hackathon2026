from pathlib import Path

from backend.core.helpers import generation_lock
from backend.services.storage_cleanup import clean_deleted_files
from backend.workers.indexer import IndexWorker
from tests.helpers import chat, enroll, login_as, material_question


def upload(client, subject_id, text=b"Course notes"):
    response = client.post(
        f"/api/subjects/{subject_id}/materials",
        files={"files": ("notes.txt", text, "text/plain")},
    )
    assert response.status_code == 202, response.text
    return response.json()["results"][0]["document"]["id"]


def test_delete_subject_removes_all_evidence_enrollments_and_originals(client):
    student = login_as(client)
    enroll(client, student)
    live, hidden = chat(client), chat(client)
    material_question(client)
    assert client.delete(f"/api/chats/{hidden}").status_code == 204
    service = client.app.state.knowledge
    db = service.database
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO question_clusters VALUES ('cluster','topic_derivatives','Why?')"
        )
        for index, cid in enumerate((live, hidden), start=1):
            conn.execute(
                "INSERT INTO test_presentations(id,chat_id,question_id,question_version,request) VALUES (%s,%s,'q1',1,'{}')",
                (f"test{index}", cid),
            )
            conn.execute(
                "INSERT INTO chat_messages(id,chat_id,role,content,topic_id,cluster_id) VALUES (%s,%s,'user','Why?','topic_derivatives','cluster')",
                (f"message{index}", cid),
            )
            conn.execute(
                "INSERT INTO chat_messages(id,chat_id,role,content,reply_to,references_test_id) VALUES (%s,%s,'assistant','Feedback',%s,%s)",
                (f"reply{index}", cid, f"message{index}", f"test{index}"),
            )
            conn.execute(
                """INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,
                answer,attempt_number,grading_method) VALUES (%s,%s,%s,'q1',1,'answer','{}',%s,'ai')""",
                (f"attempt{index}", f"test{index}", student, index),
            )
        conn.execute(
            "INSERT INTO teaching_insights(subject_id,period_from,period_to) VALUES ('sub_math','2026-11-01','2026-12-01')"
        )
    login_as(client, "teacher@example.edu", "teacher")
    assert (
        client.post(
            "/api/subjects/sub_math/chats", json={"title": "Teacher chat"}
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/subjects/sub_math/links",
            json={
                "links": [
                    {
                        "url": "https://example.com/notes",
                        "title": "A bookmark",
                        "description": "Course notes",
                    }
                ]
            },
        ).status_code
        == 202
    )
    other = client.post("/api/subjects", json={"name": "Keep this subject"}).json()
    kept_document = upload(client, other["id"])
    documents = [upload(client, "sub_math", f"Notes {i}".encode()) for i in range(4)]
    worker = IndexWorker(db, service.embeddings, service.settings)
    with db.connection() as conn:
        for document_id, status in zip(
            documents, ("queued", "processing", "failed", "ready"), strict=True
        ):
            conn.execute(
                "UPDATE documents SET status=%s WHERE id=%s", (status, document_id)
            )
        conn.execute(
            "INSERT INTO chunks(document_id,ordinal,text,embedding) VALUES (%s,0,'Notes','[1,0,0]')",
            (documents[-1],),
        )
    claimed = worker.claim([documents[0]])
    assert claimed is not None
    login_as(client)
    assert (
        client.post("/api/subjects/join", json={"code": other["join_code"]}).status_code
        == 201
    )
    other_chat = client.post(f"/api/subjects/{other['id']}/chats", json={}).json()["id"]
    url = "/api/subjects/sub_math"
    assert client.delete(url).status_code == 403
    login_as(client, "unrelated@example.edu", "teacher")
    assert client.delete(url).status_code == 404
    login_as(client, "teacher@example.edu", "teacher")
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.delete(url).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    assert client.delete(url).status_code == 204
    assert client.delete(url).status_code == 404
    # A previously claimed indexing job must not recreate its deleted records.
    worker.process(claimed)
    with db.connection() as conn:
        for table in (
            "subjects",
            "memberships",
            "chats",
            "topics",
            "practice_questions",
            "teaching_insights",
        ):
            column = "id" if table == "subjects" else "subject_id"
            assert (
                conn.execute(
                    f"SELECT count(*) AS n FROM {table} WHERE {column}='sub_math'"
                ).fetchone()["n"]
                == 0
            )
        for table in (
            "chat_messages",
            "test_presentations",
            "test_attempts",
            "question_clusters",
            "chunks",
            "pending_file_deletions",
        ):
            assert (
                conn.execute(f"SELECT count(*) AS n FROM {table}").fetchone()["n"] == 0
            )
        assert (
            conn.execute(
                "SELECT count(*) AS n FROM documents WHERE collection='sub_math'"
            ).fetchone()["n"]
            == 0
        )
        assert conn.execute(
            "SELECT 1 FROM app_users WHERE id=%s", (student,)
        ).fetchone()
    assert all(
        not (service.settings.storage_dir / document).exists() for document in documents
    )
    assert (service.settings.storage_dir / kept_document).exists()
    assert [s["id"] for s in client.get("/api/subjects").json()["items"]] == [
        other["id"]
    ]
    login_as(client)
    assert [s["id"] for s in client.get("/api/subjects").json()["items"]] == [
        other["id"]
    ]
    assert client.get(f"/api/chats/{live}/messages").status_code == 404
    assert client.get(f"/api/chats/{other_chat}/messages").status_code == 200
    assert client.post("/api/subjects/join", json={"code": "MATHAA"}).status_code == 404


def test_busy_subject_deletion_rolls_back_and_can_be_retried(client):
    from backend.api.accounts import subject_access

    enroll(client, login_as(client))
    cid = chat(client)
    login_as(client, "teacher@example.edu", "teacher")
    db = client.app.state.knowledge.database
    url = "/api/subjects/sub_math"
    with generation_lock(db, "chat:" + cid):
        assert client.delete(url).status_code == 409
    with db.connection() as conn:
        teacher = conn.execute(
            "SELECT * FROM app_users WHERE id='teacher_1'"
        ).fetchone()
        subject_access(conn, "sub_math", teacher, "teacher", lock=True)
        assert client.delete(url).status_code == 409
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO teaching_insights(subject_id,period_from,period_to) VALUES ('sub_math','2026-11-01','2026-12-01')"
        )
    with db.connection() as conn:
        conn.execute("SELECT * FROM teaching_insights FOR UPDATE")
        assert client.delete(url).status_code == 409
    # The failed deletion got past the chat deletes before encountering the
    # locked summary. The transaction must restore the complete subject.
    login_as(client)
    assert client.get(f"/api/chats/{cid}/messages").status_code == 200
    login_as(client, "teacher@example.edu", "teacher")
    assert client.delete(url).status_code == 204


def test_original_file_cleanup_is_durable_and_retried(client, monkeypatch):
    login_as(client, "teacher@example.edu", "teacher")
    subject = client.post("/api/subjects", json={"name": "Temporary"}).json()["id"]
    document = upload(client, subject)
    service = client.app.state.knowledge
    path = service.settings.storage_dir / document
    original_unlink = Path.unlink

    def fail_once(self, *args, **kwargs):
        if self == path:
            raise PermissionError("Storage temporarily unavailable")
        return original_unlink(self, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_once)
        assert client.delete(f"/api/subjects/{subject}").status_code == 204
    assert path.exists()
    with service.database.connection() as conn:
        assert conn.execute(
            "SELECT 1 FROM pending_file_deletions WHERE document_id=%s", (document,)
        ).fetchone()
    clean_deleted_files(service.database, service.settings.storage_dir)
    assert not path.exists()
    with service.database.connection() as conn:
        assert conn.execute("SELECT 1 FROM pending_file_deletions").fetchone() is None
