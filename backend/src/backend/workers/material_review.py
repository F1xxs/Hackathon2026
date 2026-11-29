"""Durable, teacher-only initial reviews, checkpointed after each indexed passage."""

import logging
import re
from threading import Event, Thread
from uuid import uuid4

from psycopg.types.json import Jsonb

from backend.core.helpers import ApiError
from backend.db.database import Database
from backend.schemas.material_review import ReviewSection, SEVERITIES
from backend.services.llm import LLM

logger = logging.getLogger(__name__)


class MaterialReviewWorker:
    def __init__(self, database: Database, llm: LLM):
        self.database = database
        self.llm = llm
        self.stop = Event()
        self.thread = Thread(target=self.run, name="material-review", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.thread.join()

    def claim(self) -> dict | None:
        with self.database.connection() as conn:
            conn.execute("""
                INSERT INTO material_reviews (document_id, source_updated_at)
                SELECT d.id, d.updated_at FROM documents d
                WHERE d.status='ready' AND d.kind='file'
                    AND EXISTS (SELECT 1 FROM subjects s WHERE s.collection=d.collection)
                ON CONFLICT (document_id) DO UPDATE SET
                    source_updated_at=EXCLUDED.source_updated_at, status='queued',
                    next_ordinal=0, sections='[]', error=NULL, job_token=NULL, updated_at=now()
                WHERE material_reviews.source_updated_at <> EXCLUDED.source_updated_at
            """)
            return conn.execute(
                """
                UPDATE material_reviews r SET status='processing', job_token=%s, updated_at=now()
                WHERE document_id=(
                    SELECT r.document_id FROM material_reviews r
                    JOIN documents d ON d.id=r.document_id
                    WHERE d.status='ready' AND d.updated_at=r.source_updated_at
                        AND (r.status='queued' OR (r.status='processing'
                            AND r.updated_at < now() - interval '5 minutes'))
                    ORDER BY r.updated_at FOR UPDATE OF r SKIP LOCKED LIMIT 1
                ) RETURNING r.*
            """,
                (uuid4(),),
            ).fetchone()

    def process(self, job: dict) -> None:
        try:
            with self.database.connection() as conn:
                chunk = conn.execute(
                    "SELECT ordinal, page, text FROM chunks WHERE document_id=%s AND ordinal=%s",
                    (job["document_id"], job["next_ordinal"]),
                ).fetchone()
            if chunk is None:
                raise ValueError("No readable passage available")
            reply = self.llm.complete(
                "material_review", {"passage": chunk["text"], "page": chunk["page"]}
            )
            # Validate each finding independently: one invented quote must not
            # discard verified findings or block the rest of the document.
            issues = []
            rejected = 0
            for issue in reply.issues:
                quote = source_quote(issue.quote, chunk["text"])
                if quote is None:
                    rejected += 1
                else:
                    issues.append(issue.model_copy(update={"quote": quote}))
            issues.sort(key=lambda issue: SEVERITIES.index(issue.severity))
            warning = (
                f"{rejected} generated finding(s) did not match the source and were excluded. "
                "Please verify this passage manually."
                if rejected
                else None
            )
            section = ReviewSection(
                analysis=reply.analysis
                if not rejected
                else "Passage reviewed; some generated feedback could not be verified against the source.",
                issues=issues,
                verification_warning=warning,
                ordinal=chunk["ordinal"],
                page=chunk["page"],
            )
            with self.database.connection() as conn:
                conn.execute(
                    """
                    UPDATE material_reviews r SET sections=sections || %s,
                        next_ordinal=next_ordinal+1, job_token=NULL, updated_at=now(),
                        status=CASE WHEN EXISTS (SELECT 1 FROM chunks c
                            WHERE c.document_id=r.document_id AND c.ordinal>r.next_ordinal)
                            THEN 'queued' ELSE 'completed' END
                    WHERE document_id=%s AND job_token=%s AND EXISTS (
                        SELECT 1 FROM documents d WHERE d.id=r.document_id
                            AND d.status='ready' AND d.updated_at=r.source_updated_at)
                """,
                    (
                        Jsonb([section.model_dump()]),
                        job["document_id"],
                        job["job_token"],
                    ),
                )
        except Exception as exc:
            error = review_error(exc, self.llm.settings.material_review_timeout_seconds)
            logger.exception("Material review failed for %s", job["document_id"])
            with self.database.connection() as conn:
                conn.execute(
                    """
                    UPDATE material_reviews SET status='failed', job_token=NULL,
                        error=%s, updated_at=now()
                    WHERE document_id=%s AND job_token=%s
                """,
                    (error, job["document_id"], job["job_token"]),
                )

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                if job := self.claim():
                    self.process(job)
                    continue
            except Exception:
                logger.exception("Material review queue failed")
            self.stop.wait(3)


def review_error(error: Exception, timeout_seconds: float) -> str:
    """Safe, actionable messages; never expose raw provider responses or source text."""
    if isinstance(error, ApiError):
        if error.code == "llm_timeout":
            return (
                f"The review provider timed out (review time limit: {timeout_seconds:g}s). "
                "Completed passages are saved. Retry to resume; if this repeats, check the LLM provider."
            )
        if error.code == "llm_incomplete":
            return "The review model used its output allowance without completing the review. Configure a faster MATERIAL_REVIEW_MODEL, then retry. Completed passages are saved."
        if error.details.get("provider_status") in {401, 403}:
            return "The review provider rejected access. Check the configured LLM API key and model permissions, then retry."
        if error.details.get("provider_status") == 429:
            return "The review provider is busy or rate-limited. Completed passages are saved; retry shortly."
        return "The review provider is unavailable or returned an invalid response. Check the LLM configuration and provider, then retry."
    if isinstance(error, ValueError):
        return "The review response could not be verified against the source. No unverified findings were saved. Retry the review."
    return "Review could not be saved. Completed passages are preserved. Check server logs, then retry."


def source_quote(quote: str, text: str) -> str | None:
    """Restore only whitespace differences; never fuzzy-match wording or spelling."""
    if quote.strip() and quote in text:
        return quote
    pattern = r"\s+".join(re.escape(word) for word in quote.split())
    match = re.search(pattern, text) if pattern else None
    return match.group() if match else None
