from pathlib import Path

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://knowledge:knowledge@localhost:5432/knowledge"
    storage_dir: Path = Path("data/files")
    admin_api_key: SecretStr = SecretStr("")
    agent_api_key: SecretStr = SecretStr("")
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
    allowed_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
    ]
    session_cookie_secure: bool = False
    auth_rate_limit: int = Field(default=30, ge=1)
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: SecretStr = SecretStr("")
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=45, ge=1, le=120)
    vision_base_url: str = "https://api.openai.com/v1"
    vision_api_key: SecretStr = SecretStr("")
    vision_model: str = ""
    analysis_version: int = Field(default=1, ge=1)
    provider_attempts: int = Field(default=3, ge=1, le=5)
    provider_backoff_seconds: float = Field(default=1, ge=0, le=10)
    vision_concurrency: int = Field(default=1, ge=1, le=4)
    tutor_max_images: int = Field(default=2, ge=0, le=4)
    max_document_pages: int = Field(default=200, ge=1, le=2000)
    max_presentation_slides: int = Field(default=200, ge=1, le=1000)
    max_image_pixels: int = Field(default=40_000_000, ge=100, le=100_000_000)
    max_image_dimension: int = Field(default=16384, ge=100, le=32768)
    preview_dimension: int = Field(default=1536, ge=100, le=2048)
    max_expanded_bytes: int = Field(default=100 * 1024 * 1024, ge=1024)
    max_derived_bytes: int = Field(default=256 * 1024 * 1024, ge=1024)
    conversion_timeout_seconds: int = Field(default=90, ge=1, le=180)
    conversion_memory_bytes: int = Field(default=4 * 1024**3, ge=256 * 1024**2)

    @property
    def derived_dir(self) -> Path:
        return self.storage_dir.parent / "derived"

    @model_validator(mode="after")
    def validate_configuration(self) -> "Settings":
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        admin, agent = (
            self.admin_api_key.get_secret_value(),
            self.agent_api_key.get_secret_value(),
        )
        if any(key and len(key) < 32 for key in (admin, agent)):
            raise ValueError("API keys must contain at least 32 characters")
        if admin and admin == agent:
            raise ValueError("Admin and agent keys must be different")
        return self

    @property
    def index_identity(self) -> str:
        return f"{self.embedding_base_url}|{self.embedding_model}|{self.embedding_dimensions}|{self.chunk_size}|{self.chunk_overlap}"
