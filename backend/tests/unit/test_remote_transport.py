import asyncio
import json
import unittest
from typing import cast

from fastapi import WebSocket
from mcp.shared.message import SessionMessage
from mcp.types import JSONRPCMessage

from backend.remote_connect.transport import custom_event as bridge_custom_event
from backend.remote_connect.transport import (
    websocket_transport as bridge_websocket_transport,
)
from cli.transport import custom_event as cli_custom_event
from cli.transport import websocket_transport as cli_websocket_transport
from tests.fake_bridge_socket import FakeBridgeSocket
from tests.fake_client_socket import FakeClientSocket


def test_custom_events_do_not_break_jsonrpc_classification() -> None:
    hint = json.dumps({"type": "tutor_hint"})
    candidate_event = json.dumps({"type": "code_candidate"})
    watchdog_event = json.dumps({"type": "watchdog_status", "enabled": True})
    request = json.dumps({"jsonrpc": "2.0", "method": "tools/list", "id": 1})
    assert cli_custom_event(hint) == {"type": "tutor_hint"}
    assert cli_custom_event(watchdog_event) == {
        "type": "watchdog_status",
        "enabled": True,
    }
    assert bridge_custom_event(candidate_event) == {"type": "code_candidate"}
    assert cli_custom_event(request) is None
    assert bridge_custom_event(request) is None


class TransportInterleavingTests(unittest.IsolatedAsyncioTestCase):
    async def test_bridge_interleaves_custom_events_with_jsonrpc_messages(self) -> None:
        websocket = FakeBridgeSocket()
        request = json.dumps({"jsonrpc": "2.0", "method": "tools/list", "id": 1})
        candidate_event = json.dumps(
            {"type": "code_candidate", "event_id": "candidate"}
        )
        websocket.incoming.put_nowait(request)
        websocket.incoming.put_nowait(candidate_event)
        async with bridge_websocket_transport(cast(WebSocket, websocket)) as (
            read,
            write,
            events,
            send_event,
            _,
        ):
            message = await asyncio.wait_for(read.receive(), timeout=1)
            event = await asyncio.wait_for(events.receive(), timeout=1)
            self.assertEqual(
                message.message.model_dump(mode="json", exclude_none=True)["method"],
                "tools/list",
            )
            self.assertEqual(event, {"type": "code_candidate", "event_id": "candidate"})
            await write.send(
                SessionMessage(
                    JSONRPCMessage.model_validate_json(
                        json.dumps({"jsonrpc": "2.0", "id": 1, "result": {}})
                    )
                )
            )
            await send_event({"type": "tutor_hint", "hint_id": "hint"})
            sent = [
                json.loads(await asyncio.wait_for(websocket.outgoing.get(), timeout=1))
                for _ in range(2)
            ]
        self.assertEqual(
            {item.get("type") for item in sent if "type" in item}, {"tutor_hint"}
        )
        self.assertIn({"jsonrpc": "2.0", "id": 1, "result": {}}, sent)

    async def test_cli_interleaves_tutor_hints_with_jsonrpc_messages(self) -> None:
        websocket = FakeClientSocket()
        request = json.dumps({"jsonrpc": "2.0", "id": 2, "result": {}})
        hint_event = json.dumps({"type": "tutor_hint", "hint_id": "hint"})
        websocket.incoming.put_nowait(request)
        websocket.incoming.put_nowait(hint_event)
        async with cli_websocket_transport(websocket) as (
            read,
            write,
            events,
            send_event,
        ):  # type: ignore[arg-type]
            message = await asyncio.wait_for(read.receive(), timeout=1)
            event = await asyncio.wait_for(events.receive(), timeout=1)
            self.assertEqual(
                message.message.model_dump(mode="json", exclude_none=True)["id"], 2
            )
            self.assertEqual(event, {"type": "tutor_hint", "hint_id": "hint"})
            await write.send(
                SessionMessage(
                    JSONRPCMessage.model_validate_json(
                        json.dumps({"jsonrpc": "2.0", "method": "tools/list", "id": 3})
                    )
                )
            )
            await send_event({"type": "code_candidate", "event_id": "candidate"})
            sent = [
                json.loads(await asyncio.wait_for(websocket.outgoing.get(), timeout=1))
                for _ in range(2)
            ]
        self.assertIn({"jsonrpc": "2.0", "method": "tools/list", "id": 3}, sent)
        self.assertIn({"type": "code_candidate", "event_id": "candidate"}, sent)
