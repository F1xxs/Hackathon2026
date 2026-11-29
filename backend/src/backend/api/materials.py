"""Teacher-owned course material uploads, scoped to the teacher's own subject."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from pydantic import BaseModel, Field

from backend.api.accounts import CurrentUser, require_role, subject_access
from backend.core.helpers import database
from backend.schemas.knowledge import (
    Document,
    LinkBatch,
    LinkCheckResponse,
    LinkInput,
    LinkPreviewFailure,
    LinkPreviewRequest,
    LinkPreviewSuccess,
    LinkResult,
    UploadResponse,
)
from backend.schemas.materials import (
    MaterialAssignment,
    MaterialTopic,
    TopicCreate,
    TopicUpdate,
)
from backend.services.extraction import LinkFetchError, fetch_link_page
from backend.services.knowledge import KnowledgeService
from backend.services.materials import MaterialTopics, material_topic

router = APIRouter(
    prefix="/api/subjects/{subject_id}",
    tags=["materials"],
)
preview_router = APIRouter(prefix="/api/materials", tags=["materials"])


@preview_router.post("/link-preview")
def preview_link(
    body: LinkPreviewRequest, request: Request, user: CurrentUser
) -> LinkPreviewSuccess | LinkPreviewFailure:
    """Extract a page for teacher review without creating a subject or material."""
    require_role(user, "teacher")
    try:
        title, content = fetch_link_page(str(body.url))
        content = content.replace("\x00", "").strip()
        if not content:
            raise LinkFetchError("No readable text was extracted from this page.")
        if len(content) > request.app.state.settings.max_text_chars:
            raise LinkFetchError(
                "Extracted text exceeds the configured character limit."
            )
    except LinkFetchError as exc:
        return LinkPreviewFailure(message=str(exc))
    return LinkPreviewSuccess(
        title=title or body.url.host or "Website source", content=content
    )


class AddLinks(BaseModel):
    links: list[LinkInput] = Field(min_length=1, max_length=100)
    topic_id: UUID | None = None


@router.post("/materials", status_code=202, response_model=UploadResponse)
def upload_materials(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    files: Annotated[
        list[UploadFile],
        File(description="Repeated files fields; each result is independent"),
    ],
    topic_id: Annotated[
        UUID | None,
        Form(
            description="Assign new sources to this topic. Duplicate sources retain their existing assignment."
        ),
    ] = None,
) -> UploadResponse:
    """Persist originals and queue extraction/embedding into this subject's own
    collection. The collection is resolved server-side from the subject the
    requesting teacher owns — never accepted from the client."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
        if topic_id is not None:
            material_topic(conn, subject_id, topic_id)
    knowledge: KnowledgeService = request.app.state.knowledge
    return knowledge.upload_files(files, subject["collection"], topic_id)


@router.post("/links", status_code=202, response_model=list[LinkResult])
def add_links(
    subject_id: str, body: AddLinks, request: Request, user: CurrentUser
) -> list[LinkResult]:
    """Saves bookmarks into this subject's own collection. Indexes only the
    supplied title/description until the teacher runs the check endpoint (or
    the background worker's best-effort fetch succeeds)."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    knowledge: KnowledgeService = request.app.state.knowledge
    return knowledge.save_links(
        LinkBatch(collection=subject["collection"], links=body.links),
        topic_id=body.topic_id,
    )


@router.post("/links/check", response_model=LinkCheckResponse)
def check_links(
    subject_id: str, request: Request, user: CurrentUser
) -> LinkCheckResponse:
    """Synchronously retries fetching every saved link in this subject and
    reports which ones failed. Successful fetches replace that link's indexed
    content with the real page text."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    knowledge: KnowledgeService = request.app.state.knowledge
    return LinkCheckResponse(results=knowledge.check_links(subject["collection"]))


def topic_service(request: Request) -> MaterialTopics:
    return MaterialTopics(database(request))


TopicsService = Annotated[MaterialTopics, Depends(topic_service)]


@router.get("/topics")
def list_topics(
    subject_id: str, user: CurrentUser, service: TopicsService
) -> list[MaterialTopic]:
    """Return the flat hierarchy with parent IDs and direct source counts."""
    return service.list_topics(subject_id, user)


@router.post("/topics", status_code=201)
def create_topic(
    subject_id: str, body: TopicCreate, user: CurrentUser, service: TopicsService
) -> MaterialTopic:
    return service.create(subject_id, user, body)


@router.patch("/topics/{topic_id}")
def update_topic(
    subject_id: str,
    topic_id: UUID,
    body: TopicUpdate,
    user: CurrentUser,
    service: TopicsService,
) -> MaterialTopic:
    """Rename or reparent a topic. A null parent_id moves it to the root."""
    return service.update(subject_id, topic_id, user, body)


@router.delete("/topics/{topic_id}", status_code=204)
def delete_topic(
    subject_id: str, topic_id: UUID, user: CurrentUser, service: TopicsService
) -> None:
    """Delete this topic and its sub-topics, preserving sources as unassigned."""
    service.delete(subject_id, topic_id, user)


@router.patch("/materials/topic")
def assign_materials(
    subject_id: str, body: MaterialAssignment, user: CurrentUser, service: TopicsService
) -> list[Document]:
    """Assign/move up to 100 sources atomically. A null topic_id unassigns them."""
    return service.assign(subject_id, user, body)


@router.delete("/materials/{document_id}", status_code=204)
def delete_material(
    subject_id: str, document_id: UUID, request: Request, user: CurrentUser
) -> None:
    """Permanently delete a source and its indexed chunks and original file."""
    with database(request).connection() as conn:
        subject = subject_access(conn, subject_id, user, "teacher")
    knowledge: KnowledgeService = request.app.state.knowledge
    knowledge.delete(document_id, collection=subject["collection"])
