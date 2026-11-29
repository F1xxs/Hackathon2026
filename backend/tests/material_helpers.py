from fastapi.testclient import TestClient

from backend.workers.indexer import IndexWorker
from tests.helpers import ADMIN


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
        data={"collection": collection},
        files=[("files", ("cats.txt", text, "text/plain"))],
    )
    assert response.status_code == 202, response.text
    return response.json()["results"][0]["document"]
