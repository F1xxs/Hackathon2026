import json
import logging

import anyio
from mcp.shared.exceptions import McpError

from backend.remote_connect.registry import ConnectionRegistry

logger = logging.getLogger(__name__)


class ProjectToolbox:
    allowed_tools = {"list_directory", "read_file", "search_files"}

    def __init__(self, registry: ConnectionRegistry, connection_id: str, user_id: str, timeout_seconds: float) -> None:
        self.registry = registry
        self.connection_id = connection_id
        self.user_id = user_id
        self.timeout_seconds = timeout_seconds
        connection = registry.get_for(connection_id, user_id)
        self._definitions: list[dict] = [
            {"type": "function", "function": {
                "name": tool.name, "description": tool.description, "parameters": tool.inputSchema,
            }}
            for tool in (connection.tools if connection else []) if tool.name in self.allowed_tools
        ]
        self.available = {tool["function"]["name"] for tool in self._definitions}

    @property
    def connected(self) -> bool:
        return self.registry.get_for(self.connection_id, self.user_id) is not None

    @property
    def definitions(self) -> list[dict]:
        return self._definitions if self.connected else []

    async def execute(self, call: dict) -> str:
        function = call["function"]
        name = function["name"]
        try:
            arguments = json.loads(function["arguments"])
        except json.JSONDecodeError as exc:
            logger.warning("Project tool arguments are not valid JSON line=%s column=%s", exc.lineno, exc.colno)
            raise
        if name not in self.available or not isinstance(arguments, dict):
            raise ValueError("Unsupported tool call")
        connection = self.registry.get_for(self.connection_id, self.user_id)
        if connection is None:
            return "Project disconnected. This tool was not executed; local files are unavailable."
        try:
            with anyio.fail_after(self.timeout_seconds):
                result = await connection.session.call_tool(name, arguments)
            return result.model_dump_json()
        except (McpError, anyio.BrokenResourceError, anyio.ClosedResourceError, anyio.EndOfStream):
            self.registry.remove(self.connection_id, connection)
            return "Project disconnected during this tool call. Local files are unavailable."
