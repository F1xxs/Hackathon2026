import secrets
from typing import Annotated

from fastapi import HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.core.config import Settings

bearer = HTTPBearer(auto_error=False)


def authorize(header: str | None, settings: Settings, *, admin: bool = False) -> None:
    admin_key = settings.admin_api_key.get_secret_value()
    agent_key = settings.agent_api_key.get_secret_value()
    if not admin_key or not agent_key:
        raise HTTPException(
            503,
            "Configure distinct ADMIN_API_KEY and AGENT_API_KEY before using the knowledge API",
        )
    scheme, _, token = (header or "").partition(" ")
    is_admin = secrets.compare_digest(token.encode(), admin_key.encode())
    is_agent = secrets.compare_digest(token.encode(), agent_key.encode())
    if scheme.lower() != "bearer" or not (is_admin or is_agent):
        raise HTTPException(
            401, "Invalid or missing API key", headers={"WWW-Authenticate": "Bearer"}
        )
    if admin and not is_admin:
        raise HTTPException(403, "Administrator access required")


def require_reader(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> None:
    authorize(request.headers.get("authorization"), request.app.state.settings)


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> None:
    authorize(
        request.headers.get("authorization"), request.app.state.settings, admin=True
    )
