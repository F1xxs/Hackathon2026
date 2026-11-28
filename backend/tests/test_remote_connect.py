import asyncio
import hashlib
import json
import socket
import tempfile
import unittest
from contextlib import suppress
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from cli.main import run
from backend.main import create_app
from backend.core.config import Settings


class RemoteConnectTests(unittest.IsolatedAsyncioTestCase):
    @pytest.fixture(autouse=True)
    def configure(self, settings: Settings) -> None:
        self.settings = settings

    def decode_result(self, result: CallToolResult) -> dict[str, Any]:
        self.assertFalse(result.isError)
        content = result.content[0]
        assert isinstance(content, TextContent)
        return json.loads(content.text)

    async def asyncSetUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / "example.py").write_text("print('local context')\n")
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen()
        self.listener.setblocking(False)
        self.addCleanup(self.listener.close)
        self.base = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        self.app = create_app(self.settings)
        self.server = uvicorn.Server(uvicorn.Config(self.app, log_level="error", lifespan="on"))
        self.server_task = asyncio.create_task(self.server.serve(sockets=[self.listener]))
        self.addAsyncCleanup(self.stop_server)
        async with asyncio.timeout(5):
            while not self.server.started:
                await asyncio.sleep(0.01)
        self.http = httpx.AsyncClient(base_url=self.base, headers={"Origin": "http://testserver"})
        self.addAsyncCleanup(self.http.aclose)
        self.other_token = await self.login("other@example.edu")
        self.token = await self.login("student@example.edu")
        self.http.headers["Authorization"] = f"Bearer {self.token}"

    async def login(self, email: str) -> str:
        credentials = {"email": email, "password": "correct-password-123"}
        response = await self.http.post(
            "/api/auth/register", json={**credentials, "display_name": "Test User"}
        )
        self.assertEqual(response.status_code, 201, response.text)
        response = await self.http.post("/api/auth/login", json=credentials)
        self.assertEqual(response.status_code, 200, response.text)
        self.csrf_token = response.json()["session"]["csrf_token"]
        token = self.http.cookies["session"]
        self.http.cookies.clear()
        return token

    async def stop_server(self) -> None:
        self.server.should_exit = True
        await asyncio.wait_for(self.server_task, timeout=5)

    async def start_cli(self, token: str | None = None, directory: Path | None = None) -> tuple[asyncio.Task, str]:
        token = token or self.token
        task = asyncio.create_task(run(directory or self.root, self.base, token))

        async def stop_cli() -> None:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        self.addAsyncCleanup(stop_cli)
        async with asyncio.timeout(5):
            while True:
                if task.done():
                    await task
                    self.fail("CLI disconnected before registering")
                response = await self.http.get(
                    "/api/remote-connect/connections",
                    headers={"Authorization": f"Bearer {token}"},
                )
                if response.json():
                    return task, response.json()[0]["id"]
                await asyncio.sleep(0.01)

    async def test_mcp_round_trip_and_directory_confinement(self) -> None:
        _, connection_id = await self.start_cli()
        url = f"{self.base}/api/remote-connect/mcp/?connection_id={connection_id}"
        async with (
            httpx.AsyncClient(headers={"Authorization": f"Bearer {self.token}"}) as http,
            streamable_http_client(url, http_client=http) as (
                read,
                write,
                _,
            ),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            tools = await session.list_tools()
            self.assertEqual(
                {tool.name for tool in tools.tools},
                {"read_file", "list_directory", "search_files"},
            )
            self.assertTrue(all(tool.annotations is not None and tool.annotations.readOnlyHint for tool in tools.tools))
            read_result = await session.call_tool("read_file", {"path": "example.py"})
            self.assertFalse(read_result.isError)
            self.assertEqual(
                self.decode_result(read_result)["content"],
                "print('local context')\n",
            )
            listing = await session.call_tool("list_directory", {})
            self.assertEqual(
                self.decode_result(listing)["entries"],
                [{"name": "example.py", "type": "file"}],
            )
            search = await session.call_tool("search_files", {"query": "local context"})
            self.assertEqual(self.decode_result(search)["matches"][0]["line"], 1)
            for path in ("../secret", "/etc/passwd"):
                blocked = await session.call_tool("read_file", {"path": path})
                self.assertTrue(blocked.isError)
            unknown = await session.call_tool("write_file", {"path": "example.py", "content": "overwritten"})
            self.assertTrue(unknown.isError)
        self.assertEqual((self.root / "example.py").read_text(), "print('local context')\n")

    async def test_authentication_and_connection_ownership(self) -> None:
        _, connection_id = await self.start_cli()
        unauthorized = await self.http.get(
            "/api/remote-connect/connections",
            headers={"Authorization": "Bearer invalid"},
        )
        self.assertEqual(unauthorized.status_code, 401)
        other_headers = {"Authorization": f"Bearer {self.other_token}"}
        others = await self.http.get("/api/remote-connect/connections", headers=other_headers)
        self.assertEqual(others.json(), [])
        endpoint = f"/api/remote-connect/mcp/?connection_id={connection_id}"
        for headers, expected_status in (
            (other_headers, 404),
            ({"Authorization": "Bearer invalid"}, 401),
        ):
            response = await self.http.post(
                endpoint,
                headers=headers,
                json={"jsonrpc": "2.0", "method": "tools/list", "id": 1},
            )
            self.assertEqual(response.status_code, expected_status)
        with self.assertRaises(InvalidStatus):
            async with connect(
                self.base.replace("http:", "ws:") + "/api/remote-connect/connect",
                additional_headers={"Authorization": "Bearer invalid"},
            ):
                self.fail("Invalid credentials were accepted")

    async def test_disconnect_removes_connection(self) -> None:
        task, connection_id = await self.start_cli()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        async with asyncio.timeout(5):
            while (await self.http.get("/api/remote-connect/connections")).json():
                await asyncio.sleep(0.01)
        response = await self.http.post(f"/api/remote-connect/mcp/?connection_id={connection_id}", json={})
        self.assertEqual(response.status_code, 404)

    async def test_simultaneous_users_read_their_own_directory(self) -> None:
        other_root = self.root / "other"
        other_root.mkdir()
        (other_root / "example.py").write_text("other user's context")
        _, first_id = await self.start_cli()
        _, second_id = await self.start_cli(self.other_token, other_root)

        async def read_context(token: str, connection_id: str) -> str:
            url = f"{self.base}/api/remote-connect/mcp/?connection_id={connection_id}"
            async with (
                httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"}) as http,
                streamable_http_client(url, http_client=http) as (
                    read,
                    write,
                    _,
                ),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                result = await session.call_tool("read_file", {"path": "example.py"})
                return self.decode_result(result)["content"]

        first, second = await asyncio.gather(
            read_context(self.token, first_id),
            read_context(self.other_token, second_id),
        )
        self.assertEqual(first, "print('local context')\n")
        self.assertEqual(second, "other user's context")

    async def test_logout_revokes_mcp_and_cli_access(self) -> None:
        _, connection_id = await self.start_cli()
        self.http.cookies.set("session", self.token)
        response = await self.http.post(
            "/api/auth/logout",
            headers={"X-CSRF-Token": self.csrf_token},
        )
        self.assertEqual(response.status_code, 204, response.text)
        await self.assert_session_rejected(connection_id)

    async def test_expired_session_is_rejected(self) -> None:
        _, connection_id = await self.start_cli()
        with self.app.state.knowledge.database.connection() as conn:
            conn.execute(
                "UPDATE app_sessions SET expires_at=now()-interval '1 second' WHERE token_hash=%s",
                (hashlib.sha256(self.token.encode()).hexdigest(),),
            )
        await self.assert_session_rejected(connection_id)

    async def test_mock_tokens_and_service_keys_are_rejected(self) -> None:
        for token in ("dev-token", "other-dev-token", "a" * 32, "b" * 32):
            response = await self.http.get(
                "/api/remote-connect/connections", headers={"Authorization": f"Bearer {token}"}
            )
            self.assertEqual(response.status_code, 401)

    async def assert_session_rejected(self, connection_id: str) -> None:
        response = await self.http.get("/api/remote-connect/connections")
        self.assertEqual(response.status_code, 401)
        response = await self.http.post(
            f"/api/remote-connect/mcp/?connection_id={connection_id}", json={}
        )
        self.assertEqual(response.status_code, 401)
        with self.assertRaises(InvalidStatus):
            async with connect(
                self.base.replace("http:", "ws:") + "/api/remote-connect/connect",
                additional_headers={"Authorization": f"Bearer {self.token}"},
            ):
                self.fail("Revoked or expired session was accepted")
