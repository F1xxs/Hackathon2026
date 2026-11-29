"""Subject-scoped material organization; all mutations serialize on the subject."""

from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import DictRow

from backend.api.accounts import subject_access
from backend.core.helpers import ApiError
from backend.db.database import Database
from backend.schemas.knowledge import Document
from backend.schemas.materials import (
    MaterialAssignment,
    MaterialTopic,
    TopicCreate,
    TopicUpdate,
)


def material_topic(conn: Connection[DictRow], subject_id: str, topic_id: UUID) -> dict:
    row = conn.execute(
        "SELECT * FROM material_topics WHERE id=%s AND subject_id=%s",
        (topic_id, subject_id),
    ).fetchone()
    if row is None:
        raise ApiError(404, "not_found", "Topic not found.")
    return row


def lock_subject(conn: Connection[DictRow], subject_id: str, user: dict) -> dict:
    subject = subject_access(conn, subject_id, user, "teacher")
    conn.execute("SELECT id FROM subjects WHERE id=%s FOR UPDATE", (subject_id,))
    return subject


class MaterialTopics:
    def __init__(self, database: Database):
        self.database = database

    def list_topics(self, subject_id: str, user: dict) -> list[MaterialTopic]:
        with self.database.connection() as conn:
            subject = subject_access(conn, subject_id, user)
            rows = conn.execute(
                """SELECT t.*, count(d.id) AS source_count FROM material_topics t
                LEFT JOIN documents d ON d.topic_id=t.id AND d.collection=%s
                WHERE t.subject_id=%s GROUP BY t.id ORDER BY lower(t.name), t.id""",
                (subject["collection"], subject_id),
            ).fetchall()
        return [MaterialTopic.model_validate(row) for row in rows]

    def create(self, subject_id: str, user: dict, body: TopicCreate) -> MaterialTopic:
        with self.database.connection() as conn:
            lock_subject(conn, subject_id, user)
            if body.parent_id is not None:
                material_topic(conn, subject_id, body.parent_id)
            row = conn.execute(
                "INSERT INTO material_topics(id,subject_id,name,parent_id) VALUES (%s,%s,%s,%s) RETURNING *",
                (uuid4(), subject_id, body.name, body.parent_id),
            ).fetchone()
        return MaterialTopic.model_validate(row)

    def update(
        self, subject_id: str, topic_id: UUID, user: dict, body: TopicUpdate
    ) -> MaterialTopic:
        with self.database.connection() as conn:
            subject = lock_subject(conn, subject_id, user)
            current = material_topic(conn, subject_id, topic_id)
            parent_id = (
                body.parent_id
                if "parent_id" in body.model_fields_set
                else current["parent_id"]
            )
            if parent_id is not None:
                material_topic(conn, subject_id, parent_id)
                cycle = conn.execute(
                    """WITH RECURSIVE ancestors AS (
                        SELECT id,parent_id FROM material_topics WHERE id=%s AND subject_id=%s
                        UNION ALL
                        SELECT t.id,t.parent_id FROM material_topics t JOIN ancestors a ON t.id=a.parent_id
                    ) SELECT 1 FROM ancestors WHERE id=%s""",
                    (parent_id, subject_id, topic_id),
                ).fetchone()
                if cycle:
                    raise ApiError(
                        409,
                        "topic_cycle",
                        "A topic cannot be moved into itself or a sub-topic.",
                    )
            row = conn.execute(
                """UPDATE material_topics SET name=%s,parent_id=%s WHERE id=%s
                RETURNING *, (SELECT count(*) FROM documents WHERE topic_id=%s AND collection=%s) AS source_count""",
                (
                    body.name if body.name is not None else current["name"],
                    parent_id,
                    topic_id,
                    topic_id,
                    subject["collection"],
                ),
            ).fetchone()
        return MaterialTopic.model_validate(row)

    def delete(self, subject_id: str, topic_id: UUID, user: dict) -> None:
        """Delete the subtree; the foreign key unassigns sources without deleting them."""
        with self.database.connection() as conn:
            lock_subject(conn, subject_id, user)
            material_topic(conn, subject_id, topic_id)
            conn.execute("DELETE FROM material_topics WHERE id=%s", (topic_id,))

    def assign(
        self, subject_id: str, user: dict, body: MaterialAssignment
    ) -> list[Document]:
        with self.database.connection() as conn:
            subject = lock_subject(conn, subject_id, user)
            if body.topic_id is not None:
                material_topic(conn, subject_id, body.topic_id)
            # Validate all sources before changing any assignment.
            rows = conn.execute(
                "SELECT id FROM documents WHERE id=ANY(%s::uuid[]) AND collection=%s ORDER BY id FOR UPDATE",
                (body.document_ids, subject["collection"]),
            ).fetchall()
            if len(rows) != len(set(body.document_ids)):
                raise ApiError(
                    404,
                    "not_found",
                    "One or more sources were not found in this subject.",
                )
            # Organization changes must not alter indexing status, chunks, or lease timestamps.
            rows = conn.execute(
                """UPDATE documents SET topic_id=%s WHERE id=ANY(%s::uuid[]) AND collection=%s
                RETURNING *""",
                (body.topic_id, body.document_ids, subject["collection"]),
            ).fetchall()
        return [
            Document.model_validate(row)
            for row in sorted(rows, key=lambda row: row["id"])
        ]
