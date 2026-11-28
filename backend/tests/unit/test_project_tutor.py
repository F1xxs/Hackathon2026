import json
import unittest
from dataclasses import replace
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
            user_id="owner", session=self.session, tools=self.session.list_tools.return_value.tools,
        ))
        self.completion = SimpleNamespace(complete=AsyncMock())
        self.tutor = ProjectTutor(self.registry, self.completion)

    def tool_message(self, name: str = "read_file", arguments: str = '{"path":"README.md"}') -> dict:
        return {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call1", "type": "function", "function": {"name": name, "arguments": arguments},
        }]}

    async def test_cannot_read_another_users_connection(self) -> None:
        self.completion.complete.return_value = {
            "role": "assistant", "content": json.dumps({"content": "No project access", "question": None}),
        }
        await self.tutor.reply("project", "other", {})
        self.session.list_tools.assert_not_awaited()
        self.session.call_tool.assert_not_awaited()
        self.assertEqual(self.completion.complete.call_args.args[1], [])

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
        self.assertLessEqual(self.session.call_tool.await_count, self.tutor.limits.max_tool_calls)
        self.assertEqual(self.completion.complete.await_count, self.tutor.limits.max_rounds)
        self.assertFalse(self.completion.complete.call_args.kwargs["allow_tools"])

    async def test_tool_context_is_bounded(self) -> None:
        self.session.call_tool.return_value = CallToolResult(content=[TextContent(type="text", text="x" * 100000)])
        self.completion.complete.side_effect = [self.tool_message(), {
            "role": "assistant", "content": json.dumps({"content": "Answer", "question": None}),
        }]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Answer")
        messages = self.completion.complete.call_args.args[0]
        self.assertLessEqual(len(messages[-1]["content"]), self.tutor.limits.max_result_chars)
        self.assertIn("truncated", messages[-1]["content"])

    async def test_disconnect_during_generation_blocks_reads_but_keeps_chatting(self) -> None:
        async def disconnect(messages, tools):
            if tools:
                self.registry.remove("project")
                return self.tool_message()
            return {"role": "assistant", "content": json.dumps({"content": "Project is offline", "question": None})}

        self.completion.complete.side_effect = disconnect
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Project is offline")
        self.session.call_tool.assert_not_awaited()
        self.assertEqual(self.completion.complete.call_args.args[1], [])
        notices = [message for message in self.completion.complete.call_args.args[0]
                   if message["role"] == "system" and message["content"].startswith("Project disconnected.")]
        self.assertEqual(len(notices), 1)

    async def test_simple_message_does_not_read_or_discover_files(self) -> None:
        self.completion.complete.return_value = {
            "role": "assistant", "content": json.dumps({"content": "ok", "question": None}),
        }
        result = await self.tutor.reply("project", "owner", {"conversation": [{"role": "user", "content": "say ok"}]})
        self.assertEqual(result["content"], "ok")
        self.completion.complete.assert_awaited_once()
        self.session.list_tools.assert_not_awaited()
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

    async def test_round_budget_finishes_with_an_answer(self) -> None:
        self.completion.complete.side_effect = [self.tool_message()] * 19 + [{
            "role": "assistant", "content": json.dumps({"content": "Partial findings", "question": None}),
        }]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Partial findings")
        self.assertEqual(self.session.call_tool.await_count, 19)
        self.assertEqual(self.completion.complete.await_count, 20)
        self.assertFalse(self.completion.complete.call_args.kwargs["allow_tools"])

    async def test_large_tool_batch_stops_at_call_budget_and_finishes(self) -> None:
        message = self.tool_message()
        message["tool_calls"] = [
            {**self.tool_message()["tool_calls"][0], "id": f"call{index}"}
            for index in range(45)
        ]
        self.completion.complete.side_effect = [message, {
            "role": "assistant", "content": json.dumps({"content": "Findings", "question": None}),
        }]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Findings")
        self.assertEqual(self.session.call_tool.await_count, 40)
        messages = self.completion.complete.call_args.args[0]
        results = [item for item in messages if item["role"] == "tool"]
        self.assertEqual(len(results), 45)
        self.assertEqual(len({item["tool_call_id"] for item in results}), 45)
        self.assertIn("not executed", results[-1]["content"])
        self.assertFalse(self.completion.complete.call_args.kwargs["allow_tools"])

    async def test_context_budget_finishes_without_more_reads(self) -> None:
        self.tutor.limits = replace(self.tutor.limits, max_context_chars=32)
        self.completion.complete.side_effect = [self.tool_message(), {
            "role": "assistant", "content": json.dumps({"content": "Limited context", "question": None}),
        }]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Limited context")
        self.session.call_tool.assert_awaited_once()
        messages = self.completion.complete.call_args.args[0]
        self.assertEqual(len(next(item["content"] for item in messages if item["role"] == "tool")), 32)
        self.assertFalse(self.completion.complete.call_args.kwargs["allow_tools"])

    async def test_reading_deadline_reserves_final_answer_without_more_reads(self) -> None:
        self.tutor.limits = replace(self.tutor.limits, reading_seconds=0)
        self.completion.complete.return_value = {
            "role": "assistant", "content": json.dumps({"content": "Could not inspect files", "question": None}),
        }
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result["content"], "Could not inspect files")
        self.session.call_tool.assert_not_awaited()
        self.assertFalse(self.completion.complete.call_args.kwargs["allow_tools"])

    async def test_markdown_answer_after_read_is_returned_instead_of_502(self) -> None:
        answer = "## Project overview\n\nSee `README.md`.\n\n```python\nprint('example')\n```"
        self.completion.complete.side_effect = [self.tool_message(), {"role": "assistant", "content": answer}]
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result, {"content": answer, "question": None})
        self.session.call_tool.assert_awaited_once()

    async def test_plain_acknowledgment_does_not_need_json_or_file_reads(self) -> None:
        self.completion.complete.return_value = {"role": "assistant", "content": "ok"}
        result = await self.tutor.reply("project", "owner", {})
        self.assertEqual(result, {"content": "ok", "question": None})
        self.session.call_tool.assert_not_awaited()
