import json
import logging
import time
from collections.abc import Sequence
from itertools import batched
from threading import Event, Thread
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.config import Settings
from backend.db.database import Database
from backend.services.embeddings import Embeddings
from backend.services.extraction import document_chunks
from backend.services.vision import Vision
from backend.services.storage_cleanup import clean_deleted_files

logger = logging.getLogger(__name__)


class IndexWorker:
    """Database-backed queue with bounded batches and renewable, fenced job leases."""

    def __init__(
        self,
        database: Database,
        embeddings: Embeddings,
        settings: Settings,
        vision: Vision | None = None,
    ):
        self.database = database
        self.embeddings = embeddings
        self.settings = settings
        self.vision = vision
        self.stop = Event()
        self.thread = Thread(target=self.run, name="knowledge-indexer", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.thread.join()

    def claim(self, document_ids: Sequence[UUID] | None = None) -> dict | None:
        ids = list(document_ids) if document_ids is not None else None
        with self.database.connection() as conn:
            return conn.execute(
                """
                UPDATE documents SET status = 'processing', job_token = %s, updated_at = now(), error = NULL
                WHERE id = (
                    SELECT id FROM documents
                    WHERE (status = 'queued'
                        OR (status = 'processing' AND updated_at < now() - interval '5 minutes'))
                        AND (%s::uuid[] IS NULL OR id = ANY(%s::uuid[]))
                    ORDER BY updated_at FOR UPDATE SKIP LOCKED LIMIT 1
                ) RETURNING *
            """,
                (uuid4(), ids, ids),
            ).fetchone()

    def index_documents(
        self, document_ids: Sequence[UUID], *, timeout_seconds: float = 120
    ) -> None:
        """Index the requested documents, allowing another worker to claim jobs."""
        pending = set(document_ids)
        deadline = time.monotonic() + timeout_seconds
        while pending:
            if document := self.claim(list(pending)):
                self.process(document)
                continue
            with self.database.connection() as conn:
                rows = conn.execute(
                    "SELECT id,status,error FROM documents WHERE id = ANY(%s)",
                    (list(pending),),
                ).fetchall()
            failed = next((row for row in rows if row["status"] == "failed"), None)
            if failed:
                raise RuntimeError(
                    f"Indexing failed for document {failed['id']}: {failed['error']}"
                )
            ready = {row["id"] for row in rows if row["status"] == "ready"}
            pending.difference_update(ready)
            missing = pending.difference(row["id"] for row in rows)
            if missing:
                raise RuntimeError(
                    f"Seeded documents disappeared during indexing: {sorted(missing)}"
                )
            if pending and time.monotonic() >= deadline:
                raise TimeoutError(
                    "Timed out waiting for seeded materials to finish indexing"
                )
            if pending:
                time.sleep(0.2)

    def own_job(self, conn: Connection[DictRow], document: dict) -> None:
        row = conn.execute(
            """
            UPDATE documents SET updated_at = now()
            WHERE id = %s AND job_token = %s AND status = 'processing' RETURNING id
        """,
            (document["id"], document["job_token"]),
        ).fetchone()
        if row is None:
            raise RuntimeError("Index job lease was reclaimed")

    def process(self, document: dict) -> None:
        try:
            with self.database.connection() as conn:
                self.own_job(conn, document)
                conn.execute(
                    "DELETE FROM chunks WHERE document_id = %s", (document["id"],)
                )
            count = 0
            for batch in batched(
                document_chunks(document, self.settings, self.vision),
                self.settings.embedding_batch_size,
            ):
                if self.stop.is_set():
                    # Keep the durable job queued for the next process.
                    with self.database.connection() as conn:
                        self.own_job(conn, document)
                        conn.execute(
                            "UPDATE documents SET status = 'queued' WHERE id = %s",
                            (document["id"],),
                        )
                    return
                with self.database.connection() as conn:
                    self.own_job(conn, document)
                vectors = self.embeddings.embed([chunk.text for chunk in batch])
                with self.database.connection() as conn:
                    self.own_job(conn, document)
                    with conn.cursor() as cursor:
                        cursor.executemany(
                            """
                            INSERT INTO chunks (document_id, ordinal, text, page, embedding)
                            VALUES (%s, %s, %s, %s, %s::vector)
                        """,
                            [
                                (
                                    document["id"],
                                    count + index,
                                    chunk.text,
                                    chunk.page,
                                    json.dumps(vector),
                                )
                                for index, (chunk, vector) in enumerate(
                                    zip(batch, vectors, strict=True)
                                )
                            ],
                        )
                count += len(batch)
            if count == 0:
                raise ValueError("No extractable text; scanned documents require OCR")
            with self.database.connection() as conn:
                self.own_job(conn, document)
                conn.execute(
                    "UPDATE documents SET status = 'ready', chunk_count = %s, updated_at = now(), job_token = NULL WHERE id = %s",
                    (count, document["id"]),
                )
        except Exception:
            logger.exception("Indexing failed for document %s", document["id"])
            with self.database.connection() as conn:
                row = conn.execute(
                    """
                    UPDATE documents SET status = 'failed', error = %s, chunk_count = 0,
                        updated_at = now(), job_token = NULL
                    WHERE id = %s AND job_token = %s RETURNING id
                """,
                    (
                        "Indexing failed. Check server logs, correct the file/provider configuration, then retry.",
                        document["id"],
                        document["job_token"],
                    ),
                ).fetchone()
                if row:
                    conn.execute(
                        "DELETE FROM chunks WHERE document_id = %s", (document["id"],)
                    )

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                clean_deleted_files(self.database, self.settings.storage_dir)
                if document := self.claim():
                    self.process(document)
                    continue
            except Exception:
                logger.exception("Knowledge queue iteration failed")
            self.stop.wait(1)
