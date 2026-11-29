import hashlib
import json
import mimetypes
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryFile
from typing import BinaryIO
from uuid import UUID, uuid4
from zipfile import ZIP_STORED, ZipFile

from fastapi import HTTPException, UploadFile
from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.db.database import Database
from backend.schemas.knowledge import (
    Chunk,
    ContextResponse,
    Document,
    DocumentPage,
    LinkBatch,
    LinkCheckResult,
    LinkResult,
    SearchHit,
    SearchRequest,
    SearchResponse,
    UploadResponse,
    UploadResult,
)
from backend.services.embeddings import EmbeddingError, Embeddings
from backend.services.extraction import (
    SUPPORTED_SUFFIXES,
    LinkFetchError,
    TextChunk,
    fetch_link_text,
    split_chunks,
)


class KnowledgeService:
    def __init__(self, database: Database, embeddings: Embeddings, settings: Settings):
        self.database = database
        self.embeddings = embeddings
        self.settings = settings

    def get_document(self, document_id: UUID) -> Document:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = %s", (document_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(404, "Document not found")
        return Document.model_validate(row)

    @staticmethod
    def _lock_topic(
        conn: Connection[DictRow], collection: str, topic_id: UUID | None
    ) -> None:
        if topic_id is None:
            return
        row = conn.execute(
            """SELECT t.id FROM material_topics t JOIN subjects s ON s.id=t.subject_id
            WHERE t.id=%s AND s.collection=%s FOR SHARE OF t""",
            (topic_id, collection),
        ).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Topic not found in this subject.")

    def upload_files(
        self, files: list[UploadFile], collection: str, topic_id: UUID | None = None
    ) -> UploadResponse:
        """Stream spooled uploads to UUID paths; isolate each file's validation result."""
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
                    if not size:
                        raise ValueError("Empty files are not supported")
                    # A document becomes visible to the worker only after the file is closed.
                    with self.database.connection() as conn:
                        self._lock_topic(conn, collection, topic_id)
                        row = conn.execute(
                            """
                            INSERT INTO documents (id, kind, title, collection, filename, media_type, size_bytes, sha256, topic_id)
                            VALUES (%s, 'file', %s, %s, %s, %s, %s, %s, %s)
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
                                topic_id,
                            ),
                        ).fetchone()
                        if row is None:
                            row = conn.execute(
                                "SELECT * FROM documents WHERE collection = %s AND sha256 = %s",
                                (collection, digest.hexdigest()),
                            ).fetchone()
                            result.duplicate = True
                        result.document = Document.model_validate(row)
                    if result.duplicate:
                        destination.unlink(missing_ok=True)
                except ValueError as exc:
                    destination.unlink(missing_ok=True)
                    result.error = str(exc)
                except Exception:
                    destination.unlink(missing_ok=True)
                    raise
        finally:
            for upload in files:
                upload.file.close()
        return UploadResponse(results=results)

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

    def save_links(
        self, batch: LinkBatch, topic_id: UUID | None = None
    ) -> list[LinkResult]:
        results = []
        with self.database.connection() as conn:
            self._lock_topic(conn, batch.collection, topic_id)
            for link in batch.links:
                row = conn.execute(
                    """
                    INSERT INTO documents (id, kind, title, collection, url, description, topic_id)
                    VALUES (%s, 'link', %s, %s, %s, %s, %s)
                    ON CONFLICT (collection, url) DO NOTHING RETURNING *
                """,
                    (
                        uuid4(),
                        link.title,
                        batch.collection,
                        str(link.url),
                        link.description,
                        topic_id,
                    ),
                ).fetchone()
                duplicate = row is None
                if duplicate:
                    row = conn.execute(
                        "SELECT * FROM documents WHERE collection = %s AND url = %s",
                        (batch.collection, str(link.url)),
                    ).fetchone()
                results.append(
                    LinkResult(
                        document=Document.model_validate(row), duplicate=duplicate
                    )
                )
        return results

    def check_links(self, collection: str) -> list[LinkCheckResult]:
        """Synchronously (re)fetches every link document in a collection, replacing
        its chunks with the real page content on success. Unlike the background
        indexer's fallback, a fetch failure here is reported, not swallowed, so
        the caller can see exactly which links need attention."""
        with self.database.connection() as conn:
            links = conn.execute(
                "SELECT id, url, title FROM documents WHERE collection = %s AND kind = 'link'",
                (collection,),
            ).fetchall()
        results: list[LinkCheckResult] = []
        for link in links:
            with self.database.connection() as conn:
                claimed = conn.execute(
                    """UPDATE documents SET status = 'processing', updated_at = now()
                    WHERE id = %s AND status <> 'processing' RETURNING id""",
                    (link["id"],),
                ).fetchone()
            if claimed is None:
                continue
            try:
                page_text = fetch_link_text(link["url"]).strip()
                if not page_text:
                    raise LinkFetchError("The page had no extractable text")
                text = f"{link['title']}\n{link['url']}\n\n{page_text}"
                chunks = list(
                    split_chunks(
                        iter([TextChunk(text)]),
                        self.settings.chunk_size,
                        self.settings.chunk_overlap,
                    )
                )
                if not chunks:
                    raise LinkFetchError("The page had no extractable text")
                vectors = self.embeddings.embed([chunk.text for chunk in chunks])
                with self.database.connection() as conn:
                    conn.execute(
                        "DELETE FROM chunks WHERE document_id = %s", (link["id"],)
                    )
                    with conn.cursor() as cursor:
                        cursor.executemany(
                            """INSERT INTO chunks (document_id, ordinal, text, page, embedding)
                            VALUES (%s, %s, %s, %s, %s::vector)""",
                            [
                                (
                                    link["id"],
                                    index,
                                    chunk.text,
                                    None,
                                    json.dumps(vector),
                                )
                                for index, (chunk, vector) in enumerate(
                                    zip(chunks, vectors, strict=True)
                                )
                            ],
                        )
                    conn.execute(
                        """UPDATE documents SET status = 'ready', chunk_count = %s,
                        error = NULL, updated_at = now() WHERE id = %s""",
                        (len(chunks), link["id"]),
                    )
                results.append(
                    LinkCheckResult(
                        document_id=link["id"],
                        url=link["url"],
                        title=link["title"],
                        success=True,
                        chunk_count=len(chunks),
                    )
                )
            except (LinkFetchError, EmbeddingError) as exc:
                with self.database.connection() as conn:
                    conn.execute(
                        "DELETE FROM chunks WHERE document_id = %s", (link["id"],)
                    )
                    conn.execute(
                        """UPDATE documents SET status = 'failed', error = %s,
                        chunk_count = 0, updated_at = now() WHERE id = %s""",
                        (str(exc), link["id"]),
                    )
                results.append(
                    LinkCheckResult(
                        document_id=link["id"],
                        url=link["url"],
                        title=link["title"],
                        success=False,
                        chunk_count=0,
                        error=str(exc),
                    )
                )
        return results

    def list_documents(
        self,
        collection: str | None,
        status: str | None,
        cursor: UUID | None,
        limit: int,
        topic_id: UUID | None = None,
        unassigned_only: bool = False,
    ) -> DocumentPage:
        with self.database.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM documents
                WHERE (%s::text IS NULL OR collection = %s)
                    AND (%s::text IS NULL OR status = %s)
                    AND (%s::uuid IS NULL OR id > %s)
                    AND (%s::uuid IS NULL OR topic_id = %s)
                    AND (NOT %s OR topic_id IS NULL)
                ORDER BY id LIMIT %s
            """,
                (
                    collection,
                    collection,
                    status,
                    status,
                    cursor,
                    cursor,
                    topic_id,
                    topic_id,
                    unassigned_only,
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

    def delete(self, document_id: UUID, *, collection: str | None = None) -> None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = %s AND (%s::text IS NULL OR collection=%s) FOR UPDATE",
                (document_id, collection, collection),
            ).fetchone()
            if row is None:
                raise HTTPException(404, "Document not found")
            if row["status"] == "processing":
                raise HTTPException(
                    409, "Wait for indexing to finish before deleting this document"
                )
            conn.execute("DELETE FROM documents WHERE id = %s", (document_id,))
        if row["kind"] == "file":
            (self.settings.storage_dir / str(document_id)).unlink(missing_ok=True)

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
                SELECT c.id, c.document_id, c.ordinal, c.text, c.page,
                    1 - (c.embedding <=> %s::vector) AS score,
                    d.title, d.collection, d.kind, d.url
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE d.status = 'ready'
                    AND (%s::text IS NULL OR d.collection = %s)
                    AND (%s::uuid[] IS NULL OR c.document_id = ANY(%s::uuid[]))
                ORDER BY c.embedding <=> %s::vector LIMIT %s
            """,
                (
                    vector,
                    request.collection,
                    request.collection,
                    request.document_ids,
                    request.document_ids,
                    vector,
                    request.limit,
                ),
            ).fetchall()
        return SearchResponse(
            hits=[
                SearchHit(
                    chunk=Chunk.model_validate(row),
                    score=max(-1.0, min(1.0, row["score"])),
                    title=row["title"],
                    collection=row["collection"],
                    kind=row["kind"],
                    source_url=row["url"],
                    download_url=f"/api/knowledge/documents/{row['document_id']}/download"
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
            header = f"{reference} {hit.title}\n"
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
