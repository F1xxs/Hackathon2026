from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse, StreamingResponse
from starlette.background import BackgroundTask

from backend.core.security import authorize, require_admin, require_reader
from backend.schemas.knowledge import (
    Chunk,
    ChunkPage,
    Collection,
    ContextResponse,
    Document,
    DocumentPage,
    DownloadRequest,
    LinkBatch,
    LinkResult,
    SearchRequest,
    SearchResponse,
    Status,
    UploadResponse,
)
from backend.services.knowledge import KnowledgeService

router = APIRouter(
    prefix="/api/knowledge", tags=["knowledge"], dependencies=[Depends(require_reader)]
)


def get_service(request: Request) -> KnowledgeService:
    return request.app.state.knowledge


Service = Annotated[KnowledgeService, Depends(get_service)]


@router.post("/files", status_code=202, dependencies=[Depends(require_admin)])
def upload_files(
    service: Service,
    files: Annotated[
        list[UploadFile],
        File(description="Repeated files fields; each result is independent"),
    ],
    subject_id: Annotated[str, Form()],
    section_id: Annotated[UUID | None, Form()] = None,
    collection: Annotated[Collection | None, Form()] = None,
) -> UploadResponse:
    """Persist originals and queue extraction/embedding. Poll document status for completion."""
    return service.upload_files(
        files, collection, subject_id=subject_id, section_id=section_id
    )


@router.post("/links", status_code=202, dependencies=[Depends(require_admin)])
def save_links(batch: LinkBatch, service: Service) -> list[LinkResult]:
    """Save bookmarks and index their supplied titles/descriptions. Does not fetch URLs."""
    return service.save_links(batch)


@router.post("/downloads")
def download_files(
    request: DownloadRequest, service: Service, http_request: Request
) -> StreamingResponse:
    """Download up to 100 originals as a ZIP without holding the archive in RAM."""
    for document_id in request.document_ids:
        if (service.get_document(document_id).filename or "").lower().endswith(".pptx"):
            authorize(
                http_request.headers.get("authorization"), service.settings, admin=True
            )
    archive = service.create_download_archive(request.document_ids)

    def chunks() -> Iterator[bytes]:
        try:
            while block := archive.read(1024 * 1024):
                yield block
        finally:
            archive.close()

    return StreamingResponse(
        chunks(),
        media_type="application/zip",
        background=BackgroundTask(archive.close),
        headers={
            "Content-Disposition": 'attachment; filename="knowledge-files.zip"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/documents")
def list_documents(
    service: Service,
    collection: Annotated[Collection | None, Query()] = None,
    status: Status | None = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> DocumentPage:
    return service.list_documents(collection, status, cursor, limit)


@router.get("/documents/{document_id}")
def get_document(document_id: UUID, service: Service) -> Document:
    return service.get_document(document_id)


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: UUID, service: Service, request: Request
) -> FileResponse:
    document = service.get_document(document_id)
    if document.kind != "file":
        raise HTTPException(409, "This document is a bookmark; use its url")
    if (document.filename or "").lower().endswith(".pptx"):
        authorize(request.headers.get("authorization"), service.settings, admin=True)
    path = service.settings.storage_dir / str(document.id)
    if not path.is_file():
        raise HTTPException(410, "Original file is no longer available")
    return FileResponse(
        path,
        filename=document.filename,
        media_type="application/octet-stream",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.get("/documents/{document_id}/chunks")
def list_chunks(
    document_id: UUID,
    service: Service,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ChunkPage:
    document = service.get_document(document_id)
    if document.status != "ready":
        raise HTTPException(409, "Document is not indexed yet")
    with service.database.connection() as conn:
        rows = conn.execute(
            """
            SELECT id, document_id, ordinal, text, page FROM chunks
            WHERE document_id = %s AND ordinal >= %s ORDER BY ordinal LIMIT %s
        """,
            (document_id, offset, limit + 1),
        ).fetchall()
    return ChunkPage(
        items=[Chunk.model_validate(row) for row in rows[:limit]],
        next_offset=offset + limit if len(rows) > limit else None,
    )


@router.post(
    "/documents/{document_id}/retry",
    status_code=202,
    dependencies=[Depends(require_admin)],
)
def retry_document(document_id: UUID, service: Service) -> Document:
    return service.retry(document_id)


@router.delete(
    "/documents/{document_id}", status_code=204, dependencies=[Depends(require_admin)]
)
def delete_document(document_id: UUID, service: Service) -> Response:
    service.delete(document_id)
    return Response(status_code=204)


@router.post("/search")
def search(request: SearchRequest, service: Service) -> SearchResponse:
    """Cosine semantic search, optionally filtered by collection and/or document IDs."""
    return service.search(request)


@router.post("/context")
def retrieve_context(request: SearchRequest, service: Service) -> ContextResponse:
    """Agent tool: get bounded context with stable source references for citations."""
    return service.retrieve_context(request)
