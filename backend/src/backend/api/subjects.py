"""Subject management using browser sessions and teacher ownership."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, Field

from backend.api.accounts import CurrentUser, Input, require_role, subject_access
from backend.api.knowledge import Service
from backend.core.helpers import database
from backend.schemas.knowledge import DocumentPage
from backend.schemas.tutor import Subject

router = APIRouter(prefix="/api/subjects", tags=["subjects"])


class SubjectInput(Input):
    name: str = Field(min_length=1, max_length=200)


class JoinCode(BaseModel):
    join_code: str | None


def public_subject(row: dict, teacher: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "teacher": {"id": teacher["id"], "display_name": teacher["display_name"]},
    }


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
def remove_failed_material(
    subject_id: str,
    document_id: UUID,
    request: Request,
    user: CurrentUser,
    service: Service,
) -> Response:
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    service.delete(document_id, collection=subject["collection"], failed_only=True)
    return Response(status_code=204)
