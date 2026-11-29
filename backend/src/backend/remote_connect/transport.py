import json
from contextlib import asynccontextmanager
from typing import Any

import anyio
from fastapi import WebSocket, WebSocketDisconnect
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage


CUSTOM_EVENTS = {"code_changed", "code_candidate"}


def custom_event(data: str) -> dict[str, Any] | None:
    try:
        value = json.loads(data)
    except json.JSONDecodeError:
        return None
    if isinstance(value, dict) and value.get("type") in CUSTOM_EVENTS:
        return value
    return None


@asynccontextmanager
async def websocket_transport(websocket: WebSocket):
    incoming_send, incoming_receive = anyio.create_memory_object_stream[SessionMessage](16)
    outgoing_send, outgoing_receive = anyio.create_memory_object_stream[SessionMessage](16)
    event_send, event_receive = anyio.create_memory_object_stream[dict[str, Any]](64)
    disconnected = anyio.Event()
    send_lock = anyio.Lock()

    async def receive() -> None:
        try:
            async with incoming_send, event_send:
                while True:
                    data = await websocket.receive_text()
                    if len(data.encode("utf-8")) > 1024 * 1024:
                        await websocket.close(code=1009)
                        return
                    event = custom_event(data)
                    if event is not None:
                        await event_send.send(event)
                        continue
                    await incoming_send.send(SessionMessage(JSONRPCMessage.model_validate_json(data)))
        except WebSocketDisconnect:
            pass
        finally:
            await event_send.aclose()
            await incoming_send.aclose()
            disconnected.set()

    async def send() -> None:
        try:
            async with outgoing_receive:
                async for message in outgoing_receive:
                    async with send_lock:
                        await websocket.send_text(message.message.model_dump_json(by_alias=True, exclude_none=True))
        except WebSocketDisconnect:
            pass
        finally:
            await outgoing_receive.aclose()
            disconnected.set()

    async def send_event(event: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_text(json.dumps(event, separators=(",", ":")))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(receive)
        tasks.start_soon(send)
        try:
            yield incoming_receive, outgoing_send, event_receive, send_event, disconnected
        finally:
            tasks.cancel_scope.cancel()
