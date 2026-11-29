from uuid import uuid4

from backend.schemas.llm import ExtractedQuestions, TutorReply
from backend.services.llm import LLM
from tests.helpers import chat, enroll, login_as


PNG = b"\x89PNG\r\n\x1a\n"


def test_source_images_require_subject_access_and_disappear_after_deletion(client):
    login_as(client, "owner@example.edu", "teacher")
    subject = client.post("/api/subjects", json={"name": "Illustrations"}).json()["id"]
    document = client.post(
        f"/api/subjects/{subject}/materials",
        files={"files": ("figure.png", PNG, "image/png")},
    ).json()["results"][0]["document"]["id"]
    db = client.app.state.knowledge.database
    with db.connection() as conn:
        conn.execute("UPDATE documents SET status='ready' WHERE id=%s", (document,))
    url = f"/api/subjects/{subject}/materials/{document}/images/original"
    response = client.get(url)
    assert response.status_code == 200
    assert response.content == PNG
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert client.get(url.replace("original", "page-0-0")).status_code == 404
    student = login_as(client)
    assert client.get(url).status_code == 404
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO memberships(subject_id,user_id) VALUES (%s,%s)",
            (subject, student),
        )
    assert client.get(url).status_code == 200
    login_as(client, "other@example.edu", "teacher")
    assert client.get(url).status_code == 404
    login_as(client, "owner@example.edu", "teacher")
    other_subject = client.post("/api/subjects", json={"name": "Other"}).json()["id"]
    assert client.get(url.replace(subject, other_subject)).status_code == 404
    assert (
        client.delete(f"/api/subjects/{subject}/materials/{document}").status_code
        == 204
    )
    assert client.get(url).status_code == 404


def test_question_image_is_validated_and_survives_history_reload(client, monkeypatch):
    enroll(client, login_as(client))
    cid = chat(client)
    document = uuid4()
    service = client.app.state.knowledge
    (service.settings.storage_dir / str(document)).write_bytes(PNG)
    with service.database.connection() as conn:
        conn.execute(
            "INSERT INTO documents(id,kind,title,collection,filename,status) VALUES (%s,'file','Message flow','sub_math','flow.png','ready')",
            (document,),
        )
        conn.execute(
            "INSERT INTO chunks(document_id,ordinal,text,embedding) VALUES (%s,0,'A publisher sends a message to a broker, which routes it to subscribers.','[0,0,1]')",
            (document,),
        )
    url = f"/api/subjects/sub_math/materials/{document}/images/original"

    def complete(self, task, payload):
        if task == "extract_questions":
            return ExtractedQuestions(questions=[])
        assert payload["source_images"][0]["url"] == url
        return TutorReply.model_validate(
            {
                "teacher_question_ids": [],
                "content": "Consider the message flow.",
                "questions": [
                    {
                        "topic_id": "topic_derivatives",
                        "question_text": "In the illustrated flow, what routes messages from publishers to subscribers?",
                        "answer_type": "free_text",
                        "rubric": "The broker routes messages.",
                        "image_urls": [url, "https://example.com/invented.png"],
                    }
                ],
            }
        )

    monkeypatch.setattr(LLM, "complete", complete)
    response = client.post(
        f"/api/chats/{cid}/messages",
        json={
            "content": "Create a test about message routing.",
            "client_message_id": "image-test",
        },
    )
    assert response.status_code == 201, response.text
    question = response.json()["assistant_message"]["test"]
    assert question["image_urls"] == [url]
    history = client.get(f"/api/chats/{cid}/messages").json()["items"]
    assert history[-1]["test"]["image_urls"] == [url]
    detail = client.get(f"/api/chats/{cid}/tests/{question['test_id']}").json()
    assert detail["test"]["image_urls"] == [url]


def test_website_snapshot_indexes_context_and_serves_embedded_image(client):
    import base64
    from backend.workers.indexer import IndexWorker

    login_as(client, "web-owner@example.edu", "teacher")
    subject = client.post("/api/subjects", json={"name": "Networking"}).json()["id"]
    markup = f"""<main><h1>MQTT</h1><p>The broker routes messages by topic.</p><figure><img alt="Routing diagram" src="data:image/png;base64,{base64.b64encode(PNG).decode()}"><figcaption>Section: Publish and subscribe. Nearby text: Subscribers receive matching topics. Original image URL: https://example.com/flow.png</figcaption></figure></main>"""
    uploaded = client.post(
        f"/api/subjects/{subject}/materials",
        files={"files": ("website.html", markup.encode(), "text/html")},
    )
    assert uploaded.status_code == 202
    document = uploaded.json()["results"][0]["document"]["id"]
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while job := worker.claim():
        worker.process(job)
    saved = client.get(f"/api/subjects/{subject}/materials").json()["items"][0]
    assert saved["status"] == "ready"
    with service.database.connection() as conn:
        chunks = conn.execute(
            "SELECT text FROM chunks WHERE document_id=%s", (document,)
        ).fetchall()
    indexed = "\n".join(row["text"] for row in chunks)
    assert "Subscribers receive matching topics" in indexed
    assert "https://example.com/flow.png" in indexed
    assert "base64" not in indexed
    image = client.get(f"/api/subjects/{subject}/materials/{document}/images/image-0")
    assert image.status_code == 200
    assert image.content == PNG
