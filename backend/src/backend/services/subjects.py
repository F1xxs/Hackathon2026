"""Remove a subject's data together, including retained chat evidence."""

from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.helpers import ApiError


def delete_subject_data(conn: Connection[DictRow], subject: dict) -> None:
    subject_id = subject["id"]
    # Block new FK-linked records. Busy work should cause a retry rather than
    # deadlock against workers that already hold a message or insight row.
    conn.execute("SET LOCAL lock_timeout = '1s'")
    if not conn.execute(
        "SELECT id FROM subjects WHERE id=%s FOR UPDATE NOWAIT", (subject_id,)
    ).fetchone():
        raise ApiError(404, "not_found", "Subject not found.")
    chats = conn.execute(
        "SELECT id FROM chats WHERE subject_id=%s ORDER BY id", (subject_id,)
    ).fetchall()
    for chat in chats:
        lock = conn.execute(
            "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked",
            ("chat:" + chat["id"],),
        ).fetchone()
        if not lock or not lock["locked"]:
            raise ApiError(
                409,
                "subject_busy",
                "A chat is busy. Wait for it to finish and retry deleting the subject.",
            )
    conn.execute(
        "DELETE FROM chat_messages WHERE chat_id IN (SELECT id FROM chats WHERE subject_id=%s)",
        (subject_id,),
    )
    conn.execute(
        """DELETE FROM test_attempts WHERE test_id IN (
        SELECT p.id FROM test_presentations p JOIN chats c ON c.id=p.chat_id WHERE c.subject_id=%s)""",
        (subject_id,),
    )
    conn.execute(
        "DELETE FROM test_presentations WHERE chat_id IN (SELECT id FROM chats WHERE subject_id=%s)",
        (subject_id,),
    )
    conn.execute("DELETE FROM chats WHERE subject_id=%s", (subject_id,))
    conn.execute("DELETE FROM teaching_insights WHERE subject_id=%s", (subject_id,))
    conn.execute("DELETE FROM practice_questions WHERE subject_id=%s", (subject_id,))
    conn.execute(
        "DELETE FROM question_clusters WHERE topic_id IN (SELECT id FROM topics WHERE subject_id=%s)",
        (subject_id,),
    )
    conn.execute("DELETE FROM topics WHERE subject_id=%s", (subject_id,))
    conn.execute(
        """WITH removed AS (DELETE FROM documents WHERE collection=%s RETURNING id,kind)
        INSERT INTO pending_file_deletions(document_id)
        SELECT id FROM removed WHERE kind='file' ON CONFLICT DO NOTHING""",
        (subject["collection"],),
    )
    # Memberships cascade; accounts, sessions and connected projects are shared.
    conn.execute("DELETE FROM subjects WHERE id=%s", (subject_id,))
