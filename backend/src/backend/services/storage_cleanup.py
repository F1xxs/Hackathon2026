"""Retry original-file removal after the owning database transaction commits."""

import logging
from pathlib import Path

from backend.db.database import Database

logger = logging.getLogger(__name__)


def clean_deleted_files(database: Database, storage_dir: Path) -> None:
    with database.connection() as conn:
        rows = conn.execute(
            "SELECT document_id FROM pending_file_deletions FOR UPDATE SKIP LOCKED"
        ).fetchall()
        for row in rows:
            try:
                (storage_dir / str(row["document_id"])).unlink(missing_ok=True)
            except OSError:
                logger.exception(
                    "Could not remove original %s; will retry", row["document_id"]
                )
                continue
            conn.execute(
                "DELETE FROM pending_file_deletions WHERE document_id=%s",
                (row["document_id"],),
            )
