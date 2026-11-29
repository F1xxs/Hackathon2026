"""Browser session authentication; separate from knowledge-service API keys."""

import hashlib
import hmac
import secrets
from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, Security
from fastapi.security import APIKeyCookie
from psycopg import Connection
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from backend.core.helpers import ApiError, database, now, paginate, uid
from backend.core.sessions import session_user
from backend.schemas.tutor import (
    AuthenticatedUser,
    ErrorResponse,
    Page,
    RegisteredUser,
    Subject,
    SubjectWithCode,
)

# Excludes 0/O/1/I/L to avoid codes that are ambiguous to read aloud or copy by hand.
JOIN_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
JOIN_CODE_LENGTH = 6

router = APIRouter(
    prefix="/api",
    tags=["accounts"],
    responses={
        code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 429)
    },
)


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    email: str = Field(
        min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
    )
    password: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=8, max_length=256)
    ]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.casefold()


class Register(Login):
    display_name: str = Field(min_length=1, max_length=100)


class CreateSubject(Input):
    name: str = Field(min_length=1, max_length=150)


class JoinSubject(Input):
    code: str = Field(min_length=1, max_length=20)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str) -> str:
        return value.strip().upper()


def password_hash(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1
    ).hex()
    return f"{salt}:{digest}"


def password_matches(password: str, stored: str) -> bool:
    return hmac.compare_digest(password_hash(password, stored.split(":")[0]), stored)


DUMMY_HASH = password_hash("unused-password")


def public_user(user: dict) -> dict:
    return {key: user[key] for key in ("id", "email", "display_name", "role")}


def generate_join_code() -> str:
    return "".join(secrets.choice(JOIN_CODE_ALPHABET) for _ in range(JOIN_CODE_LENGTH))


def check_origin(request: Request) -> None:
    if request.headers.get("origin") not in request.app.state.settings.allowed_origins:
        raise ApiError(403, "invalid_origin", "Request origin is not allowed.")


def rate_limit(request: Request) -> None:
    key = (
        request.url.path + ":" + (request.client.host if request.client else "unknown")
    )
    with database(request).connection() as conn:
        conn.execute("DELETE FROM auth_limits WHERE resets_at < now()")
        row = conn.execute(
            """INSERT INTO auth_limits VALUES (%s,1,now()+interval '15 minutes')
            ON CONFLICT(key) DO UPDATE SET attempts=auth_limits.attempts+1 RETURNING attempts""",
            (key,),
        ).fetchone()
    assert row is not None
    if row["attempts"] > request.app.state.settings.auth_rate_limit:
        raise ApiError(429, "rate_limited", "Too many attempts. Try again later.")


session_cookie = APIKeyCookie(name="session", auto_error=False)


def current_user(
    request: Request, token: Annotated[str | None, Security(session_cookie)]
) -> dict:
    row = session_user(request, token or "")
    if not row:
        raise ApiError(401, "unauthenticated", "Login is required.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        check_origin(request)
        if not hmac.compare_digest(
            row["csrf_token"].encode(), request.headers.get("x-csrf-token", "").encode()
        ):
            raise ApiError(403, "invalid_csrf", "Invalid CSRF token.")
    return row


CurrentUser = Annotated[dict, Depends(current_user)]


def require_role(user: dict, role: str) -> None:
    if user["role"] != role:
        raise ApiError(403, "forbidden", "This role cannot perform that action.")


def subject_access(
    conn: Connection[DictRow],
    subject_id: str,
    user: dict,
    role: str | None = None,
    *,
    lock: bool = False,
) -> dict:
    if role:
        require_role(user, role)
    row = conn.execute(
        """SELECT s.* FROM subjects s WHERE id=%s AND
        ((%s='teacher' AND teacher_id=%s) OR (%s='student' AND EXISTS
        (SELECT 1 FROM memberships WHERE subject_id=s.id AND user_id=%s)))"""
        + (" FOR KEY SHARE OF s" if lock else ""),
        (subject_id, user["role"], user["id"], user["role"], user["id"]),
    ).fetchone()
    if not row:
        raise ApiError(404, "not_found", "Subject not found.")
    return row


@router.post("/auth/register", status_code=201, response_model=RegisteredUser)
def register(body: Register, request: Request) -> dict:
    check_origin(request)
    rate_limit(request)
    with database(request).connection() as conn:
        row = conn.execute(
            """INSERT INTO app_users VALUES (%s,%s,%s,%s,'student')
            ON CONFLICT(email) DO NOTHING RETURNING *""",
            (uid("user"), body.email, password_hash(body.password), body.display_name),
        ).fetchone()
    if not row:
        raise ApiError(
            409, "account_exists", "An account with this email already exists."
        )
    return {"user": public_user(row)}


@router.post("/auth/login", response_model=AuthenticatedUser)
def login(body: Login, request: Request, response: Response) -> dict:
    check_origin(request)
    rate_limit(request)
    with database(request).connection() as conn:
        user = conn.execute(
            "SELECT * FROM app_users WHERE email=%s", (body.email,)
        ).fetchone()
        valid = password_matches(
            body.password, user["password_hash"] if user else DUMMY_HASH
        )
        if not user or not valid:
            raise ApiError(401, "invalid_credentials", "Invalid email or password.")
        old_token = request.cookies.get("session", "")
        conn.execute(
            "DELETE FROM app_sessions WHERE token_hash=%s OR expires_at<=now()",
            (hashlib.sha256(old_token.encode()).hexdigest(),),
        )
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        expires = now() + timedelta(hours=24)
        conn.execute(
            "INSERT INTO app_sessions VALUES (%s,%s,%s,%s)",
            (hashlib.sha256(token.encode()).hexdigest(), user["id"], csrf, expires),
        )
    response.set_cookie(
        "session",
        token,
        max_age=86400,
        httponly=True,
        secure=request.app.state.settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    return {
        "user": public_user(user),
        "session": {"expires_at": expires, "csrf_token": csrf},
    }


@router.get("/auth/me", response_model=AuthenticatedUser)
def me(user: CurrentUser) -> dict:
    return {
        "user": public_user(user),
        "session": {"expires_at": user["expires_at"], "csrf_token": user["csrf_token"]},
    }


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response, user: CurrentUser) -> None:
    with database(request).connection() as conn:
        conn.execute(
            "DELETE FROM app_sessions WHERE token_hash=%s", (user["token_hash"],)
        )
    response.delete_cookie(
        "session",
        path="/",
        secure=request.app.state.settings.session_cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.get("/subjects", response_model=Page[Subject])
def subjects(
    request: Request,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    with database(request).connection() as conn:
        rows = conn.execute(
            """SELECT s.id,s.name,json_build_object('id',u.id,'display_name',u.display_name) AS teacher
            FROM subjects s JOIN app_users u ON u.id=s.teacher_id WHERE
            (%s='teacher' AND s.teacher_id=%s) OR (%s='student' AND EXISTS
            (SELECT 1 FROM memberships WHERE subject_id=s.id AND user_id=%s)) ORDER BY s.id""",
            (user["role"], user["id"], user["role"], user["id"]),
        ).fetchall()
    return paginate(rows, limit, cursor, "subjects:" + user["id"])


@router.post("/subjects", status_code=201, response_model=SubjectWithCode)
def create_subject(body: CreateSubject, request: Request, user: CurrentUser) -> dict:
    """Teacher-only. The returned join_code is shown once here; share it with
    students so they can self-enroll via POST /subjects/join."""
    require_role(user, "teacher")
    subject_id = uid("subject")
    with database(request).connection() as conn:
        for _ in range(5):
            code = generate_join_code()
            row = conn.execute(
                """INSERT INTO subjects(id,name,teacher_id,collection,join_code)
                VALUES (%s,%s,%s,%s,%s)
                ON CONFLICT (join_code) DO NOTHING RETURNING *""",
                (subject_id, body.name, user["id"], subject_id, code),
            ).fetchone()
            if row:
                break
        else:
            raise ApiError(
                500,
                "join_code_exhausted",
                "Could not generate a unique join code. Retry the request.",
            )
    return {
        "id": row["id"],
        "name": row["name"],
        "teacher": {"id": user["id"], "display_name": user["display_name"]},
        "join_code": row["join_code"],
    }


@router.post("/subjects/join", status_code=201, response_model=Subject)
def join_subject(body: JoinSubject, request: Request, user: CurrentUser) -> dict:
    """Student-only. Enrolling twice with the same code is a harmless no-op."""
    require_role(user, "student")
    with database(request).connection() as conn:
        row = conn.execute(
            """SELECT s.id,s.name,json_build_object('id',u.id,'display_name',u.display_name) AS teacher
            FROM subjects s JOIN app_users u ON u.id=s.teacher_id WHERE s.join_code=%s""",
            (body.code,),
        ).fetchone()
        if not row:
            raise ApiError(404, "not_found", "Invalid join code.")
        conn.execute(
            "INSERT INTO memberships VALUES (%s,%s) ON CONFLICT DO NOTHING",
            (row["id"], user["id"]),
        )
    return row
