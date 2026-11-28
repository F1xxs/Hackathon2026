from contextlib import asynccontextmanager

import anyio
from fastapi import WebSocket, WebSocketDisconnect
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage


@asynccontextmanager
async def websocket_transport(websocket: WebSocket):
    incoming_send, incoming_receive = anyio.create_memory_object_stream[SessionMessage](16)
    outgoing_send, outgoing_receive = anyio.create_memory_object_stream[SessionMessage](16)
    disconnected = anyio.Event()

    async def receive() -> None:
        try:
            async with incoming_send:
                while True:
                    data = await websocket.receive_text()
                    if len(data.encode("utf-8")) > 1024 * 1024:
                        await websocket.close(code=1009)
                        return
                    await incoming_send.send(SessionMessage(JSONRPCMessage.model_validate_json(data)))
        except WebSocketDisconnect:
            pass
        finally:
            disconnected.set()

    async def send() -> None:
        try:
            async with outgoing_receive:
                async for message in outgoing_receive:
                    await websocket.send_text(message.message.model_dump_json(by_alias=True, exclude_none=True))
        except WebSocketDisconnect:
            pass
        finally:
            disconnected.set()

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(receive)
        tasks.start_soon(send)
        try:
            yield incoming_receive, outgoing_send, disconnected
        finally:
            tasks.cancel_scope.cancel()
