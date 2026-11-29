"""Subject management using browser sessions and teacher ownership."""

from typing import Annotated
import re
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from psycopg.errors import DeadlockDetected, LockNotAvailable

from backend.api.accounts import CurrentUser, Input, require_role, subject_access
from backend.api.knowledge import Service
from backend.core.helpers import ApiError, database
from backend.schemas.knowledge import DocumentPage
from backend.schemas.tutor import Subject
from backend.services.material_images import IMAGE_ERRORS, material_images
from backend.services.storage_cleanup import clean_deleted_files
from backend.services.subjects import delete_subject_data

router = APIRouter(prefix="/api/subjects", tags=["subjects"])


class SubjectInput(Input):
    name: str = Field(min_length=1, max_length=200)


class JoinCode(BaseModel):
    join_code: str


def public_subject(row: dict, teacher: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "teacher": {"id": teacher["id"], "display_name": teacher["display_name"]},
    }


@router.delete("/{subject_id}", status_code=204)
def delete_subject(subject_id: str, request: Request, user: CurrentUser) -> Response:
    db = database(request)
    try:
        with db.connection() as conn:
            subject = subject_access(conn, subject_id, user, "teacher")
            delete_subject_data(conn, subject)
    except (LockNotAvailable, DeadlockDetected):
        raise ApiError(409, "subject_busy", "This subject is busy. Retry deleting it shortly.") from None
    clean_deleted_files(db, request.app.state.settings.storage_dir)
    return Response(status_code=204)


@router.patch("/{subject_id}", response_model=Subject)
def update_subject(
    subject_id: str, body: SubjectInput, request: Request, user: CurrentUser
) -> dict:
    require_role(user, "teacher")
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, "teacher")
        row = conn.execute(
            "UPDATE subjects SET name=%s WHERE id=%s RETURNING *",
            (body.name, subject_id),
        ).fetchone()
    assert row is not None
    return public_subject(row, user)


@router.get("/{subject_id}/join-code", response_model=JoinCode)
def get_join_code(subject_id: str, request: Request, user: CurrentUser) -> dict:
    """Owning teacher only, so the code can be shared again after creation."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    return {"join_code": subject["join_code"]}


@router.get("/{subject_id}/materials", response_model=DocumentPage)
def list_materials(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    service: Service,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> DocumentPage:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user)
    return service.list_documents(subject["collection"], None, cursor, limit)


@router.delete("/{subject_id}/materials/{document_id}", status_code=204)
def remove_material(
    subject_id: str,
    document_id: UUID,
    request: Request,
    user: CurrentUser,
    service: Service,
) -> Response:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    service.delete(document_id, collection=subject["collection"], finished_only=True)
    return Response(status_code=204)


@router.get("/{subject_id}/materials/{document_id}/images/{image_id}")
def material_image(
    subject_id: str,
    document_id: UUID,
    image_id: str,
    request: Request,
    user: CurrentUser,
    service: Service,
) -> Response:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user)
        row = conn.execute(
            "SELECT filename FROM documents WHERE id=%s AND collection=%s AND status='ready' AND kind='file'",
            (document_id, subject["collection"]),
        ).fetchone()
    match = re.fullmatch(
        r"original|image-[0-5]|page-([1-9][0-9]{0,3})-([0-9]|[12][0-9]|3[01])", image_id
    )
    if not row or not match:
        raise HTTPException(404, "Illustration not found")
    pages = {int(match.group(1))} if match.group(1) else None
    try:
        images = material_images(
            service.settings.storage_dir / str(document_id), row["filename"], pages
        )
        image = next((item for item in images if item.id == image_id), None)
    except IMAGE_ERRORS:
        image = None
    if image is None:
        raise HTTPException(404, "Illustration not found")
    return Response(
        image.data,
        media_type=image.media_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
