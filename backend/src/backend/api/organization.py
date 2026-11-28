"""Subject/section organization and permission-checked material retrieval."""

from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse

from backend.api.accounts import CurrentUser, require_role, subject_access
from backend.api.knowledge import Service
from backend.api.materials import ManagedSubject
from backend.core.helpers import ApiError
from backend.schemas.knowledge import (
    Document,
    LinkBatch,
    LinkResult,
    SearchRequest,
    SearchResponse,
)
from backend.schemas.materials import (
    Analysis,
    MoveMaterial,
    Section,
    SectionInput,
    SectionOrder,
    SubjectLinks,
    TeacherAnalysis,
)
from backend.schemas.tutor import ErrorResponse
from backend.services.extraction import SUPPORTED_SUFFIXES
from backend.services.storage import image_path

router = APIRouter(
    prefix="/api/subjects/{subject_id}",
    tags=["organized materials"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)},
)


def readable_subject(subject_id: str, user: CurrentUser, service: Service) -> dict:
    with service.database.connection() as conn:
        return subject_access(conn, subject_id, user)


ReadableSubject = Annotated[dict, Depends(readable_subject)]


def scoped_material(
    material_id: UUID, subject: ReadableSubject, service: Service
) -> Document:
    material = service.get_document(material_id)
    if material.subject_id != subject["id"]:
        raise ApiError(404, "not_found", "Material not found.")
    return material


Material = Annotated[Document, Depends(scoped_material)]


@router.get("/sections")
def sections(subject: ReadableSubject, service: Service) -> list[Section]:
    with service.database.connection() as conn:
        return conn.execute(
            "SELECT * FROM material_sections WHERE subject_id=%s ORDER BY sort_order,id",
            (subject["id"],),
        ).fetchall()


@router.post("/sections", status_code=201)
def create_section(
    body: SectionInput, subject: ManagedSubject, service: Service
) -> Section:
    with service.database.connection() as conn:
        row = conn.execute(
            "INSERT INTO material_sections(id,subject_id,type,number,title,sort_order) VALUES (%s,%s,%s,%s,%s,%s) RETURNING *",
            (
                uuid4(),
                subject["id"],
                body.type,
                body.number,
                body.title,
                body.sort_order,
            ),
        ).fetchone()
    return Section.model_validate(row)


@router.patch("/sections/{section_id}")
def update_section(
    section_id: UUID, body: SectionInput, subject: ManagedSubject, service: Service
) -> Section:
    with service.database.connection() as conn:
        row = conn.execute(
            "UPDATE material_sections SET type=%s,number=%s,title=%s,sort_order=%s WHERE id=%s AND subject_id=%s RETURNING *",
            (
                body.type,
                body.number,
                body.title,
                body.sort_order,
                section_id,
                subject["id"],
            ),
        ).fetchone()
    if not row:
        raise ApiError(404, "not_found", "Section not found.")
    return Section.model_validate(row)


@router.delete("/sections/{section_id}", status_code=204)
def delete_section(
    section_id: UUID, subject: ManagedSubject, service: Service
) -> Response:
    with service.database.connection() as conn:
        if not conn.execute(
            "DELETE FROM material_sections WHERE id=%s AND subject_id=%s RETURNING id",
            (section_id, subject["id"]),
        ).fetchone():
            raise ApiError(404, "not_found", "Section not found.")
    return Response(status_code=204)


@router.put("/sections/order")
def reorder(
    body: SectionOrder, subject: ManagedSubject, service: Service
) -> list[Section]:
    with service.database.connection() as conn:
        rows = conn.execute(
            "SELECT id FROM material_sections WHERE subject_id=%s FOR UPDATE",
            (subject["id"],),
        ).fetchall()
        if len(body.section_ids) != len(set(body.section_ids)) or set(
            body.section_ids
        ) != {row["id"] for row in rows}:
            raise ApiError(
                422,
                "invalid_order",
                "Include each section in this subject exactly once.",
            )
        for position, section_id in enumerate(body.section_ids):
            conn.execute(
                "UPDATE material_sections SET sort_order=%s WHERE id=%s",
                (position, section_id),
            )
    return sections(subject, service)


@router.get("/materials/limits")
def limits(subject: ManagedSubject, service: Service) -> dict:
    config = service.settings
    return {
        "max_files": config.max_files_per_request,
        "max_file_bytes": config.max_file_bytes,
        "max_request_bytes": config.max_request_bytes,
        "supported_extensions": sorted(SUPPORTED_SUFFIXES),
    }


@router.post("/materials/links", status_code=202)
def save_links(
    body: SubjectLinks, subject: ManagedSubject, service: Service
) -> list[LinkResult]:
    return service.save_links(
        LinkBatch(
            subject_id=subject["id"], section_id=body.section_id, links=body.links
        )
    )


@router.post("/materials/search")
def search(
    body: SearchRequest, subject: ReadableSubject, service: Service
) -> SearchResponse:
    service.subject_collection(subject["id"], body.section_id)
    return service.search(
        body.model_copy(
            update={"subject_id": subject["id"], "collection": subject["collection"]}
        )
    )


@router.get("/materials/{material_id}")
def get_material(material: Material) -> Document:
    return material


@router.patch("/materials/{material_id}")
def move_material(
    body: MoveMaterial, material: Material, subject: ManagedSubject, service: Service
) -> Document:
    service.subject_collection(subject["id"], body.section_id)
    with service.database.connection() as conn:
        row = conn.execute(
            "UPDATE documents SET section_id=%s,updated_at=now() WHERE id=%s RETURNING *",
            (body.section_id, material.id),
        ).fetchone()
    return Document.model_validate(row)


@router.post("/materials/{material_id}/retry", status_code=202)
def retry(material: Material, subject: ManagedSubject, service: Service) -> Document:
    return service.retry(material.id)


@router.delete("/materials/{material_id}", status_code=204)
def delete(material: Material, subject: ManagedSubject, service: Service) -> Response:
    service.delete(material.id)
    return Response(status_code=204)


@router.get(
    "/materials/{material_id}/download",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            }
        }
    },
)
def download(material: Material, user: CurrentUser, service: Service) -> FileResponse:
    if (material.filename or "").lower().endswith(".pptx"):
        # Originals contain private speaker notes. Students use rendered slides instead.
        require_role(user, "teacher")
    if material.kind != "file":
        raise ApiError(409, "not_a_file", "Use the saved source URL for this link.")
    path = service.settings.storage_dir / str(material.id)
    if not path.is_file():
        raise HTTPException(410, "Original file is no longer available")
    return FileResponse(
        path,
        filename=material.filename,
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


@router.get(
    "/materials/{material_id}/analysis", response_model=list[TeacherAnalysis | Analysis]
)
def analyses(material: Material, user: CurrentUser, service: Service) -> list[dict]:
    if user["role"] != "teacher" and material.status != "ready":
        raise ApiError(409, "not_ready", "Material is not indexed yet.")
    with service.database.connection() as conn:
        rows = conn.execute(
            "SELECT * FROM material_analyses WHERE material_id=%s AND analysis_version=%s ORDER BY position",
            (material.id, service.settings.analysis_version),
        ).fetchall()
    for row in rows:
        if user["role"] != "teacher":
            row.pop("teacher_notes", None)
        row["image_url"] = (
            f"/api/subjects/{material.subject_id}/materials/{material.id}/analysis/{row['id']}/image"
            if row["image_name"]
            else None
        )
    return rows


@router.get(
    "/materials/{material_id}/analysis/{analysis_id}/image",
    response_class=FileResponse,
    responses={
        200: {
            "content": {
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}}
            }
        }
    },
)
def preview(
    analysis_id: UUID, material: Material, user: CurrentUser, service: Service
) -> FileResponse:
    if user["role"] != "teacher" and material.status != "ready":
        raise ApiError(409, "not_ready", "Material is not indexed yet.")
    with service.database.connection() as conn:
        row = conn.execute(
            "SELECT image_name FROM material_analyses WHERE id=%s AND material_id=%s",
            (analysis_id, material.id),
        ).fetchone()
    if not row or not row["image_name"]:
        raise ApiError(404, "not_found", "Preview not found.")
    path = image_path(service.settings, material.id, row["image_name"])
    if not path.is_file():
        raise HTTPException(410, "Preview missing; regenerate derived files.")
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
