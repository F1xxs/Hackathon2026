"""Validate conversation source scopes and fence context after a scope change."""

from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow

from backend.core.helpers import ApiError


def validate_sources(
    conn: Connection[DictRow], collection: str, document_ids: list[UUID] | None
) -> list[UUID] | None:
    if document_ids is None:
        return None
    selected = sorted(set(document_ids))
    if selected:
        rows = conn.execute(
            "SELECT id FROM documents WHERE collection=%s AND id=ANY(%s::uuid[])",
            (collection, selected),
        ).fetchall()
        if len(rows) != len(selected):
            raise ApiError(
                404, "not_found", "One or more sources were not found in this subject."
            )
    return selected


def require_current_presentation(chat: dict, presentation: dict) -> None:
    if presentation.get("source_scope_recorded") is False:
        raise ApiError(
            409,
            "source_selection_unavailable",
            "This older exercise has no saved source selection. Request a new exercise.",
        )
    since = chat.get("source_context_since")
    if since is not None and presentation["presented_at"] < since:
        raise ApiError(
            409,
            "source_selection_changed",
            "The source selection changed after this exercise. Request a new exercise.",
        )


def request_sources(
    conn: Connection[DictRow],
    chat: dict,
    document_ids: list[UUID] | None,
    override: bool,
) -> list[UUID] | None:
    if not override:
        return chat.get("source_document_ids")
    subject = conn.execute(
        "SELECT collection FROM subjects WHERE id=%s", (chat["subject_id"],)
    ).fetchone()
    assert subject is not None
    return validate_sources(conn, subject["collection"], document_ids)
