import json
import unittest
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from mcp.types import CallToolResult, TextContent, Tool

from backend.core.helpers import ApiError
from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo
from backend.remote_connect.registry import ConnectionRegistry
from backend.services.project_tutor import ProjectTutor


class ProjectTutorTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.registry = ConnectionRegistry()
        self.session = SimpleNamespace(
            list_tools=AsyncMock(return_value=SimpleNamespace(tools=[
                Tool(name="read_file", description="Read file", inputSchema={"type": "object"}),
                Tool(name="write_file", description="Unsupported write", inputSchema={"type": "object"}),
            ])),
            call_tool=AsyncMock(return_value=CallToolResult(content=[TextContent(type="text", text="file data")])),
        )
        self.registry.add(RemoteConnection(
            info=ConnectionInfo(id="project", name="Demo", connected_at=datetime.now(UTC)),
            user_id="owner", session=self.session,
        ))
        self.completion = SimpleNamespace(complete=AsyncMock())
        self.tutor = ProjectTutor(self.registry, self.completion)

    def tool_message(self, name: str = "read_file", arguments: str = '{"path":"README.md"}') -> dict:
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call1", "type": "function", "function": {"name": name, "arguments": arguments},
        }]}

    async def test_cannot_read_another_users_connection(self) -> None:
        with self.assertRaises(ApiError) as raised:
            await self.tutor.reply("project", "other", {})
        self.assertEqual(raised.exception.code, "project_disconnected")
        self.session.list_tools.assert_not_awaited()
        self.completion.complete.assert_not_awaited()

    async def test_write_tools_are_not_exposed_or_executed(self) -> None:
        self.completion.complete.return_value = self.tool_message("write_file")
        with self.assertRaises(ApiError):
            await self.tutor.reply("project", "owner", {})
        tools = self.completion.complete.call_args.args[1]
        self.assertEqual([tool["function"]["name"] for tool in tools], ["read_file"])
        self.session.call_tool.assert_not_awaited()

    async def test_invalid_tool_arguments_are_not_executed(self) -> None:
        self.completion.complete.return_value = self.tool_message(arguments="[]")
        with self.assertRaises(ApiError):
            await self.tutor.reply("project", "owner", {})
        self.session.call_tool.assert_not_awaited()

    async def test_tool_loop_is_bounded(self) -> None:
        self.completion.complete.return_value = self.tool_message()
        with self.assertRaises(ApiError) as raised:
            await self.tutor.reply("project", "owner", {})
        self.assertEqual(raised.exception.code, "project_tool_limit")
        self.assertLessEqual(self.session.call_tool.await_count, 8)

    async def test_tool_context_is_bounded(self) -> None:
        self.session.call_tool.return_value = CallToolResult(content=[TextContent(type="text", text="x" * 100000)])
        self.completion.complete.side_effect = [self.tool_message(), {
            "role": "assistant", "content": json.dumps({"content": "Answer", "question": None}),
        }]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Answer")
        messages = self.completion.complete.call_args.args[0]
        self.assertLess(len(messages[-1]["content"]), 12500)
        self.assertIn("truncated", messages[-1]["content"])

    async def test_disconnect_during_generation_blocks_tool_call(self) -> None:
        async def disconnect(messages, tools):
            self.registry.remove("project")
            return self.tool_message()

        self.completion.complete.side_effect = disconnect
        with self.assertRaises(ApiError) as raised:
            await self.tutor.reply("project", "owner", {})
        self.assertEqual(raised.exception.code, "project_disconnected")
        self.session.call_tool.assert_not_awaited()

    async def test_unexecuted_tool_markup_is_not_shown_as_answer(self) -> None:
        self.completion.complete.return_value = {
            "role": "assistant", "content": json.dumps({
                "content": '<tool_call>{"name":"read_file"}</tool_call>', "question": None,
            }),
        }
        with self.assertRaises(ApiError) as raised:
            await self.tutor.reply("project", "owner", {})
        self.assertEqual(raised.exception.code, "llm_unavailable")
