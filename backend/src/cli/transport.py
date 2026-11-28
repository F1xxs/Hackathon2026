from contextlib import asynccontextmanager

import anyio
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage
from websockets.asyncio.client import ClientConnection


@asynccontextmanager
async def websocket_transport(websocket: ClientConnection):
    incoming_send, incoming_receive = anyio.create_memory_object_stream[SessionMessage](16)
    outgoing_send, outgoing_receive = anyio.create_memory_object_stream[SessionMessage](16)

    async def receive() -> None:
        async with incoming_send:
            async for data in websocket:
                await incoming_send.send(SessionMessage(JSONRPCMessage.model_validate_json(data)))

    async def send() -> None:
        async with outgoing_receive:
            async for message in outgoing_receive:
                await websocket.send(message.message.model_dump_json(by_alias=True, exclude_none=True))

    async with anyio.create_task_group() as tasks:
        tasks.start_soon(receive)
        tasks.start_soon(send)
        try:
            yield incoming_receive, outgoing_send
        finally:
            tasks.cancel_scope.cancel()
