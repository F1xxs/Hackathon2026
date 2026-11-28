"""Teacher-session access to subject materials, scoped by subject ownership."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from backend.api.accounts import CurrentUser, subject_access
from backend.api.knowledge import Service
from backend.core.helpers import ApiError
from backend.schemas.knowledge import DocumentPage, Status, UploadResponse
from backend.schemas.tutor import ErrorResponse

router = APIRouter(
    prefix="/api/subjects/{subject_id}/materials",
    tags=["subject materials"],
    responses={
        code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 413, 422)
    },
)


def managed_subject(subject_id: str, user: CurrentUser, service: Service) -> dict:
    with service.database.connection() as conn:
        return subject_access(conn, subject_id, user, "teacher")


ManagedSubject = Annotated[dict, Depends(managed_subject)]


@router.post(
    "",
    status_code=202,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["files"],
                        "additionalProperties": False,
                        "properties": {
                            "section_id": {
                                "type": "string",
                                "format": "uuid",
                                "description": "Optional; omitted means Unassigned",
                            },
                            "files": {
                                "type": "array",
                                "minItems": 1,
                                "items": {"type": "string", "format": "binary"},
                            },
                        },
                    }
                }
            },
        }
    },
)
async def upload_materials(
    request: Request, subject: ManagedSubject, service: Service
) -> UploadResponse:
    """Upload repeated files fields; the server selects the subject's collection."""
    # Parse only after session, CSRF, role and ownership checks have succeeded.
    async with request.form(
        max_files=service.settings.max_files_per_request, max_fields=1
    ) as form:
        section_value = form.get("section_id")
        try:
            section_id = (
                UUID(section_value)
                if isinstance(section_value, str) and section_value
                else None
            )
        except ValueError:
            raise ApiError(422, "invalid_input", "Invalid section ID.") from None
        await run_in_threadpool(service.subject_collection, subject["id"], section_id)
        files: list[UploadFile] = []
        for name, value in form.multi_items():
            if name == "section_id" and isinstance(value, str):
                continue
            if name != "files" or not isinstance(value, UploadFile):
                raise ApiError(422, "invalid_input", "Only files fields are accepted.")
            files.append(value)
        if not files:
            raise ApiError(422, "invalid_input", "Provide at least one file.")
        return await run_in_threadpool(
            service.upload_files,
            files,
            subject["collection"],
            subject_id=subject["id"],
            section_id=section_id,
        )


@router.get("")
def list_materials(
    subject: ManagedSubject,
    service: Service,
    status: Status | None = None,
    cursor: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    section_id: UUID | None = None,
    unassigned: bool = False,
) -> DocumentPage:
    """Browse only this subject's materials and monitor indexing status."""
    service.subject_collection(subject["id"], section_id)
    return service.list_documents(
        subject["collection"],
        status,
        cursor,
        limit,
        subject_id=subject["id"],
        section_id=section_id,
        unassigned=unassigned,
    )
