"""Apply only the exact reviewed replacement; originals remain available unchanged."""

from datetime import datetime
from uuid import UUID

from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from backend.core.helpers import ApiError
from backend.schemas.material_review import ReviewSection


def apply_material_correction(
    conn: Connection[DictRow],
    collection: str,
    document_id: UUID,
    review_updated_at: datetime,
    ordinal: int,
    issue_index: int,
) -> None:
    document = conn.execute(
        "SELECT * FROM documents WHERE id=%s AND collection=%s FOR UPDATE",
        (document_id, collection),
    ).fetchone()
    if document is None:
        raise ApiError(404, "source_not_found", "Source not found.")
    review = conn.execute(
        "SELECT * FROM material_reviews WHERE document_id=%s FOR UPDATE",
        (document_id,),
    ).fetchone()
    if (
        not review
        or document["status"] != "ready"
        or review["status"] != "completed"
        or review["updated_at"] != review_updated_at
        or review["source_updated_at"] != document["updated_at"]
    ):
        raise ApiError(
            409,
            "review_changed",
            "The source or review has changed. Refresh before applying a correction.",
        )
    sections = [ReviewSection.model_validate(section) for section in review["sections"]]
    section = next(
        (section for section in sections if section.ordinal == ordinal), None
    )
    if section is None or issue_index >= len(section.issues):
        raise ApiError(409, "finding_missing", "This finding is no longer available.")
    issue = section.issues[issue_index]
    if issue.quote == issue.replacement:
        raise ApiError(
            409, "unchanged_correction", "This suggestion does not change the source."
        )
    # The review, not arbitrary client text, defines the replacement.
    chunk = conn.execute(
        "SELECT text FROM chunks WHERE document_id=%s AND ordinal=%s",
        (document_id, ordinal),
    ).fetchone()
    if not chunk or issue.quote not in chunk["text"]:
        raise ApiError(
            409, "source_changed", "The quoted text has changed. Refresh the review."
        )
    conn.execute(
        """
        UPDATE documents SET corrections=corrections || %s,
            status='queued', error=NULL, updated_at=now()
        WHERE id=%s
    """,
        (
            Jsonb([{"quote": issue.quote, "replacement": issue.replacement}]),
            document_id,
        ),
    )
