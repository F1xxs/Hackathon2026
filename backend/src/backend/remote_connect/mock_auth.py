from typing import Annotated

from fastapi import Depends, HTTPException
from starlette.requests import HTTPConnection

# TODO: Replace this dependency with the shared authentication implementation.
MOCK_USERS = {"dev-token": "dev-user", "other-dev-token": "other-user"}


def authenticate(connection: HTTPConnection) -> str:
    scheme, _, token = connection.headers.get("authorization", "").partition(" ")
    user_id = MOCK_USERS.get(token) if scheme.lower() == "bearer" else None
    if user_id is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid mock credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_id


CurrentUser = Annotated[str, Depends(authenticate)]
