import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import anyio
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from mcp import ClientSession
from pydantic import ValidationError

from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.auth import CurrentUser, authenticate
from backend.remote_connect.models import ConnectionInfo, RegisterConnection
from backend.remote_connect.registry import ConnectionRegistry
from backend.remote_connect.transport import websocket_transport
from backend.api.accounts import CurrentUser as BrowserUser

logger = logging.getLogger(__name__)


def create_router(registry: ConnectionRegistry) -> APIRouter:
    router = APIRouter(prefix="/api/remote-connect", tags=["remote-connect"])

    @router.get("/projects")
    async def list_projects(user: BrowserUser) -> list[ConnectionInfo]:
        return registry.list_for(user["id"])

    @router.get("/connections")
    async def list_connections(user_id: CurrentUser) -> list[ConnectionInfo]:
        return registry.list_for(user_id)

    @router.websocket("/connect")
    async def connect(websocket: WebSocket) -> None:
        try:
            user_id = await authenticate(websocket)
        except HTTPException:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        connection_id = str(uuid4())
        try:
            with anyio.fail_after(10):
                data = await websocket.receive_text()
            if len(data.encode("utf-8")) > 4096:
                await websocket.close(code=1009)
                return
            registration = RegisterConnection.model_validate_json(data)
            await websocket.send_json({"type": "connected", "connection_id": connection_id})
            async with (
                websocket_transport(websocket) as (read, write, disconnected),
                ClientSession(read, write, read_timeout_seconds=timedelta(seconds=15)) as session,
            ):
                with anyio.fail_after(10):
                    await session.initialize()
                info = ConnectionInfo(
                    id=connection_id,
                    name=registration.name,
                    connected_at=datetime.now(UTC),
                )
                registry.add(RemoteConnection(info=info, user_id=user_id, session=session))
                try:
                    await disconnected.wait()
                finally:
                    registry.remove(connection_id)
        except WebSocketDisconnect:
            pass
        except (ValidationError, TimeoutError):
            await websocket.close(code=1008)
        except Exception:
            logger.exception("Remote connection %s failed", connection_id)
            if websocket.client_state.name == "CONNECTED":
                await websocket.close(code=1011)
        finally:
            registry.remove(connection_id)

    return router
