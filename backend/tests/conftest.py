import json
import os
from collections.abc import Iterator
from pathlib import Path
from uuid import uuid4

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import make_conninfo

from backend.core.config import Settings
from backend.main import create_app
from backend.services.embeddings import Embeddings
from tests.visual_helpers import visual_runtime  # noqa: F401 - shared pytest fixture


@pytest.fixture
def provider() -> dict:
    return {"fail": False, "calls": []}


@pytest.fixture
def settings(tmp_path: Path) -> Iterator[Settings]:
    dsn = os.environ.get("TEST_DATABASE_URL")
    if not dsn:
        pytest.skip(
            "Set TEST_DATABASE_URL to run PostgreSQL/pgvector integration tests"
        )
    schema = "knowledge_test_" + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public")
        conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
    try:
        yield Settings(
            _env_file=None,
            database_url=make_conninfo(dsn, options=f"-c search_path={schema},public"),
            storage_dir=tmp_path / "files",
            admin_api_key="a" * 32,
            agent_api_key="b" * 32,
            embedding_dimensions=3,
            embedding_batch_size=2,
            chunk_size=200,
            chunk_overlap=30,
            worker_enabled=False,
            provider_backoff_seconds=0,
            allowed_origins=["http://testserver"],
            max_file_bytes=4096,
            max_request_bytes=16384,
            max_files_per_request=5,
        )
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema))
            )


@pytest.fixture
def client(
    settings: Settings,
    provider: dict,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> Iterator[TestClient]:
    if "visual_runtime" in request.fixturenames:
        settings.max_file_bytes = 1024 * 1024
        settings.max_request_bytes = 5 * 1024 * 1024

    def respond(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        provider["calls"].append(payload)
        if provider["fail"] or (
            provider.get("fail_after") is not None
            and len(provider["calls"]) > provider["fail_after"]
        ):
            return httpx.Response(503)
        data = []
        for index, text in enumerate(payload["input"]):
            text = text.lower()
            # Controlled vectors verify DB cosine ranking; no real provider or paid calls.
            vector = (
                [1.0, 0, 0]
                if any(word in text for word in ("cat", "kitten", "feline"))
                else (
                    [0, 1.0, 0]
                    if any(word in text for word in ("rocket", "space"))
                    else [0, 0, 1.0]
                )
            )
            data.append({"index": index, "embedding": vector})
        return httpx.Response(200, json={"data": list(reversed(data))})

    original_init = Embeddings.__init__

    def init(embeddings: Embeddings, config: Settings) -> None:
        original_init(embeddings, config)
        embeddings.client.close()
        embeddings.client = httpx.Client(
            base_url="https://embeddings.test/v1/",
            transport=httpx.MockTransport(respond),
        )

    monkeypatch.setattr(Embeddings, "__init__", init)
    with TestClient(create_app(settings)) as test_client:
        yield test_client
