import argparse
import asyncio
import json
import os
import sys
from getpass import getpass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import httpx

from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

from cli.filesystem import ReadOnlyFilesystem
from cli.server import create_server
from cli.transport import websocket_transport
from cli.auth import login


def websocket_url(backend: str) -> str:
    url = urlsplit(backend)
    if (
        url.scheme not in {"http", "https"}
        or not url.hostname
        or url.username
        or url.password
        or url.query
        or url.fragment
    ):
        raise ValueError("Backend must be an http(s) base URL without credentials, query, or fragment")
    if url.scheme == "http" and url.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use HTTPS for a remote backend")
    scheme = "wss" if url.scheme == "https" else "ws"
    return urlunsplit(
        (
            scheme,
            url.netloc,
            url.path.rstrip("/") + "/api/remote-connect/connect",
            "",
            "",
        )
    )


async def run(directory: Path, backend: str, token: str) -> None:
    url = websocket_url(backend)
    filesystem = ReadOnlyFilesystem(directory)
    try:
        server = create_server(filesystem)
        async with connect(
            url,
            additional_headers={"Authorization": f"Bearer {token}"},
            max_size=1024 * 1024,
        ) as websocket:
            await websocket.send(json.dumps({"name": filesystem.root.name or "project"}))
            welcome = json.loads(await asyncio.wait_for(websocket.recv(), timeout=10))
            if welcome.get("type") != "connected":
                raise ValueError("Backend did not accept the connection")
            print(f"Connection: {welcome['connection_id']}", flush=True)
            print(f"Read-only directory: {filesystem.root}", flush=True)
            print(
                f"MCP URL: {backend.rstrip('/')}/api/remote-connect/mcp/?connection_id={welcome['connection_id']}",
                flush=True,
            )
            print("Keep this process running. Press Ctrl+C to disconnect.", flush=True)
            async with websocket_transport(websocket) as (read, write):
                await server.run(read, write, server.create_initialization_options())
    finally:
        filesystem.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect a local directory as a read-only MCP filesystem")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--backend", default="http://127.0.0.1:8000")
    parser.add_argument("--email", help="Account email; prompted when no session token is supplied")
    parser.add_argument("--origin", help="Allowed website origin for login, if different from the backend origin")
    arguments = parser.parse_args()
    token = os.environ.get("REMOTE_CONNECT_TOKEN")
    try:
        websocket_url(arguments.backend)
        if not arguments.directory.is_dir():
            parser.error("Directory must exist")
        if not token:
            email = arguments.email or input("Email: ").strip()
            token = asyncio.run(login(arguments.backend, email, getpass("Password: "), arguments.origin))
        asyncio.run(run(arguments.directory, arguments.backend, token))
    except KeyboardInterrupt:
        print("Disconnected.")
    except (
        OSError,
        ValueError,
        TimeoutError,
        WebSocketException,
        ExceptionGroup,
        httpx.HTTPError,
    ) as error:
        print(f"Connection failed: {error}", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
