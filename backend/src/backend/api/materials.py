"""Teacher-owned course material uploads, scoped to the teacher's own subject."""

from typing import Annotated

from fastapi import APIRouter, File, Request, UploadFile

from backend.api.accounts import CurrentUser, subject_access
from backend.core.helpers import database
from backend.schemas.knowledge import UploadResponse
from backend.services.knowledge import KnowledgeService

router = APIRouter(
    prefix="/api/subjects/{subject_id}",
    tags=["materials"],
)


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
        subject = subject_access(conn, subject_id, user, "teacher")
    knowledge: KnowledgeService = request.app.state.knowledge
    return knowledge.upload_files(files, subject["collection"])
