import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from mcp.types import CallToolResult, TextContent, Tool

from backend.core.settings.watchdog import WatchdogSettings
from backend.remote_connect.registry import ConnectionRegistry
from backend.schemas.watchdog import WatchdogProjectSettings
from backend.watchdog.reviewer import WatchdogReviewer
from tests.watchdog_helpers import candidate


class WatchdogReviewerTests(unittest.IsolatedAsyncioTestCase):
    async def test_triage_accepts_only_an_exact_skip_sentinel(self) -> None:
        completion = SimpleNamespace(
            complete=AsyncMock(return_value={"content": "SKIP"})
        )
        reviewer = WatchdogReviewer(
            ConnectionRegistry(), completion, WatchdogSettings()
        )
        project = WatchdogProjectSettings(
            enabled=True, triage_model="cheap", cooldown_seconds=0
        )
        assert await reviewer.triage(candidate(), project) is None
        assert completion.complete.await_args.kwargs["model"] == "cheap"
        completion.complete.return_value = {"content": " skip "}
        assert await reviewer.triage(candidate(), project) is None
        completion.complete.return_value = {
            "content": "SKIP because it looks intentional"
        }
        assert await reviewer.triage(candidate(), project) is None
        completion.complete.return_value = {
            "content": json.dumps({"suspicion": "Off-by-one"})
        }
        assert await reviewer.triage(candidate(), project) == "Off-by-one"


@pytest.mark.parametrize("status", ["bug", "resolved"])
def test_verification_requires_current_project_evidence(status):
    completion = SimpleNamespace(complete=AsyncMock(return_value={
        "content": json.dumps({"status": status, "message": "The condition is inverted."}),
    }))
    reviewer = WatchdogReviewer(ConnectionRegistry(), completion, WatchdogSettings())

    result = asyncio.run(reviewer.verify(candidate(), "owner", {"message": "Old hint"}, "Inverted condition"))

    assert result.status == "unknown"


@pytest.mark.parametrize("read_error, expected", [(False, "bug"), (True, "unknown")])
def test_verification_requires_a_successful_code_read(read_error, expected):
    registry = ConnectionRegistry()
    session = SimpleNamespace(call_tool=AsyncMock(return_value=CallToolResult(
        isError=read_error,
        content=[TextContent(type="text", text="Permission denied" if read_error else "if not ready: start()")],
    )))
    registry.add(SimpleNamespace(
        info=SimpleNamespace(id="project"), user_id="owner", expires_at=None,
        tools=[Tool(name="read_file", inputSchema={"type": "object"})], session=session,
    ))
    completion = SimpleNamespace(complete=AsyncMock(side_effect=[
        {"role": "assistant", "tool_calls": [{
            "id": "read-code", "type": "function",
            "function": {"name": "read_file", "arguments": json.dumps({"path": "app.py"})},
        }]},
        {"content": json.dumps({"status": "bug", "message": "The condition is inverted."})},
    ]))
    reviewer = WatchdogReviewer(registry, completion, WatchdogSettings())

    result = asyncio.run(reviewer.verify(candidate(), "owner", None, "Inverted condition"))

    assert result.status == expected
