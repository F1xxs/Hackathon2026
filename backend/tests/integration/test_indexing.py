from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from time import monotonic, sleep
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from backend.core.config import Settings
from backend.db.database import Database
from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN, AGENT
from tests.material_helpers import index_all, upload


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
    assert len(provider["calls"]) == 2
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
