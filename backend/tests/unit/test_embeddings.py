import httpx
import pytest

from backend.core.config import Settings
from backend.services.embeddings import EmbeddingError, Embeddings


@pytest.mark.parametrize(
    "data",
    [
        [],
        [{"index": 0, "embedding": [1, 0]}],
        [{"index": 0, "embedding": [0, 0, 0]}],
        [{"index": 1, "embedding": [1, 0, 0]}],
        [{"index": 0, "embedding": ["bad", 0, 0]}],
    ],
)
def test_reject_invalid_vectors(data: list) -> None:
    embeddings = Embeddings(Settings(_env_file=None, embedding_dimensions=3))
    embeddings.client.close()
    embeddings.client = httpx.Client(
        base_url="https://provider.test/",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": data})
        ),
    )
    try:
        with pytest.raises(EmbeddingError):
            embeddings.embed(["query"])
    finally:
        embeddings.close()


def test_configuration_rejects_ambiguous_auth_and_chunks() -> None:
    with pytest.raises(ValueError, match="different"):
        Settings(_env_file=None, admin_api_key="a" * 32, agent_api_key="a" * 32)
    with pytest.raises(ValueError, match="32"):
        Settings(_env_file=None, admin_api_key="short")
    with pytest.raises(ValueError, match="overlap"):
        Settings(_env_file=None, chunk_size=100, chunk_overlap=100)
