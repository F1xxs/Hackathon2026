"""Subject management using browser sessions and teacher ownership."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, File, Query, Request, UploadFile
from pydantic import Field

from backend.api.accounts import CurrentUser, Input, require_role, subject_access
from backend.api.knowledge import Service
from backend.core.helpers import database, uid
from backend.schemas.knowledge import DocumentPage, UploadResponse
from backend.schemas.tutor import Subject

router = APIRouter(prefix="/api/subjects", tags=["subjects"])


class SubjectInput(Input):
    name: str = Field(min_length=1, max_length=200)


def public_subject(row: dict, teacher: dict) -> dict:
    return {
        "id": row["id"],
        "name": row["name"],
        "teacher": {"id": teacher["id"], "display_name": teacher["display_name"]},
    }


@router.post("", status_code=201, response_model=Subject)
def create_subject(body: SubjectInput, request: Request, user: CurrentUser) -> dict:
    require_role(user, "teacher")
    subject_id = uid("sub")
    with database(request).connection() as conn:
        row = conn.execute(
            "INSERT INTO subjects(id,name,teacher_id,collection) VALUES (%s,%s,%s,%s) RETURNING *",
            (subject_id, body.name, user["id"], subject_id),
        ).fetchone()
    assert row is not None
    return public_subject(row, user)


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


@router.post("/{subject_id}/materials", status_code=202, response_model=UploadResponse)
def upload_materials(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    service: Service,
    files: Annotated[list[UploadFile], File()],
) -> UploadResponse:
    require_role(user, "teacher")
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    return service.upload_files(files, subject["collection"])
