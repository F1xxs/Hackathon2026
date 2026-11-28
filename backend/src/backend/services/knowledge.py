import hashlib
import json
import logging
import mimetypes
import os
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO
from uuid import UUID, uuid4
from zipfile import ZIP_STORED, ZipFile

from fastapi import HTTPException
from psycopg import Connection
from psycopg.rows import DictRow
from starlette.datastructures import UploadFile

from backend.core.config import Settings
from backend.db.database import Database
from backend.schemas.knowledge import (
    Chunk,
    ContextResponse,
    Document,
    DocumentPage,
    LinkBatch,
    LinkResult,
    SearchHit,
    SearchRequest,
    SearchResponse,
    UploadResponse,
    UploadResult,
)
from backend.services.embeddings import Embeddings
from backend.services.extraction import SUPPORTED_SUFFIXES
from backend.services.storage import remove_material_files, validate_content

logger = logging.getLogger(__name__)


class KnowledgeService:
    def __init__(self, database: Database, embeddings: Embeddings, settings: Settings):
        self.database = database
        self.embeddings = embeddings
        self.settings = settings

    def subject_collection(
        self,
        subject_id: str | None,
        section_id: UUID | None = None,
        collection: str | None = None,
    ) -> str:
        if not subject_id:
            raise HTTPException(422, "An explicit subject_id is required")
        with self.database.connection() as conn:
            subject = conn.execute(
                "SELECT collection FROM subjects WHERE id=%s", (subject_id,)
            ).fetchone()
            if not subject:
                raise HTTPException(404, "Subject not found")
            if (
                section_id
                and not conn.execute(
                    "SELECT 1 FROM material_sections WHERE id=%s AND subject_id=%s",
                    (section_id, subject_id),
                ).fetchone()
            ):
                raise HTTPException(404, "Section not found in this subject")
        if collection is not None and collection != subject["collection"]:
            raise HTTPException(422, "Collection does not match the explicit subject")
        return subject["collection"]

    def get_document(self, document_id: UUID) -> Document:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = %s", (document_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found")
        return Document.model_validate(row)

    def upload_files(
        self,
        files: Sequence[UploadFile],
        collection: str | None = None,
        *,
        subject_id: str | None = None,
        section_id: UUID | None = None,
    ) -> UploadResponse:
        """Stream spooled uploads to UUID paths; isolate each file's validation result."""
        collection = self.subject_collection(subject_id, section_id, collection)
        results: list[UploadResult] = []
        try:
            for upload in files:
                # Treat Windows and POSIX filenames alike; never use them as storage paths.
                filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
                result = UploadResult(filename=filename)
                results.append(result)
                suffix = Path(filename).suffix.lower()
                if (
                    not filename
                    or len(filename) > 255
                    or any(ord(character) < 32 for character in filename)
                    or suffix not in SUPPORTED_SUFFIXES
                ):
                    result.error = "Unsupported filename/type; supported: " + ", ".join(
                        sorted(SUPPORTED_SUFFIXES)
                    )
                    continue
                document_id = uuid4()
                destination = self.settings.storage_dir / str(document_id)
                digest = hashlib.sha256()
                size = 0
                database_write_started = False
                try:
                    with destination.open("xb") as output:
                        while block := upload.file.read(1024 * 1024):
                            size += len(block)
                            if size > self.settings.max_file_bytes:
                                raise ValueError(
                                    "File exceeds the configured byte limit"
                                )
                            digest.update(block)
                            output.write(block)
                        output.flush()
                        os.fsync(output.fileno())
                    if not size:
                        raise ValueError("Empty files are not supported")
                    validate_content(destination, filename, self.settings)
                    # A document becomes visible to the worker only after the file is closed.
                    database_write_started = True
                    with self.database.connection() as conn:
                        row = conn.execute(
                            """
                            INSERT INTO documents (id, kind, title, collection, filename, media_type, size_bytes, sha256, subject_id, section_id)
                            VALUES (%s, 'file', %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (collection, sha256) DO NOTHING RETURNING *
                        """,
                            (
                                document_id,
                                filename,
                                collection,
                                filename,
                                mimetypes.guess_type(filename)[0]
                                or "application/octet-stream",
                                size,
                                digest.hexdigest(),
                                subject_id,
                                section_id,
                            ),
                        ).fetchone()
                        if row is None:
                            row = conn.execute(
                                "SELECT * FROM documents WHERE collection = %s AND sha256 = %s",
                                (collection, digest.hexdigest()),
                            ).fetchone()
                            result.duplicate = True
                            result.section_conflict = (
                                row is not None and row["section_id"] != section_id
                            )
                        result.document = Document.model_validate(row)
                    if result.duplicate:
                        self.discard_upload(document_id)
                except ValueError as exc:
                    if not database_write_started:
                        self.discard_upload(document_id)
                    result.document = None
                    result.error = str(exc)
                except Exception:
                    logger.exception("File save failed for %s", document_id)
                    # A connection failure during COMMIT has an ambiguous outcome. Keep
                    # the original until the orphan sweep can reconcile it with PostgreSQL.
                    if not database_write_started:
                        self.discard_upload(document_id)
                    result.document = None
                    result.error = "File could not be saved. Retry this file."
        finally:
            for upload in files:
                upload.file.close()
        return UploadResponse(results=results)

    def discard_upload(self, document_id: UUID) -> None:
        """Persist failed-save cleanup, without letting disk errors fail the batch."""
        try:
            with self.database.connection() as conn:
                conn.execute(
                    "INSERT INTO file_cleanup(material_id) VALUES (%s) ON CONFLICT DO NOTHING",
                    (document_id,),
                )
            remove_material_files(self.settings, document_id)
            with self.database.connection() as conn:
                conn.execute(
                    "DELETE FROM file_cleanup WHERE material_id=%s", (document_id,)
                )
        except Exception:
            logger.exception("Upload cleanup deferred for %s", document_id)

    def create_download_archive(self, document_ids: list[UUID]) -> BinaryIO:
        """Build on disk, then stream; UUID folders avoid duplicate archive filenames."""
        # The streaming response owns and closes this returned file.
        archive_file = TemporaryFile(mode="w+b")  # noqa: SIM115
        try:
            with self.database.connection() as conn:
                rows = conn.execute(
                    "SELECT id, kind, filename FROM documents WHERE id = ANY(%s::uuid[]) FOR SHARE",
                    (document_ids,),
                ).fetchall()
                if len(rows) != len(set(document_ids)):
                    raise HTTPException(404, "One or more documents were not found")
                if any(row["kind"] != "file" for row in rows):
                    raise HTTPException(409, "Download archives can only contain files")
                with ZipFile(archive_file, "w", compression=ZIP_STORED) as archive:
                    for row in rows:
                        path = self.settings.storage_dir / str(row["id"])
                        if not path.is_file():
                            raise HTTPException(
                                410, "An original file is no longer available"
                            )
                        archive.write(path, arcname=f"{row['id']}/{row['filename']}")
            archive_file.seek(0)
            return archive_file
        except BaseException:
            archive_file.close()
            raise

    def save_links(self, batch: LinkBatch) -> list[LinkResult]:
        collection = self.subject_collection(
            batch.subject_id, batch.section_id, batch.collection
        )
        results = []
        with self.database.connection() as conn:
            for link in batch.links:
                row = conn.execute(
                    """
                    INSERT INTO documents (id, kind, title, collection, url, description, subject_id, section_id)
                    VALUES (%s, 'link', %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (collection, url) DO NOTHING RETURNING *
                """,
                    (
                        uuid4(),
                        link.title,
                        collection,
                        str(link.url),
                        link.description,
                        batch.subject_id,
                        batch.section_id,
                    ),
                ).fetchone()
                duplicate = row is None
                if duplicate:
                    row = conn.execute(
                        "SELECT * FROM documents WHERE collection = %s AND url = %s",
                        (collection, str(link.url)),
                    ).fetchone()
                results.append(
                    LinkResult(
                        document=Document.model_validate(row),
                        duplicate=duplicate,
                        section_conflict=duplicate
                        and row["section_id"] != batch.section_id,
                    )
                )
        return results

    def list_documents(
        self,
        collection: str | None,
        status: str | None,
        cursor: UUID | None,
        limit: int,
        *,
        subject_id: str | None = None,
        section_id: UUID | None = None,
        unassigned: bool = False,
    ) -> DocumentPage:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE (%s::text IS NULL OR collection = %s)
                    AND (%s::text IS NULL OR status = %s)
                    AND (%s::uuid IS NULL OR id > %s)
                    AND (%s::text IS NULL OR subject_id=%s)
                    AND (%s::uuid IS NULL OR section_id=%s)
                    AND (NOT %s OR section_id IS NULL)
                ORDER BY id LIMIT %s
            """,
                (
                    collection,
                    collection,
                    status,
                    status,
                    cursor,
                    cursor,
                    subject_id,
                    subject_id,
                    section_id,
                    section_id,
                    unassigned,
                    limit + 1,
                ),
            ).fetchall()
        return DocumentPage(
            items=[Document.model_validate(row) for row in rows[:limit]],
            next_cursor=rows[limit - 1]["id"] if len(rows) > limit else None,
        )

    def retry(self, document_id: UUID) -> Document:
        with self.database.connection() as conn:
            row = conn.execute(
                """
                UPDATE documents SET status = 'queued', error = NULL, updated_at = now()
                WHERE id = %s AND status = 'failed' RETURNING *
            """,
                (document_id,),
            ).fetchone()
        if row is None:
            self.get_document(document_id)
            raise HTTPException(409, "Only failed documents can be retried")
        return Document.model_validate(row)

    def delete(self, document_id: UUID) -> None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = %s FOR UPDATE", (document_id,)
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Document not found")
            if row["status"] == "processing":
                raise HTTPException(
                    409, "Wait for indexing to finish before deleting this document"
                )
            conn.execute(
                "INSERT INTO file_cleanup(material_id) VALUES (%s) ON CONFLICT DO NOTHING",
                (document_id,),
            )
            conn.execute("DELETE FROM documents WHERE id = %s", (document_id,))
        try:
            remove_material_files(self.settings, document_id)
            with self.database.connection() as conn:
                conn.execute(
                    "DELETE FROM file_cleanup WHERE material_id=%s", (document_id,)
                )
        except OSError:
            logger.exception("Cleanup queued for material %s", document_id)

    def search(
        self, request: SearchRequest, *, connection: Connection[DictRow] | None = None
    ) -> SearchResponse:
        """Return ranked passages with stable chunk IDs and source references for citations."""
        vector = json.dumps(self.embeddings.embed([request.query])[0])
        with (
            nullcontext(connection)
            if connection is not None
            else self.database.connection()
        ) as conn:
            conn.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
            conn.execute("SET LOCAL hnsw.ef_search = 100")
            rows = conn.execute(
                """
                SELECT c.id, c.document_id, c.ordinal, c.text, c.page, c.analysis_id, a.kind AS analysis_kind, a.position,
                    1 - (c.embedding <=> %s::vector) AS score,
                    d.title, d.collection, d.kind, d.url, d.filename, d.subject_id,
                    CASE WHEN sec.id IS NOT NULL THEN json_build_object('id',sec.id,'type',sec.type,'number',sec.number,'title',sec.title,'sort_order',sec.sort_order) ELSE NULL END AS section,
                    a.image_name
                FROM chunks c JOIN documents d ON d.id = c.document_id
                LEFT JOIN material_sections sec ON sec.id=d.section_id
                LEFT JOIN material_analyses a ON a.id=c.analysis_id
                WHERE d.status = 'ready' AND d.subject_id IS NOT NULL
                    AND (%s::text IS NULL OR d.collection = %s)
                    AND (%s::uuid[] IS NULL OR c.document_id = ANY(%s::uuid[]))
                    AND (%s::text IS NULL OR d.subject_id=%s)
                    AND (%s::uuid IS NULL OR d.section_id=%s)
                    AND (NOT %s OR d.section_id IS NULL)
                ORDER BY c.embedding <=> %s::vector LIMIT %s
            """,
                (
                    vector,
                    request.collection,
                    request.collection,
                    request.document_ids,
                    request.document_ids,
                    request.subject_id,
                    request.subject_id,
                    request.section_id,
                    request.section_id,
                    request.unassigned,
                    vector,
                    request.limit,
                ),
            ).fetchall()
        return SearchResponse(
            hits=[
                SearchHit(
                    chunk=Chunk.model_validate(
                        {
                            **row,
                            "slide": row["position"]
                            if row["analysis_kind"] == "slide"
                            else None,
                        }
                    ),
                    score=max(-1.0, min(1.0, row["score"])),
                    title=row["title"],
                    collection=row["collection"],
                    kind=row["kind"],
                    source_url=row["url"],
                    filename=row["filename"],
                    subject_id=row["subject_id"],
                    section=row["section"],
                    image_url=f"/api/subjects/{row['subject_id']}/materials/{row['document_id']}/analysis/{row['analysis_id']}/image"
                    if row["image_name"]
                    else None,
                    download_url=f"/api/subjects/{row['subject_id']}/materials/{row['document_id']}/download"
                    if row["kind"] == "file"
                    else None,
                )
                for row in rows
                if row["score"] >= request.min_score
            ]
        )

    def retrieve_context(
        self, request: SearchRequest, *, connection: Connection[DictRow] | None = None
    ) -> ContextResponse:
        """Assemble bounded agent context; sources correspond only to included passages."""
        parts: list[str] = []
        sources: list[SearchHit] = []
        remaining = request.max_context_chars
        for hit in self.search(request, connection=connection).hits:
            reference = f"[document:{hit.chunk.document_id} chunk:{hit.chunk.id}]"
            section = hit.section["title"] if hit.section else "Unassigned"
            position = (
                f"slide {hit.chunk.slide}"
                if hit.chunk.slide
                else (f"page {hit.chunk.page}" if hit.chunk.page else "image/text")
            )
            header = f"{reference} {hit.filename or hit.title}; section: {section}; {position}\n"
            if remaining <= len(header):
                break
            separator = "\n\n" if parts else ""
            available = remaining - len(header) - len(separator)
            if available <= 0:
                break
            part = header + hit.chunk.text[:available]
            parts.append(separator + part)
            sources.append(hit)
            remaining -= len(separator) + len(part)
        return ContextResponse(context="".join(parts), sources=sources)
