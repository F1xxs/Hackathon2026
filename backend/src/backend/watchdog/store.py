from datetime import UTC, datetime
from typing import Any

from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.helpers import ApiError, uid
from backend.db.database import Database
from backend.schemas.watchdog import CodeCandidate, CodeChanged
from backend.watchdog.file_states import WatchdogFileStates


class WatchdogStore:
    def __init__(self, database: Database) -> None:
        self.database = database
        self.file_states = WatchdogFileStates()

    def accept_change(self, event: CodeCandidate | CodeChanged, user_id: str) -> int | None:
        with self.database.connection() as conn:
            self._project(conn, event.project_id, user_id)
            return self.file_states.accept(conn, event)

    def review_generation(
        self,
        candidate: CodeCandidate,
        user_id: str,
        require_enabled: bool = False,
    ) -> int | None:
        with self.database.connection() as conn:
            self._project(conn, candidate.project_id, user_id)
            if require_enabled and not self._enabled(conn, candidate.project_id):
                return None
            return self.file_states.generation(conn, candidate)

    def invalidate_project(self, project_id: str) -> None:
        with self.database.connection() as conn:
            conn.execute(
                "UPDATE watchdog_file_states SET generation=generation+1,suppressed=true WHERE project_id=%s",
                (project_id,),
            )

    def _project(self, conn: Connection[DictRow], project_id: str, user_id: str) -> dict:
        row = conn.execute(
            "SELECT id,user_id FROM remote_projects WHERE id=%s AND user_id=%s",
            (project_id, user_id),
        ).fetchone()
        if row is None:
            raise ApiError(404, "not_found", "Project not found.")
        return row

    @staticmethod
    def _enabled(conn: Connection[DictRow], project_id: str) -> bool:
        row = conn.execute(
            "SELECT enabled FROM watchdog_project_settings WHERE project_id=%s",
            (project_id,),
        ).fetchone()
        return row is None or row["enabled"]

    def active_hints(self, project_id: str, user_id: str) -> list[dict[str, Any]]:
        with self.database.connection() as conn:
            self._project(conn, project_id, user_id)
            rows = conn.execute(
                """SELECT * FROM watchdog_hints WHERE project_id=%s AND status='active'
                ORDER BY created_at,id""",
                (project_id,),
            ).fetchall()
        return [self._hint(row) for row in rows]

    def active_hints_for_path(self, project_id: str, path: str) -> list[dict[str, Any]]:
        with self.database.connection() as conn:
            rows = conn.execute(
                """SELECT * FROM watchdog_hints WHERE project_id=%s AND path=%s AND status='active'
                ORDER BY created_at,id""",
                (project_id, path),
            ).fetchall()
        return [self._hint(row) for row in rows]

    def upsert_hint(self, candidate: CodeCandidate, user_id: str, message: str, generation: int) -> dict[str, Any] | None:
        with self.database.connection() as conn:
            self._project(conn, candidate.project_id, user_id)
            if not self._enabled(conn, candidate.project_id):
                return None
            if not self.file_states.matches(conn, candidate, generation):
                return None
            row = conn.execute(
                """SELECT * FROM watchdog_hints
                WHERE project_id=%s AND path=%s AND status='active' FOR UPDATE""",
                (candidate.project_id, candidate.path),
            ).fetchone()
            event_id = uid("hint_event")
            if row is None:
                row = conn.execute(
                    """INSERT INTO watchdog_hints(
                    id,project_id,path,revision,content_hash,start_line,end_line,message,event_id,session_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
                    (
                        uid("hint"),
                        candidate.project_id,
                        candidate.path,
                        candidate.revision,
                        candidate.content_hash,
                        candidate.range.start_line,
                        candidate.range.end_line,
                        message,
                        event_id,
                        candidate.session_id,
                    ),
                ).fetchone()
            else:
                row = conn.execute(
                    """UPDATE watchdog_hints SET revision=%s,content_hash=%s,start_line=%s,end_line=%s,
                    message=%s,event_id=%s,session_id=%s,hint_version=hint_version+1,
                    updated_at=now(),promoted_at=NULL
                    WHERE id=%s RETURNING *""",
                    (
                        candidate.revision,
                        candidate.content_hash,
                        candidate.range.start_line,
                        candidate.range.end_line,
                        message,
                        event_id,
                        candidate.session_id,
                        row["id"],
                    ),
                ).fetchone()
            self.file_states.advance(conn, candidate.project_id, candidate.path)
        assert row is not None
        return self._hint(row)

    def clear_hint(self, candidate: CodeCandidate, user_id: str, generation: int) -> dict[str, Any] | None:
        with self.database.connection() as conn:
            self._project(conn, candidate.project_id, user_id)
            if not self._enabled(conn, candidate.project_id):
                return None
            if not self.file_states.matches(conn, candidate, generation):
                return None
            row = conn.execute(
                """SELECT * FROM watchdog_hints
                WHERE project_id=%s AND path=%s AND status='active' FOR UPDATE""",
                (candidate.project_id, candidate.path),
            ).fetchone()
            if row is None:
                return None
            cleared = conn.execute(
                """UPDATE watchdog_hints SET status='cleared',revision=%s,content_hash=%s,
                start_line=%s,end_line=%s,event_id=%s,session_id=%s,hint_version=hint_version+1,
                updated_at=now(),cleared_at=now()
                WHERE id=%s RETURNING *""",
                (
                    candidate.revision,
                    candidate.content_hash,
                    candidate.range.start_line,
                    candidate.range.end_line,
                    uid("hint_event"),
                    candidate.session_id,
                    row["id"],
                ),
            ).fetchone()
            self.file_states.advance(conn, candidate.project_id, candidate.path)
        assert cleared is not None
        return self._hint(cleared)

    def dismiss(self, project_id: str, user_id: str, hint_id: str) -> dict[str, Any] | None:
        with self.database.connection() as conn:
            self._project(conn, project_id, user_id)
            hint = conn.execute(
                "SELECT * FROM watchdog_hints WHERE id=%s AND project_id=%s",
                (hint_id, project_id),
            ).fetchone()
            if hint is None:
                raise ApiError(404, "not_found", "Code hint not found.")
            conn.execute(
                """INSERT INTO watchdog_file_states(project_id,path,session_id,revision,content_hash)
                VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (project_id, hint["path"], hint["session_id"], hint["revision"], hint["content_hash"]),
            )
            state = self.file_states.lock(conn, project_id, hint["path"])
            assert state is not None
            row = conn.execute(
                "SELECT * FROM watchdog_hints WHERE id=%s AND project_id=%s FOR UPDATE",
                (hint_id, project_id),
            ).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Code hint not found.")
            if row["status"] != "active":
                return None
            if self._same_revision(state, row):
                self.file_states.advance(conn, project_id, hint["path"], suppressed=True)
            dismissed = conn.execute(
                """UPDATE watchdog_hints SET status='dismissed',event_id=%s,hint_version=hint_version+1,
                dismissed_at=now(),updated_at=now() WHERE id=%s RETURNING *""",
                (uid("hint_event"), hint_id),
            ).fetchone()
        assert dismissed is not None
        return self._hint(dismissed)

    @staticmethod
    def _same_revision(state: dict[str, Any], hint: dict[str, Any]) -> bool:
        return (state["session_id"], state["revision"], state["content_hash"]) == (
            hint["session_id"],
            hint["revision"],
            hint["content_hash"],
        )

    def promote(self, project_id: str, user_id: str, hint_id: str) -> dict[str, Any]:
        with self.database.connection() as conn:
            self._project(conn, project_id, user_id)
            row = conn.execute(
                "SELECT * FROM watchdog_hints WHERE id=%s AND project_id=%s FOR UPDATE",
                (hint_id, project_id),
            ).fetchone()
            if row is None:
                raise ApiError(404, "not_found", "Code hint not found.")
            if row["status"] != "active":
                raise ApiError(409, "hint_not_active", "This code hint is no longer active.")
            promoted_at = row["promoted_at"] or datetime.now(UTC)
            if row["promoted_at"] is None:
                conn.execute(
                    "UPDATE watchdog_hints SET promoted_at=%s,updated_at=now() WHERE id=%s",
                    (promoted_at, hint_id),
                )
        return {
            "hint_id": hint_id,
            "chat_context": self.chat_context(row),
            "promoted_at": promoted_at,
        }

    @staticmethod
    def chat_context(row: dict) -> str:
        location = f"{row['path']}:{row['start_line']}"
        if row["end_line"] != row["start_line"]:
            location += f"-{row['end_line']}"
        return (
            f"Please help me review this code hint at {location}.\n\n"
            f"{row['message']}\n\n"
            "Help me investigate this myself. Ask one focused question about the behavior or "
            "design assumption I should examine. Do not give me the implementation or full fix."
        )

    @staticmethod
    def _hint(row: dict) -> dict[str, Any]:
        return {
            "id": row["id"],
            "session_id": row["session_id"],
            "hint_version": row["hint_version"],
            "path": row["path"],
            "revision": row["revision"],
            "content_hash": row["content_hash"],
            "start_line": row["start_line"],
            "end_line": row["end_line"],
            "message": row["message"],
            "event_id": row["event_id"],
            "created_at": row["created_at"],
            "promoted": row["promoted_at"] is not None,
        }
