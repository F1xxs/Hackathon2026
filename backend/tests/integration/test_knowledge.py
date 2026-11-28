from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from time import monotonic, sleep
from uuid import UUID, uuid4
from zipfile import ZipFile

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.db.database import Database
from backend.schemas.knowledge import SearchRequest
from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN, AGENT, knowledge_subject


def index_all(client: TestClient) -> None:
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while job := worker.claim():
        worker.process(job)


def upload(
    client: TestClient,
    text: bytes = b"Cats are friendly household pets.",
    collection: str = "default",
) -> dict:
    response = client.post(
        "/api/knowledge/files",
        headers=ADMIN,
        data={
            "collection": collection,
            "subject_id": knowledge_subject(client, collection),
        },
        files=[("files", ("cats.txt", text, "text/plain"))],
    )
    assert response.status_code == 202, response.text
    return response.json()["results"][0]["document"]


def test_bulk_upload_validation_deduplication_and_download(
    client: TestClient, settings: Settings
) -> None:
    response = client.post(
        "/api/knowledge/files",
        headers=ADMIN,
        data={"subject_id": knowledge_subject(client)},
        files=[
            ("files", ("../../cats.txt", b"Cats are pets.")),
            ("files", ("duplicate.md", b"Cats are pets.")),
            ("files", ("virus.exe", b"bad")),
            ("files", ("empty.txt", b"")),
            ("files", ("large.txt", b"x" * 4097)),
        ],
    )
    assert response.status_code == 202, response.text
    results = response.json()["results"]
    document = results[0]["document"]
    assert document["filename"] == "cats.txt"
    assert document["status"] == "queued"
    assert results[1]["duplicate"]
    assert results[1]["document"]["id"] == document["id"]
    assert all(result["error"] for result in results[2:])
    assert len(list(settings.storage_dir.iterdir())) == 1
    response = client.get(
        f"/api/knowledge/documents/{document['id']}/download", headers=AGENT
    )
    assert response.content == b"Cats are pets."
    assert "attachment" in response.headers["content-disposition"]
    # The same content can be assigned to a different collection.
    assert upload(client, b"Cats are pets.", "other")["id"] != document["id"]


def test_bulk_download_archive(client: TestClient) -> None:
    first = upload(client, b"First document")
    second = upload(client, b"Second document")
    response = client.post(
        "/api/knowledge/downloads",
        headers=AGENT,
        json={"document_ids": [first["id"], second["id"], first["id"]]},
    )
    assert response.status_code == 200, response.text
    with ZipFile(BytesIO(response.content)) as archive:
        assert len(archive.namelist()) == 2
        assert archive.read(f"{first['id']}/cats.txt") == b"First document"
        assert archive.read(f"{second['id']}/cats.txt") == b"Second document"
    assert (
        client.post(
            "/api/knowledge/downloads",
            headers=AGENT,
            json={"document_ids": [str(uuid4())]},
        ).status_code
        == 404
    )


def test_roles_limits_and_validation(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/knowledge/documents").status_code == 401
    assert (
        client.post(
            "/api/knowledge/files", headers=AGENT, content=b"invalid multipart"
        ).status_code
        == 403
    )
    assert (
        client.post("/api/knowledge/links", headers=AGENT, json={}).status_code == 403
    )
    assert (
        client.delete(f"/api/knowledge/documents/{uuid4()}", headers=AGENT).status_code
        == 403
    )
    assert (
        client.post(
            "/api/knowledge/search", headers=AGENT, json={"query": " "}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/knowledge/files",
            headers=ADMIN,
            content=b"x" * 17000,
        ).status_code
        == 413
    )
    response = client.post(
        "/api/knowledge/files",
        headers=ADMIN,
        data={"subject_id": knowledge_subject(client)},
        files=[("files", (f"{i}.txt", b"x")) for i in range(6)],
    )
    assert response.status_code == 400
    response = client.post(
        "/api/knowledge/files",
        headers=ADMIN,
        data={"collection": "../private"},
        files={"files": ("a.txt", b"text")},
    )
    assert response.status_code == 422


def test_semantic_search_filters_context_and_navigation(
    client: TestClient, provider: dict
) -> None:
    cats = upload(client, b"Felines are friendly household pets. " * 20)
    rockets = upload(client, b"Rocket propulsion and space travel.", "science")
    assert (
        client.post(
            "/api/knowledge/search", headers=AGENT, json={"query": "kitten"}
        ).json()["hits"]
        == []
    )
    index_all(client)
    response = client.post(
        "/api/knowledge/search",
        headers=AGENT,
        json={"query": "kitten", "min_score": 0.8, "limit": 3},
    )
    assert response.status_code == 200, response.text
    hits = response.json()["hits"]
    assert hits and all(hit["chunk"]["document_id"] == cats["id"] for hit in hits)
    assert hits[0]["score"] == pytest.approx(1.0)
    assert hits[0]["download_url"].endswith("/download")
    assert max(len(call["input"]) for call in provider["calls"]) <= 2
    filtered = client.post(
        "/api/knowledge/search",
        headers=AGENT,
        json={
            "query": "space",
            "collection": "science",
            "document_ids": [rockets["id"]],
        },
    ).json()
    assert filtered["hits"][0]["chunk"]["document_id"] == rockets["id"]
    assert (
        client.post(
            "/api/knowledge/search",
            headers=AGENT,
            json={
                "query": "kitten",
                "collection": "science",
                "document_ids": [cats["id"]],
            },
        ).json()["hits"]
        == []
    )
    response = client.post(
        "/api/knowledge/context",
        headers=AGENT,
        json={"query": "kitten", "max_context_chars": 150},
    ).json()
    assert 0 < len(response["context"]) <= 150
    assert response["sources"]
    assert f"chunk:{response['sources'][0]['chunk']['id']}" in response["context"]
    page = client.get(
        f"/api/knowledge/documents/{cats['id']}/chunks?limit=1", headers=AGENT
    ).json()
    assert page["items"][0]["ordinal"] == 0
    assert page["next_offset"] == 1
    page2 = client.get(
        f"/api/knowledge/documents/{cats['id']}/chunks?offset=1&limit=1", headers=AGENT
    ).json()
    assert page2["items"][0]["ordinal"] == 1
    assert client.app.state.knowledge.retrieve_context(
        SearchRequest(query="kitten")
    ).sources


def test_link_bookmarks_dedup_and_search(client: TestClient) -> None:
    payload = {
        "collection": "references",
        "subject_id": knowledge_subject(client, "references"),
        "links": [
            {
                "url": "https://example.org/guide",
                "title": "Pet guide",
                "description": "Advice for cats and kittens",
            }
        ],
    }
    response = client.post("/api/knowledge/links", headers=ADMIN, json=payload)
    assert response.status_code == 202, response.text
    document_id = response.json()[0]["document"]["id"]
    assert client.post("/api/knowledge/links", headers=ADMIN, json=payload).json()[0][
        "duplicate"
    ]
    index_all(client)
    hit = client.post(
        "/api/knowledge/search",
        headers=AGENT,
        json={"query": "feline", "collection": "references"},
    ).json()["hits"][0]
    assert hit["source_url"] == "https://example.org/guide"
    assert hit["download_url"] is None
    assert (
        client.get(
            f"/api/knowledge/documents/{document_id}/download", headers=AGENT
        ).status_code
        == 409
    )
    for url in (
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://name:password@example.org",
    ):
        payload["links"][0]["url"] = url
        assert (
            client.post("/api/knowledge/links", headers=ADMIN, json=payload).status_code
            == 422
        )


def test_failure_retry_delete_and_cascade(
    client: TestClient, settings: Settings, provider: dict
) -> None:
    document = upload(client)
    document_id = document["id"]
    provider["fail"] = True
    index_all(client)
    failed = client.get(f"/api/knowledge/documents/{document_id}", headers=AGENT).json()
    assert failed["status"] == "failed"
    assert failed["chunk_count"] == 0
    assert (
        client.post(
            "/api/knowledge/search", headers=AGENT, json={"query": "cat"}
        ).status_code
        == 503
    )
    provider["fail"] = False
    assert (
        client.post(
            f"/api/knowledge/documents/{document_id}/retry", headers=ADMIN
        ).status_code
        == 202
    )
    index_all(client)
    assert (
        client.get(f"/api/knowledge/documents/{document_id}", headers=AGENT).json()[
            "status"
        ]
        == "ready"
    )
    assert (
        client.post(
            f"/api/knowledge/documents/{document_id}/retry", headers=ADMIN
        ).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/knowledge/documents/{document_id}", headers=ADMIN
        ).status_code
        == 204
    )
    assert not (settings.storage_dir / document_id).exists()
    assert (
        client.get(f"/api/knowledge/documents/{document_id}", headers=AGENT).status_code
        == 404
    )
    with client.app.state.knowledge.database.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"] == 0


def test_failed_later_batch_removes_partial_index(
    client: TestClient, provider: dict
) -> None:
    document_id = upload(client, b"Cats are friendly pets. " * 100)["id"]
    provider["fail_after"] = 1
    index_all(client)
    assert len(provider["calls"]) == 1 + client.app.state.settings.provider_attempts
    assert (
        client.get(f"/api/knowledge/documents/{document_id}", headers=AGENT).json()[
            "status"
        ]
        == "failed"
    )
    with client.app.state.knowledge.database.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM chunks").fetchone()["n"] == 0


def test_unreadable_text_fails_without_index(client: TestClient) -> None:
    document_id = upload(client, b"\xff\xfe\xff")["id"]
    index_all(client)
    result = client.get(f"/api/knowledge/documents/{document_id}", headers=AGENT).json()
    assert result["status"] == "failed"
    assert result["chunk_count"] == 0
    assert (
        client.get(
            f"/api/knowledge/documents/{document_id}/download", headers=AGENT
        ).content
        == b"\xff\xfe\xff"
    )


def test_pagination_and_processing_conflicts(client: TestClient) -> None:
    documents = [upload(client, f"Document {i}".encode()) for i in range(3)]
    page = client.get(
        "/api/knowledge/documents?limit=2&status=queued", headers=AGENT
    ).json()
    assert len(page["items"]) == 2
    page2 = client.get(
        f"/api/knowledge/documents?limit=2&cursor={page['next_cursor']}", headers=AGENT
    ).json()
    assert len(page2["items"]) == 1
    assert page2["next_cursor"] is None
    assert {item["id"] for item in page["items"] + page2["items"]} == {
        item["id"] for item in documents
    }
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    job = worker.claim()
    document_id = job["id"]
    assert (
        client.delete(
            f"/api/knowledge/documents/{document_id}", headers=ADMIN
        ).status_code
        == 409
    )
    assert (
        client.get(
            f"/api/knowledge/documents/{document_id}/chunks", headers=AGENT
        ).status_code
        == 409
    )
    worker.process(job)


def test_queue_recovery_and_fencing(client: TestClient) -> None:
    document_id = UUID(upload(client)["id"])
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    old_job = worker.claim()
    with service.database.connection() as conn:
        conn.execute(
            "UPDATE documents SET updated_at = updated_at - %s WHERE id = %s",
            (timedelta(minutes=6), document_id),
        )
    new_job = worker.claim()
    assert new_job["id"] == old_job["id"]
    assert new_job["job_token"] != old_job["job_token"]
    worker.process(new_job)
    worker.process(old_job)
    assert service.get_document(document_id).status == "ready"
    assert service.get_document(document_id).chunk_count > 0


def test_parallel_claims_are_unique(client: TestClient) -> None:
    for i in range(4):
        upload(client, f"Document {i}".encode())
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    with ThreadPoolExecutor(max_workers=4) as executor:
        jobs = list(executor.map(lambda _: worker.claim(), range(4)))
    assert len({job["id"] for job in jobs}) == 4


def test_background_worker_and_restart_persistence(
    client: TestClient, settings: Settings
) -> None:
    document_id = UUID(upload(client)["id"])
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    worker.start()
    try:
        deadline = monotonic() + 5
        while (
            service.get_document(document_id).status != "ready"
            and monotonic() < deadline
        ):
            sleep(0.05)
        assert service.get_document(document_id).status == "ready"
    finally:
        worker.close()
    reopened = Database(settings)
    reopened.open()
    try:
        with reopened.connection() as conn:
            assert (
                conn.execute(
                    "SELECT status FROM documents WHERE id = %s", (document_id,)
                ).fetchone()["status"]
                == "ready"
            )
    finally:
        reopened.pool.close()


def test_reject_incompatible_index_configuration(
    client: TestClient, settings: Settings
) -> None:
    other = Database(settings.model_copy(update={"embedding_model": "different-model"}))
    with pytest.raises(RuntimeError, match="differs"):
        other.open()
