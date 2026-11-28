"""Shared API errors, pagination and PostgreSQL locking helpers."""

import base64
import json
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import Request
from psycopg import Connection
from psycopg.rows import DictRow

from backend.db.database import Database


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **details: Any):
        self.status, self.code, self.message, self.details = (
            status,
            code,
            message,
            details,
        )


def uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def now() -> datetime:
    return datetime.now(UTC)


def database(request: Request) -> Database:
    return request.app.state.knowledge.database


def paginate(items: list[dict], limit: int, cursor: str | None, scope: str) -> dict:
    offset = 0
    if cursor:
        try:
            value = json.loads(base64.urlsafe_b64decode(cursor.encode()))
            if (
                value["scope"] != scope
                or type(value["offset"]) is not int
                or value["offset"] < 0
            ):
                raise ValueError()
            offset = value["offset"]
        except (ValueError, KeyError, TypeError, UnicodeError):
            raise ApiError(
                422, "invalid_cursor", "Invalid pagination cursor."
            ) from None
    end = offset + limit
    token = (
        base64.urlsafe_b64encode(
            json.dumps({"scope": scope, "offset": end}).encode()
        ).decode()
        if end < len(items)
        else None
    )
    return {"items": items[offset:end], "next_cursor": token}


@contextmanager
def generation_lock(db: Database, key: str) -> Generator[Connection[DictRow], None, None]:
    # A session advisory lock spans commits and provider calls. It is released
    # on connection loss, so a crashed process cannot permanently block a chat.
    with db.connection() as conn:
        lock = conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s, 0)) AS locked", (key,)
        ).fetchone()
        assert lock is not None
        if not lock["locked"]:
            raise ApiError(
                409,
                "generation_in_progress",
                "Generation is already in progress. Retry shortly.",
            )
        try:
            yield conn
        finally:
            conn.rollback()
            conn.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (key,))
