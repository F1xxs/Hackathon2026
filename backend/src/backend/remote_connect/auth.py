import hashlib
from typing import Annotated

from fastapi import Depends, HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection

from backend.core.sessions import session_user


def bearer_user(connection: HTTPConnection, token: str) -> dict | None:
    user = session_user(connection, token)
    if user is not None:
        return user
    with connection.app.state.knowledge.database.connection() as conn:
        return conn.execute(
            """SELECT u.*,d.id AS device_id,d.expires_at FROM remote_devices d
            JOIN app_users u ON u.id=d.user_id WHERE d.token_hash=%s AND d.expires_at>now()""",
            (hashlib.sha256(token.encode()).hexdigest(),),
        ).fetchone()


async def authenticate_user(connection: HTTPConnection) -> dict:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    user = await run_in_threadpool(bearer_user, connection, token) if scheme.lower() == "bearer" and token else None
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired CLI credential. Run remote-connect again to sign in.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


async def authenticate(connection: HTTPConnection) -> str:
    return (await authenticate_user(connection))["id"]


CurrentUser = Annotated[str, Depends(authenticate)]
