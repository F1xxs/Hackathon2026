import json
from typing import Any

import anyio
from mcp.server.lowlevel import Server
from mcp.types import CallToolResult, TextContent, Tool, ToolAnnotations

from cli.filesystem import ReadOnlyFilesystem
from cli.models import DirectoryArguments, ReadArguments, SearchArguments


def create_server(filesystem: ReadOnlyFilesystem) -> Server:
    server = Server("remote-connect-filesystem")
    definitions = {
        "list_directory": (
            DirectoryArguments,
            filesystem.list_directory,
            "List a directory inside the connected project. Symlinks are listed but cannot be followed.",
        ),
        "read_file": (
            ReadArguments,
            filesystem.read_file,
            "Read a UTF-8 text file inside the connected project (maximum 128 KiB).",
        ),
        "search_files": (
            SearchArguments,
            filesystem.search_files,
            "Search UTF-8 file contents for a literal, case-sensitive string. Results and scanning are bounded.",
        ),
    }

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        return [
            Tool(
                name=name,
                description=description,
                inputSchema=model.model_json_schema(),
                annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False),
            )
            for name, (model, _, description) in definitions.items()
        ]

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
        try:
            model, operation, _ = definitions[name]
            values = model.model_validate(arguments).model_dump()
            result = await anyio.to_thread.run_sync(lambda: operation(**values))
            return CallToolResult(content=[TextContent(type="text", text=json.dumps(result))])
        except (KeyError, OSError, ValueError):
            return CallToolResult(
                isError=True,
                content=[
                    TextContent(
                        type="text",
                        text="Cannot access this path or invalid arguments. Use a regular UTF-8 file or directory inside the selected root; symlinks are blocked and reads are limited to 128 KiB.",
                    )
                ],
            )

    return server
