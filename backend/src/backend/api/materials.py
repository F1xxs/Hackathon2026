"""Teacher-owned course material uploads, scoped to the teacher's own subject."""

from datetime import datetime
from uuid import UUID
from typing import Annotated

from fastapi import APIRouter, File, Request, UploadFile
from pydantic import BaseModel, Field

from backend.api.accounts import CurrentUser, require_role, subject_access
from backend.core.helpers import ApiError, database
from backend.schemas.material_review import MaterialReview
from backend.schemas.knowledge import (
    LinkBatch,
    LinkCheckResponse,
    LinkInput,
    LinkPreviewFailure,
    LinkPreviewRequest,
    LinkPreviewSuccess,
    LinkResult,
    UploadResponse,
)
from backend.services.extraction import MAX_EXTRACTED_TEXT_CHARS, LinkFetchError
from backend.services.website_import import fetch_website
from backend.services.knowledge import KnowledgeService
from backend.services.material_corrections import apply_material_correction

router = APIRouter(
    prefix="/api/subjects/{subject_id}",
    tags=["materials"],
)
preview_router = APIRouter(prefix="/api/materials", tags=["materials"])


@preview_router.post("/link-preview")
def preview_link(
    body: LinkPreviewRequest, request: Request, user: CurrentUser
) -> LinkPreviewSuccess | LinkPreviewFailure:
    """Snapshot main text and contextual images for review, without saving a source."""
    require_role(user, "teacher")
    try:
        title, content, images, warnings = fetch_website(str(body.url))
        content = content.replace("\x00", "").strip()
        if not content:
            raise LinkFetchError("No readable text was extracted from this page.")
        if len(content) > MAX_EXTRACTED_TEXT_CHARS:
            raise LinkFetchError("Extracted text exceeds the maximum character limit.")
    except LinkFetchError as exc:
        return LinkPreviewFailure(message=str(exc))
    return LinkPreviewSuccess(
        title=title or body.url.host or "Website source",
        content=content,
        images=images,
        warnings=warnings,
    )


class AddLinks(BaseModel):
    links: list[LinkInput] = Field(min_length=1, max_length=100)


@router.post("/materials", status_code=202, response_model=UploadResponse)
def upload_materials(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    files: Annotated[
        list[UploadFile],
        File(description="Repeated files fields; each result is independent"),
    ],
) -> UploadResponse:
    """Persist originals and queue extraction/embedding into this subject's own
    collection. The collection is resolved server-side from the subject the
    requesting teacher owns — never accepted from the client."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher", lock=True)
        knowledge: KnowledgeService = request.app.state.knowledge
        return knowledge.upload_files(files, subject["collection"])


@router.post("/links", status_code=202, response_model=list[LinkResult])
def add_links(
    subject_id: str, body: AddLinks, request: Request, user: CurrentUser
) -> list[LinkResult]:
    """Saves bookmarks into this subject's own collection. Indexes only the
    supplied title/description until the teacher runs the check endpoint (or
    the background worker's best-effort fetch succeeds)."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher", lock=True)
        knowledge: KnowledgeService = request.app.state.knowledge
        return knowledge.save_links(
            LinkBatch(collection=subject["collection"], links=body.links)
        )


@router.post("/links/check", response_model=LinkCheckResponse)
def check_links(
    subject_id: str, request: Request, user: CurrentUser
) -> LinkCheckResponse:
    """Synchronously retries fetching every saved link in this subject and
    reports which ones failed. Successful fetches replace that link's indexed
    content with the real page text."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher", lock=True)
        knowledge: KnowledgeService = request.app.state.knowledge
        return LinkCheckResponse(results=knowledge.check_links(subject["collection"]))


@router.get("/material-reviews")
def material_reviews(
    subject_id: str, request: Request, user: CurrentUser
) -> list[MaterialReview]:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
        rows = conn.execute(
            """
            SELECT d.id AS document_id, d.chunk_count AS total_passages, d.corrections AS applied_changes,
                jsonb_array_length(d.corrections) AS applied_corrections,
                CASE WHEN d.kind='link' OR d.status='failed' THEN 'unavailable'
                    WHEN d.status<>'ready' THEN 'waiting'
                    WHEN r.document_id IS NULL OR r.source_updated_at<>d.updated_at THEN 'queued'
                    ELSE r.status END AS status,
                CASE WHEN d.status='ready' AND r.source_updated_at=d.updated_at
                    THEN r.sections ELSE '[]'::jsonb END AS sections,
                CASE WHEN r.source_updated_at=d.updated_at THEN r.error END AS error,
                r.updated_at
            FROM documents d LEFT JOIN material_reviews r ON r.document_id=d.id
            WHERE d.collection=%s ORDER BY d.id
        """,
            (subject["collection"],),
        ).fetchall()
    return [MaterialReview.model_validate(row) for row in rows]


@router.post("/materials/{document_id}/review/retry", status_code=202)
def retry_material_review(
    subject_id: str, document_id: UUID, request: Request, user: CurrentUser
) -> dict[str, str]:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
        row = conn.execute(
            """
            UPDATE material_reviews r SET status='queued', error=NULL, updated_at=now()
            FROM documents d WHERE d.id=r.document_id AND d.id=%s
                AND d.collection=%s AND r.status='failed' AND d.status='ready'
            RETURNING r.document_id
        """,
            (document_id, subject["collection"]),
        ).fetchone()
        if row is None:
            raise ApiError(
                409,
                "review_not_retryable",
                "Only a failed review of an available source can be retried.",
            )
    return {"status": "queued"}


class ApplyCorrection(BaseModel):
    review_updated_at: datetime
    ordinal: int = Field(ge=0)
    issue_index: int = Field(ge=0)


@router.post("/materials/{document_id}/review/apply", status_code=202)
def apply_correction(
    subject_id: str,
    document_id: UUID,
    body: ApplyCorrection,
    request: Request,
    user: CurrentUser,
) -> dict[str, str]:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher", lock=True)
        apply_material_correction(
            conn,
            subject["collection"],
            document_id,
            body.review_updated_at,
            body.ordinal,
            body.issue_index,
        )
    return {"status": "queued"}
