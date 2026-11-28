from pathlib import Path

from pydantic import BaseModel, Field, SecretStr, model_validator


class KnowledgeSettings(BaseModel):
    database_url: str = "postgresql://knowledge:knowledge@localhost:5432/knowledge"
    storage_dir: Path = Path("data/files")
    embedding_api_key: SecretStr = SecretStr("")
    embedding_base_url: str = "https://api.openai.com/v1"
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = Field(default=1536, ge=1, le=2000)
    embedding_batch_size: int = Field(default=32, ge=1, le=128)
    max_file_bytes: int = Field(default=25 * 1024 * 1024, ge=1)
    max_request_bytes: int = Field(default=250 * 1024 * 1024, ge=1)
    max_files_per_request: int = Field(default=100, ge=1, le=1000)
    max_text_chars: int = Field(default=2_000_000, ge=1000)
    chunk_size: int = Field(default=1200, ge=100, le=4000)
    chunk_overlap: int = Field(default=200, ge=0)
    worker_enabled: bool = True
    rag_min_score: float = Field(default=0.2, ge=-1.0, le=1.0)

    @model_validator(mode="after")
    def validate_chunk_overlap(self) -> "KnowledgeSettings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        return self

    @property
    def index_identity(self) -> str:
        return f"{self.embedding_base_url}|{self.embedding_model}|{self.embedding_dimensions}|{self.chunk_size}|{self.chunk_overlap}"
