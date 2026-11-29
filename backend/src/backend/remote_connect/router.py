import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import anyio
from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool
from mcp import ClientSession
from pydantic import ValidationError

from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.auth import CurrentUser, authenticate_user
from backend.remote_connect.models import (
    ConnectionInfo,
    ProjectInfo,
    RegisterConnection,
)
from backend.core.helpers import database
from backend.remote_connect.registry import ConnectionRegistry
from backend.remote_connect.transport import websocket_transport
from backend.api.accounts import CurrentUser as BrowserUser
from backend.watchdog.settings_store import WatchdogSettingsStore

logger = logging.getLogger(__name__)


def create_router(
    registry: ConnectionRegistry, watchdog_settings: WatchdogSettingsStore
) -> APIRouter:
    router = APIRouter(prefix="/api/remote-connect", tags=["remote-connect"])

    @router.get("/projects")
    def list_projects(request: Request, user: BrowserUser) -> list[ProjectInfo]:
        with database(request).connection() as conn:
            rows = conn.execute(
                "SELECT id,name,connected_at FROM remote_projects WHERE user_id=%s ORDER BY connected_at DESC,id",
                (user["id"],),
            ).fetchall()
        return [
            ProjectInfo(
                **row, connected=registry.get_for(row["id"], user["id"]) is not None
            )
            for row in rows
        ]

    @router.get("/connections")
    async def list_connections(user_id: CurrentUser) -> list[ConnectionInfo]:
        return registry.list_for(user_id)

    @router.websocket("/connect")
    async def connect(websocket: WebSocket) -> None:
        try:
            user = await authenticate_user(websocket)
            user_id = user["id"]
        except HTTPException:
            await websocket.close(code=1008)
            return

        await websocket.accept()
        connection_id = str(uuid4())
        session_id = str(uuid4())
        remote: RemoteConnection | None = None
        reserved = False
        try:
            with anyio.fail_after(10):
                data = await websocket.receive_text()
            if len(data.encode("utf-8")) > 4096:
                await websocket.close(code=1009)
                return
            registration = RegisterConnection.model_validate_json(data)
            connection_id = str(registration.project_id or connection_id)
            if not registry.reserve(connection_id):
                await websocket.close(code=1013, reason="Project is already connected")
                return
            reserved = True

            def remember_project() -> bool:
                with websocket.app.state.knowledge.database.connection() as conn:
                    return (
                        conn.execute(
                            """INSERT INTO remote_projects(id,user_id,device_id,name) VALUES (%s,%s,%s,%s)
                        ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,device_id=EXCLUDED.device_id,connected_at=now()
                        WHERE remote_projects.user_id=EXCLUDED.user_id RETURNING id""",
                            (
                                connection_id,
                                user_id,
                                user.get("device_id"),
                                registration.name,
                            ),
                        ).fetchone()
                        is not None
                    )

            if not await run_in_threadpool(remember_project):
                await websocket.close(
                    code=1008, reason="Project belongs to another account"
                )
                return
            watchdog = await run_in_threadpool(
                watchdog_settings.settings, connection_id, user_id
            )
            await websocket.send_json(
                {
                    "type": "connected",
                    "connection_id": connection_id,
                    "session_id": session_id,
                    "watchdog_enabled": watchdog.enabled,
                }
            )
            async with (
                websocket_transport(websocket) as (
                    read,
                    write,
                    events,
                    send_event,
                    disconnected,
                ),
                ClientSession(
                    read, write, read_timeout_seconds=timedelta(seconds=15)
                ) as session,
            ):
                with anyio.fail_after(10):
                    await session.initialize()
                    definitions = await session.list_tools()
                info = ConnectionInfo(
                    id=connection_id,
                    name=registration.name,
                    connected_at=datetime.now(UTC),
                )

                async def disconnect() -> None:
                    await websocket.close(code=1008, reason="CLI access revoked")

                remote = RemoteConnection(
                    info=info,
                    user_id=user_id,
                    session=session,
                    tools=definitions.tools,
                    device_id=user.get("device_id"),
                    expires_at=user["expires_at"],
                    disconnect=disconnect,
                    send_event=send_event,
                    session_id=session_id,
                )
                registry.add(remote)
                await websocket.app.state.watchdog.reset_project(connection_id)

                async def handle_bridge_events() -> None:
                    async with events:
                        async for event in events:
                            try:
                                await websocket.app.state.watchdog.handle_event(
                                    remote, user, event
                                )
                            except (ValidationError, ValueError) as exc:
                                fields = (
                                    [error["loc"] for error in exc.errors()]
                                    if isinstance(exc, ValidationError)
                                    else []
                                )
                                logger.warning(
                                    "Remote bridge event rejected fields=%s", fields
                                )

                async def keepalive() -> None:
                    while not disconnected.is_set():
                        with anyio.move_on_after(15):
                            await disconnected.wait()
                        if disconnected.is_set():
                            break
                        try:
                            await authenticate_user(websocket)
                        except HTTPException:
                            await disconnect()
                            break

                try:
                    async with anyio.create_task_group() as tasks:
                        tasks.start_soon(handle_bridge_events)
                        tasks.start_soon(keepalive)
                        await disconnected.wait()
                        tasks.cancel_scope.cancel()
                finally:
                    with anyio.CancelScope(shield=True):
                        await websocket.app.state.watchdog.reset_project(connection_id)
                    registry.remove(connection_id, remote)
        except WebSocketDisconnect:
            pass
        except (ValidationError, TimeoutError):
            await websocket.close(code=1008)
        except Exception:
            logger.exception("Remote connection %s failed", connection_id)
            if websocket.client_state.name == "CONNECTED":
                await websocket.close(code=1011)
        finally:
            if reserved:
                registry.release(connection_id)
            if remote is not None:
                registry.remove(connection_id, remote)

    return router
