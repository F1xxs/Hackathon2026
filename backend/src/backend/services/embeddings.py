import math

import httpx

from backend.core.config import Settings
from backend.services.provider import request_json


class EmbeddingError(RuntimeError):
    pass


class Embeddings:
    """OpenAI-compatible embeddings; shared by ingestion and query retrieval."""

    def __init__(self, settings: Settings):
        self.settings = settings
        key = settings.embedding_api_key.get_secret_value()
        self.client = httpx.Client(
            base_url=settings.embedding_base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(60, connect=10),
            follow_redirects=False,
        )

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            data_response = request_json(
                self.client,
                "embeddings",
                {
                    "model": self.settings.embedding_model,
                    "input": texts,
                    "dimensions": self.settings.embedding_dimensions,
                },
                self.settings,
                task="embedding",
                model=self.settings.embedding_model,
            )
            data = data_response["data"]
            if len(data) != len(texts) or {item["index"] for item in data} != set(
                range(len(texts))
            ):
                raise ValueError("Embedding count or indices do not match input")
            vectors = [
                item["embedding"]
                for item in sorted(data, key=lambda item: item["index"])
            ]
            for vector in vectors:
                if (
                    len(vector) != self.settings.embedding_dimensions
                    or not all(
                        isinstance(value, (int, float)) and math.isfinite(value)
                        for value in vector
                    )
                    or not any(vector)
                ):
                    raise ValueError("Invalid embedding dimensions or values")
            return vectors
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            raise EmbeddingError(
                "Embedding provider unavailable or returned invalid vectors"
            ) from exc

    def close(self) -> None:
        self.client.close()
