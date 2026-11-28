from typing import Annotated

from fastapi import Depends, HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection

from backend.core.sessions import session_user


async def authenticate(connection: HTTPConnection) -> str:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    user = await run_in_threadpool(session_user, connection, token) if scheme.lower() == "bearer" else None
    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired user session. Log in and use the session token as a bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user["id"]


CurrentUser = Annotated[str, Depends(authenticate)]
