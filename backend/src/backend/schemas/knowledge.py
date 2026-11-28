from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

Collection = Annotated[
    str, Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
]
Status = Literal["queued", "processing", "ready", "failed"]


class Document(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: Literal["file", "link"]
    title: str
    collection: str
    subject_id: str | None = None
    section_id: UUID | None = None
    filename: str | None
    media_type: str | None
    size_bytes: int
    url: str | None
    description: str
    status: Status
    error: str | None
    chunk_count: int
    created_at: datetime
    updated_at: datetime


class UploadResult(BaseModel):
    filename: str
    document: Document | None = None
    duplicate: bool = False
    section_conflict: bool = False
    error: str | None = None


class UploadResponse(BaseModel):
    results: list[UploadResult]


class DownloadRequest(BaseModel):
    document_ids: list[UUID] = Field(min_length=1, max_length=100)


class LinkInput(BaseModel):
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    description: str = Field(default="", max_length=50_000)

    @field_validator("title", "description")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if "\x00" in value or not value.strip() and value:
            raise ValueError("Text must not contain NUL or consist only of whitespace")
        return value

    @field_validator("url")
    @classmethod
    def no_credentials(cls, url: HttpUrl) -> HttpUrl:
        if url.username is not None or url.password is not None:
            raise ValueError("URLs must not contain credentials")
        return url


class LinkBatch(BaseModel):
    subject_id: str
    section_id: UUID | None = None
    collection: Collection | None = None
    links: list[LinkInput] = Field(min_length=1, max_length=100)


class LinkResult(BaseModel):
    document: Document
    duplicate: bool
    section_conflict: bool = False


class DocumentPage(BaseModel):
    items: list[Document]
    next_cursor: UUID | None


class Chunk(BaseModel):
    id: int
    document_id: UUID
    ordinal: int
    text: str
    page: int | None
    analysis_id: UUID | None = None
    slide: int | None = None


class ChunkPage(BaseModel):
    items: list[Chunk]
    next_offset: int | None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    collection: Collection | None = None
    subject_id: str | None = None
    section_id: UUID | None = None
    unassigned: bool = False
    document_ids: list[UUID] | None = Field(default=None, min_length=1, max_length=100)
    limit: int = Field(default=10, ge=1, le=50)
    min_score: float = Field(default=0.0, ge=-1.0, le=1.0)
    max_context_chars: int = Field(default=16_000, ge=100, le=100_000)

    @field_validator("query")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Query must contain text")
        return value.strip()


class SearchHit(BaseModel):
    chunk: Chunk
    score: float
    title: str
    collection: str
    kind: Literal["file", "link"]
    source_url: str | None
    download_url: str | None
    filename: str | None = None
    subject_id: str | None = None
    section: dict | None = None
    image_url: str | None = None


class SearchResponse(BaseModel):
    hits: list[SearchHit]


class ContextResponse(BaseModel):
    context: str
    sources: list[SearchHit]
