import json
import logging
import time
from itertools import batched
from threading import Event, Thread
from uuid import uuid4

from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.config import Settings
from backend.db.database import Database
from backend.services.embeddings import Embeddings
from backend.services.processing import MaterialProcessor
from backend.services.storage import cleanup_orphans, remove_material_files
from backend.services.vision import VisionError

logger = logging.getLogger(__name__)


class IndexWorker:
    """Database-backed queue with bounded batches and renewable, fenced job leases."""

    def __init__(self, database: Database, embeddings: Embeddings, settings: Settings):
        self.database = database
        self.embeddings = embeddings
        self.settings = settings
        self.stop = Event()
        self.thread = Thread(target=self.run, name="knowledge-indexer", daemon=True)
        self.processor = MaterialProcessor(database, settings, self.own_job)
        self.next_orphan_cleanup = 0.0

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join()
        self.processor.vision.close()

    def claim(self) -> dict | None:
        with self.database.connection() as conn:
            return conn.execute(
                """
                UPDATE documents SET status = 'processing', job_token = %s, updated_at = now(), error = NULL
                WHERE id = (
                    SELECT id FROM documents WHERE subject_id IS NOT NULL AND (status = 'queued'
                        OR (status = 'processing' AND updated_at < now() - interval '5 minutes'))
                    ORDER BY updated_at FOR UPDATE SKIP LOCKED LIMIT 1
                ) RETURNING *
            """,
                (uuid4(),),
            ).fetchone()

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
                self.processor.chunks(document),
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
                            INSERT INTO chunks (document_id, ordinal, text, page, embedding, analysis_id)
                            VALUES (%s, %s, %s, %s, %s::vector, %s)
                        """,
                            [
                                (
                                    document["id"],
                                    count + index,
                                    chunk.text,
                                    chunk.page,
                                    json.dumps(vector),
                                    chunk.analysis_id,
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
        except Exception as exc:
            logger.exception("Indexing failed for document %s", document["id"])
            with self.database.connection() as conn:
                row = conn.execute(
                    """
                    UPDATE documents SET status = 'failed', error = %s, chunk_count = 0,
                        updated_at = now(), job_token = NULL
                    WHERE id = %s AND job_token = %s RETURNING id
                """,
                    (
                        str(exc)[:1000]
                        if isinstance(exc, (ValueError, VisionError))
                        else "Indexing failed. Check server logs and retry.",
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
                self.cleanup()
                if time.monotonic() >= self.next_orphan_cleanup:
                    self.next_orphan_cleanup = time.monotonic() + 3600
                    cleanup_orphans(self.database, self.settings)
                if document := self.claim():
                    self.process(document)
                    continue
            except Exception:
                logger.exception("Knowledge queue iteration failed")
            self.stop.wait(1)

    def cleanup(self) -> None:
        with self.database.connection() as conn:
            rows = conn.execute(
                "SELECT material_id FROM file_cleanup LIMIT 20"
            ).fetchall()
        for row in rows:
            try:
                remove_material_files(self.settings, row["material_id"])
            except OSError:
                logger.exception("Material cleanup deferred for %s", row["material_id"])
                continue
            with self.database.connection() as conn:
                conn.execute(
                    "DELETE FROM file_cleanup WHERE material_id=%s",
                    (row["material_id"],),
                )
