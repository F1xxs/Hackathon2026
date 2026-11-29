import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from backend.api.accounts import CurrentUser
from backend.core.settings.watchdog import WatchdogSettings
from backend.schemas.watchdog import (
    PromoteHint,
    TutorHint,
    WatchdogProjectSettings,
    WatchdogSettingsUpdate,
)
from backend.watchdog.events import clear_hint_event, tutor_hint_event
from backend.watchdog.hub import HintEventHub
from backend.watchdog.publisher import HintPublisher
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore


def create_watchdog_router(
    store: WatchdogStore,
    hub: HintEventHub,
    settings: WatchdogSettings,
    project_settings: WatchdogSettingsStore,
    publisher: HintPublisher,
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
        return await run_in_threadpool(
            project_settings.update_settings, project_id, user["id"], body
        )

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
                                timeout=settings.watchdog_sse_keepalive_seconds,
                            )
                        except TimeoutError:
                            yield ": keepalive\n\n"
                            continue
                        yield sse(str(event.get("type", "message")), event)
            except asyncio.CancelledError:
                return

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
