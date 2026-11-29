import asyncio
import json
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import anyio
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus, WebSocketException

from cli.filesystem import ReadOnlyFilesystem
from cli.server import create_server
from cli.terminal_hints import display_hint
from cli.transport import websocket_transport
from cli.watcher import ProjectWatcher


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


async def run(
    directory: Path,
    backend: str,
    token: str,
    project_id: str | None = None,
    name: str | None = None,
    web_url: str | None = None,
    *,
    watch: bool = False,
    debounce_seconds: float = 3,
    idle_seconds: float = 25,
) -> None:
    url = websocket_url(backend)
    filesystem = ReadOnlyFilesystem(directory)
    try:
        server = create_server(filesystem)
        async with connect(
            url,
            additional_headers={"Authorization": f"Bearer {token}"},
            max_size=1024 * 1024,
        ) as websocket:
            registration = {"name": name or filesystem.root.name or "project"}
            if project_id:
                registration["project_id"] = project_id
            await websocket.send(json.dumps(registration))
            welcome = json.loads(await asyncio.wait_for(websocket.recv(), timeout=10))
            if welcome.get("type") != "connected":
                raise ValueError("Backend did not accept the connection")
            connection_id = str(welcome["connection_id"])
            session_id = welcome.get("session_id")
            if watch and (not isinstance(session_id, str) or not session_id):
                raise ValueError("Saved-file review requires a backend that supplies a connection session ID")
            print(f"Project: {name or filesystem.root.name}\nStatus: Connected", flush=True)
            print(f"Read-only directory: {filesystem.root}", flush=True)
            print(
                f"MCP URL: {backend.rstrip('/')}/api/remote-connect/mcp/?connection_id={connection_id}",
                flush=True,
            )
            if web_url:
                print(f"Open chat: {web_url}", flush=True)
            print("Keep this process running. Press Ctrl+C to disconnect.", flush=True)
            if watch:
                print(f"Watch: starting saved-file review ({debounce_seconds:g}s debounce, {idle_seconds:g}s idle).", flush=True)
            async with websocket_transport(websocket) as (read, write, events, send_event):
                closed = asyncio.Event()

                async def consume_events() -> None:
                    try:
                        async with events:
                            async for event in events:
                                await display_hint(event)
                    finally:
                        closed.set()

                async def watch_project() -> None:
                    assert isinstance(session_id, str)
                    watcher = ProjectWatcher(
                        filesystem,
                        send_event,
                        connection_id,
                        session_id,
                        debounce_seconds,
                        idle_seconds,
                    )
                    await watcher.run()

                async with anyio.create_task_group() as tasks:
                    tasks.start_soon(consume_events)
                    tasks.start_soon(server.run, read, write, server.create_initialization_options())
                    if watch:
                        tasks.start_soon(watch_project)
                    await closed.wait()
                    tasks.cancel_scope.cancel()
    finally:
        filesystem.close()


class RemoteClient:
    def __init__(
        self,
        backend: str,
        token: str,
        project: dict,
        web_url: str,
        *,
        watch: bool = False,
        debounce_seconds: float = 3,
        idle_seconds: float = 25,
    ) -> None:
        self.backend = backend
        self.token = token
        self.project = project
        self.web_url = web_url
        self.watch = watch
        self.debounce_seconds = debounce_seconds
        self.idle_seconds = idle_seconds

    async def connect(self) -> None:
        delay = 1
        while True:
            started = time.monotonic()
            try:
                await run(
                    Path(self.project["directory"]),
                    self.backend,
                    self.token,
                    self.project["id"],
                    self.project["name"],
                    self.web_url,
                    watch=self.watch,
                    debounce_seconds=self.debounce_seconds,
                    idle_seconds=self.idle_seconds,
                )
            except InvalidStatus as exc:
                if exc.response.status_code in {401, 403}:
                    raise ValueError("CLI sign-in expired or was revoked. Run remote-connect again to sign in.") from None
            except ConnectionClosed as exc:
                if exc.rcvd is not None and exc.rcvd.code == 1008:
                    raise ValueError("CLI access was revoked or this project belongs to another account. Run remote-connect again to sign in.") from None
            except (OSError, WebSocketException, anyio.EndOfStream, anyio.BrokenResourceError, anyio.ClosedResourceError):
                pass
            except ExceptionGroup as exc:
                _, unexpected = exc.split((OSError, WebSocketException, anyio.EndOfStream, anyio.BrokenResourceError, anyio.ClosedResourceError))
                if unexpected is not None:
                    raise
            if time.monotonic() - started > 30:
                delay = 1
            print(f"Status: Disconnected. Retrying in {delay}s. Press Ctrl+C to stop.", flush=True)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 15)
