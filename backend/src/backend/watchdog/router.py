import asyncio
import json
import logging
from collections.abc import AsyncIterator
from typing import Any

from anyio import BrokenResourceError, ClosedResourceError
from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from starlette.websockets import WebSocketDisconnect

from backend.api.accounts import CurrentUser
from backend.remote_connect.registry import ConnectionRegistry
from backend.schemas.watchdog import (
    PromoteHint,
    TutorHint,
    WatchdogProjectSettings,
    WatchdogSettingsUpdate,
)
from backend.watchdog.events import clear_hint_event, tutor_hint_event
from backend.watchdog.hub import HintEventHub
from backend.watchdog.limits import SSE_KEEPALIVE_SECONDS
from backend.watchdog.publisher import HintPublisher
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore


logger = logging.getLogger(__name__)


def create_watchdog_router(
    store: WatchdogStore,
    hub: HintEventHub,
    project_settings: WatchdogSettingsStore,
    publisher: HintPublisher,
    connections: ConnectionRegistry,
) -> APIRouter:
    router = APIRouter(prefix="/api/remote-connect/projects", tags=["watchdog"])

    @router.get("/{project_id}/watchdog", response_model=WatchdogProjectSettings)
    async def get_watchdog(
        project_id: str, user: CurrentUser
    ) -> WatchdogProjectSettings:
        return await run_in_threadpool(
            project_settings.settings, project_id, user["id"]
        )

    @router.patch("/{project_id}/watchdog", response_model=WatchdogProjectSettings)
    async def update_watchdog(
        project_id: str,
        body: WatchdogSettingsUpdate,
        user: CurrentUser,
    ) -> WatchdogProjectSettings:
        updated = await run_in_threadpool(
            project_settings.update_settings, project_id, user["id"], body
        )
        if body.enabled is None:
            return updated
        connection = connections.get_for(project_id, user["id"])
        if connection is None or connection.send_event is None:
            return updated
        try:
            await connection.send_event(
                {"type": "watchdog_status", "enabled": updated.enabled}
            )
        except (
            BrokenResourceError,
            ClosedResourceError,
            RuntimeError,
            WebSocketDisconnect,
        ):
            logger.debug("Watchdog status could not reach connected CLI", exc_info=True)
        return updated

    @router.get("/{project_id}/hints", response_model=list[TutorHint])
    async def list_hints(project_id: str, user: CurrentUser) -> list[dict[str, Any]]:
        hints = await run_in_threadpool(store.active_hints, project_id, user["id"])
        return [tutor_hint_event(project_id, hint) for hint in hints]

    @router.get("/{project_id}/hints/events")
    async def hint_events(
        project_id: str,
        request: Request,
        user: CurrentUser,
    ) -> StreamingResponse:
        await run_in_threadpool(store.active_hints, project_id, user["id"])

        async def events() -> AsyncIterator[str]:
            try:
                async with hub.subscribe(project_id, user["id"]) as queue:
                    hints = await run_in_threadpool(
                        store.active_hints, project_id, user["id"]
                    )
                    logger.info(
                        "Hint stream subscribed project=%s user=%s initial_hints=%d",
                        project_id,
                        user["id"],
                        len(hints),
                    )
                    snapshot = {
                        "items": [tutor_hint_event(project_id, hint) for hint in hints]
                    }
                    yield sse("snapshot", snapshot)
                    while True:
                        if await request.is_disconnected():
                            return
                        try:
                            event = await asyncio.wait_for(
                                queue.get(),
                                timeout=SSE_KEEPALIVE_SECONDS,
                            )
                        except TimeoutError:
                            yield ": keepalive\n\n"
                            continue
                        logger.info(
                            "Hint stream event project=%s user=%s type=%s event_id=%s",
                            project_id,
                            user["id"],
                            event.get("type"),
                            event.get("event_id"),
                        )
                        yield sse(str(event.get("type", "message")), event)
            except asyncio.CancelledError:
                return
            except (BrokenResourceError, ClosedResourceError):
                logger.debug(
                    "Hint stream disconnected project=%s user=%s",
                    project_id,
                    user["id"],
                )
            except Exception:
                logger.exception(
                    "Hint stream failed project=%s user=%s",
                    project_id,
                    user["id"],
                )
                raise

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    @router.post("/{project_id}/hints/{hint_id}/dismiss", status_code=204)
    async def dismiss_hint(project_id: str, hint_id: str, user: CurrentUser) -> None:
        hint = await run_in_threadpool(store.dismiss, project_id, user["id"], hint_id)
        if hint is None:
            return
        event = clear_hint_event(project_id, hint, "dismissed")
        await publisher.publish(project_id, user["id"], event)

    @router.post("/{project_id}/hints/{hint_id}/promote", response_model=PromoteHint)
    async def promote_hint(
        project_id: str, hint_id: str, user: CurrentUser
    ) -> dict[str, Any]:
        return await run_in_threadpool(store.promote, project_id, user["id"], hint_id)

    return router


def sse(event: str, value: dict[str, Any]) -> str:
    data = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    return f"event: {event}\ndata: {data}\n\n"
