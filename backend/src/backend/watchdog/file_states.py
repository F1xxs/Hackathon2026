from psycopg import Connection
from psycopg.rows import DictRow

from backend.schemas.watchdog import CodeCandidate, CodeChanged


class WatchdogFileStates:
    def accept(self, conn: Connection[DictRow], event: CodeCandidate | CodeChanged) -> int | None:
        conn.execute(
            """INSERT INTO watchdog_file_states(project_id,path,session_id,revision,content_hash)
            VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
            (event.project_id, event.path, event.session_id, event.revision, event.content_hash),
        )
        state = self.lock(conn, event.project_id, event.path)
        assert state is not None
        same_code = (state["session_id"], state["revision"], state["content_hash"]) == (
            event.session_id, event.revision, event.content_hash,
        )
        if same_code:
            return None if state["suppressed"] else state["generation"]
        if state["session_id"] == event.session_id and event.revision <= state["revision"]:
            return None
        row = conn.execute(
            """UPDATE watchdog_file_states SET session_id=%s,revision=%s,content_hash=%s,
            generation=generation+1,suppressed=false WHERE project_id=%s AND path=%s RETURNING generation""",
            (event.session_id, event.revision, event.content_hash, event.project_id, event.path),
        ).fetchone()
        assert row is not None
        return row["generation"]

    def generation(self, conn: Connection[DictRow], candidate: CodeCandidate) -> int | None:
        row = conn.execute(
            """SELECT generation FROM watchdog_file_states
            WHERE project_id=%s AND path=%s AND session_id=%s AND revision=%s AND content_hash=%s
            AND NOT suppressed""",
            (candidate.project_id, candidate.path, candidate.session_id, candidate.revision, candidate.content_hash),
        ).fetchone()
        return row["generation"] if row is not None else None

    def lock(self, conn: Connection[DictRow], project_id: str, path: str) -> dict | None:
        return conn.execute(
            "SELECT * FROM watchdog_file_states WHERE project_id=%s AND path=%s FOR UPDATE",
            (project_id, path),
        ).fetchone()

    def matches(self, conn: Connection[DictRow], candidate: CodeCandidate, generation: int) -> bool:
        state = self.lock(conn, candidate.project_id, candidate.path)
        if state is None or state["suppressed"]:
            return False
        return (state["session_id"], state["revision"], state["content_hash"], state["generation"]) == (
            candidate.session_id, candidate.revision, candidate.content_hash, generation,
        )

    def advance(self, conn: Connection[DictRow], project_id: str, path: str, *, suppressed: bool = False) -> None:
        conn.execute(
            """UPDATE watchdog_file_states SET generation=generation+1,suppressed=%s
            WHERE project_id=%s AND path=%s""",
            (suppressed, project_id, path),
        )
