import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from starlette.requests import Request

from backend.core.config import Settings
from backend.schemas.knowledge import SearchRequest
from backend.workers.indexer import IndexWorker
from tests.helpers import enroll, login_as

URL = "/api/subjects/sub_math/materials"


def prepare_subject(client: TestClient) -> str:
    student = login_as(client)
    enroll(client, student)
    login_as(client, "teacher@example.edu", "teacher")
    return student


def test_teacher_bulk_upload_and_scoped_status_browsing(
    client: TestClient, settings: Settings
) -> None:
    prepare_subject(client)
    # Teacher sessions work independently of knowledge-service API keys.
    settings.admin_api_key = settings.agent_api_key = SecretStr("")
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "UPDATE subjects SET collection='course_handbook' WHERE id='sub_math'"
        )
        conn.execute("""INSERT INTO documents(id,kind,title,collection,status)
                     VALUES ('00000000-0000-0000-0000-000000000001','file','Private','private','ready')""")
    response = client.post(
        URL,
        files=[
            ("files", ("cats.txt", b"Cats are household pets.")),
            ("files", ("same.md", b"Cats are household pets.")),
            ("files", ("space.txt", b"Rocket propulsion.")),
            ("files", ("unsupported.exe", b"not a document")),
        ],
    )
    assert response.status_code == 202, response.text
    results = response.json()["results"]
    assert results[0]["document"]["collection"] == "course_handbook"
    assert results[0]["document"]["status"] == "queued"
    assert results[1]["duplicate"]
    assert results[1]["document"]["id"] == results[0]["document"]["id"]
    assert results[3]["error"] and results[3]["document"] is None
    assert (
        settings.storage_dir / results[0]["document"]["id"]
    ).read_bytes() == b"Cats are household pets."
    page = client.get(URL, params={"limit": 1, "status": "queued"}).json()
    assert len(page["items"]) == 1 and page["next_cursor"]
    next_page = client.get(
        URL, params={"limit": 1, "cursor": page["next_cursor"]}
    ).json()
    assert len(next_page["items"]) == 1 and next_page["next_cursor"] is None
    assert all(
        item["collection"] == "course_handbook"
        for item in page["items"] + next_page["items"]
    )
    service = client.app.state.knowledge
    worker = IndexWorker(service.database, service.embeddings, service.settings)
    while job := worker.claim():
        worker.process(job)
    assert len(client.get(URL, params={"status": "ready"}).json()["items"]) == 2
    hits = service.search(
        SearchRequest(query="kitten", collection="course_handbook", min_score=0.8)
    ).hits
    assert hits and str(hits[0].chunk.document_id) == results[0]["document"]["id"]
    assert response.headers["cache-control"] == "no-store"


def test_upload_authorization_happens_before_multipart_parsing(
    client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unexpected_parse(*args, **kwargs):
        raise AssertionError("Unauthorized request must not parse uploads")

    with monkeypatch.context() as patch:
        patch.setattr(Request, "form", unexpected_parse)
        assert client.post(URL, content=b"invalid multipart").status_code == 401
    student = login_as(client)
    enroll(client, student)
    with monkeypatch.context() as patch:
        patch.setattr(Request, "form", unexpected_parse)
        assert client.post(URL, content=b"invalid multipart").status_code == 403
        assert client.get(URL).status_code == 403
    login_as(client, "teacher@example.edu", "teacher")
    with monkeypatch.context() as patch:
        patch.setattr(Request, "form", unexpected_parse)
        assert client.post(URL, headers={"X-CSRF-Token": "invalid"}).status_code == 403
        assert (
            client.post(
                URL, headers={"Origin": "https://untrusted.example"}
            ).status_code
            == 403
        )
        assert client.post("/api/subjects/missing/materials").status_code == 404
    login_as(client, "unrelated@example.edu", "teacher")
    with monkeypatch.context() as patch:
        patch.setattr(Request, "form", unexpected_parse)
        assert client.post(URL).status_code == 404
        assert client.get(URL).status_code == 404
    assert list(settings.storage_dir.iterdir()) == []
    with client.app.state.knowledge.database.connection() as conn:
        assert conn.execute("SELECT count(*) AS n FROM documents").fetchone()["n"] == 0


def test_teacher_upload_limits_and_rejected_collection_override(
    client: TestClient, settings: Settings
) -> None:
    prepare_subject(client)
    assert client.post(URL).status_code == 422
    assert (
        client.post(URL, files={"unexpected": ("notes.txt", b"text")}).status_code
        == 422
    )
    assert (
        client.post(
            URL, data={"collection": "private"}, files={"files": ("notes.txt", b"text")}
        ).status_code
        == 422
    )
    assert (
        client.post(
            URL, files=[("files", (f"{i}.txt", b"text")) for i in range(6)]
        ).status_code
        == 400
    )
    response = client.post(
        URL, files={"files": ("large.txt", b"x" * (settings.max_file_bytes + 1))}
    )
    assert response.status_code == 202
    assert response.json()["results"][0]["error"]
    assert (
        client.post(
            URL,
            files={"files": ("oversized.txt", b"x" * (settings.max_request_bytes + 1))},
        ).status_code
        == 413
    )
    assert client.get(URL).json()["items"] == []
    assert not list(settings.storage_dir.iterdir())


def test_revoked_subject_ownership_blocks_upload(client: TestClient) -> None:
    prepare_subject(client)
    other_teacher = login_as(client, "other-teacher@example.edu", "teacher")
    login_as(client, "teacher@example.edu", "teacher")
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "UPDATE subjects SET teacher_id=%s WHERE id='sub_math'", (other_teacher,)
        )
    assert client.post(URL, files={"files": ("notes.txt", b"text")}).status_code == 404
