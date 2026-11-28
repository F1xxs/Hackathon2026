from typing import Any

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from fastapi import HTTPException
from mcp.server.lowlevel import Server
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.shared.exceptions import McpError
from mcp.types import CallToolResult, TextContent, Tool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import Receive, Scope, Send

from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.auth import authenticate
from backend.remote_connect.registry import ConnectionRegistry


class MCPGateway:
    def __init__(self, registry: ConnectionRegistry) -> None:
        self.registry = registry
        self.server = Server("remote-connect-gateway")
        self.manager = StreamableHTTPSessionManager(self.server, stateless=True, json_response=True)
        self.server.list_tools()(self.list_tools)
        self.server.call_tool(validate_input=False)(self.call_tool)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        request = Request(scope)
        try:
            user_id = await authenticate(request)
        except HTTPException as error:
            await JSONResponse(
                {"detail": error.detail},
                status_code=error.status_code,
                headers=error.headers,
            )(scope, receive, send)
            return
        connection_id = request.query_params.get("connection_id", "")
        connection = self.registry.get_for(connection_id, user_id)
        if connection is None:
            await JSONResponse({"detail": "Connection not found"}, status_code=404)(scope, receive, send)
            return
        scope.setdefault("state", {})["remote_connection"] = connection
        await self.manager.handle_request(scope, receive, send)

    async def list_tools(self) -> list[Tool]:
        connection = self._connection()
        result = await connection.session.list_tools()
        return result.tools

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        connection = self._connection()
        try:
            return await connection.session.call_tool(name, arguments)
        except (
            McpError,
            BrokenResourceError,
            ClosedResourceError,
            EndOfStream,
            TimeoutError,
        ):
            return CallToolResult(
                isError=True,
                content=[
                    TextContent(
                        type="text",
                        text="Local tool unavailable or request timed out. Check the CLI connection.",
                    )
                ],
            )

    def _connection(self) -> RemoteConnection:
        request = self.server.request_context.request
        if not isinstance(request, Request):
            raise RuntimeError("MCP gateway requires an authenticated HTTP request")
        return request.state.remote_connection
