import asyncio
import hashlib
import json
import socket
import tempfile
import unittest
from contextlib import suppress
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

from backend.core.config import Settings
from backend.main import create_app
from cli.main import run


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
        self.server = uvicorn.Server(
            uvicorn.Config(self.app, log_level="error", lifespan="on")
        )
        self.server_task = asyncio.create_task(
            self.server.serve(sockets=[self.listener])
        )
        self.addAsyncCleanup(self.stop_server)
        async with asyncio.timeout(5):
            while not self.server.started:
                await asyncio.sleep(0.01)
        self.http = httpx.AsyncClient(
            base_url=self.base, headers={"Origin": "http://testserver"}
        )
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
        self.user_id = response.json()["user"]["id"]
        token = self.http.cookies["session"]
        self.http.cookies.clear()
        return token

    async def stop_server(self) -> None:
        self.server.should_exit = True
        await asyncio.wait_for(self.server_task, timeout=5)

    async def start_cli(
        self,
        token: str | None = None,
        directory: Path | None = None,
        project_id: str | None = None,
    ) -> tuple[asyncio.Task, str]:
        token = token or self.token
        task = asyncio.create_task(
            run(directory or self.root, self.base, token, project_id)
        )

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
                rows = [
                    row
                    for row in response.json()
                    if project_id is None or row["id"] == project_id
                ]
                if rows:
                    return task, rows[0]["id"]
                await asyncio.sleep(0.01)

    async def set_watchdog(self, project_id: str, enabled: bool) -> None:
        self.http.cookies.set("session", self.token)
        try:
            response = await self.http.patch(
                f"/api/remote-connect/projects/{project_id}/watchdog",
                headers={"X-CSRF-Token": self.csrf_token},
                json={"enabled": enabled},
            )
        finally:
            self.http.cookies.delete("session")
        self.assertEqual(response.status_code, 200, response.text)

    async def test_watchdog_toggle_starts_stops_and_survives_reconnect(
        self,
    ) -> None:
        starts: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        stops: asyncio.Queue[None] = asyncio.Queue()
        revision_objects = []

        def watcher(
            filesystem, send, project_id, session_id, *timings, revisions=None
        ):
            seen_revisions = revisions

            async def run_watcher():
                starts.put_nowait((project_id, session_id))
                revision_objects.append(seen_revisions)
                try:
                    await asyncio.Event().wait()
                finally:
                    stops.put_nowait(None)

            return SimpleNamespace(run=run_watcher)

        project_id = str(uuid4())
        with patch("cli.connection.ProjectWatcher", side_effect=watcher):
            task, first_id = await self.start_cli(project_id=project_id)
            await self.set_watchdog(project_id, True)
            first_project, first_session = await asyncio.wait_for(
                starts.get(), timeout=2
            )
            remote = self.app.state.connections.get_for(project_id, self.user_id)
            self.assertIsNotNone(remote)
            self.assertEqual(remote.session_id, first_session)
            self.assertNotEqual(first_project, first_session)
            await self.set_watchdog(project_id, False)
            await asyncio.wait_for(stops.get(), timeout=2)
            await self.set_watchdog(project_id, True)
            second_project, second_session = await asyncio.wait_for(
                starts.get(), timeout=2
            )
            self.assertEqual(first_project, second_project)
            self.assertEqual(first_session, second_session)
            self.assertIs(revision_objects[0], revision_objects[1])
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            async with asyncio.timeout(5):
                while (
                    self.app.state.connections.get_for(project_id, self.user_id)
                    is not None
                ):
                    await asyncio.sleep(0.01)
            _, reconnected_id = await self.start_cli(project_id=project_id)
            reconnected_project, reconnected_session = await asyncio.wait_for(
                starts.get(), timeout=2
            )
            self.assertEqual(first_id, reconnected_id)
            self.assertEqual(first_project, reconnected_project)
            self.assertNotEqual(first_session, reconnected_session)
            remote = self.app.state.connections.get_for(project_id, self.user_id)
            self.assertEqual(remote.session_id, reconnected_session)
            tools = await remote.session.list_tools()
            self.assertEqual(
                {tool.name for tool in tools.tools},
                {"read_file", "list_directory", "search_files"},
            )

    async def test_mcp_round_trip_and_directory_confinement(self) -> None:
        _, connection_id = await self.start_cli()
        url = f"{self.base}/api/remote-connect/mcp/?connection_id={connection_id}"
        async with (
            httpx.AsyncClient(
                headers={"Authorization": f"Bearer {self.token}"}
            ) as http,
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
            self.assertTrue(
                all(
                    tool.annotations is not None and tool.annotations.readOnlyHint
                    for tool in tools.tools
                )
            )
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
            unknown = await session.call_tool(
                "write_file", {"path": "example.py", "content": "overwritten"}
            )
            self.assertTrue(unknown.isError)
        self.assertEqual(
            (self.root / "example.py").read_text(), "print('local context')\n"
        )

    async def test_authentication_and_connection_ownership(self) -> None:
        _, connection_id = await self.start_cli()
        unauthorized = await self.http.get(
            "/api/remote-connect/connections",
            headers={"Authorization": "Bearer invalid"},
        )
        self.assertEqual(unauthorized.status_code, 401)
        other_headers = {"Authorization": f"Bearer {self.other_token}"}
        others = await self.http.get(
            "/api/remote-connect/connections", headers=other_headers
        )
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
        response = await self.http.post(
            f"/api/remote-connect/mcp/?connection_id={connection_id}", json={}
        )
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
                "/api/remote-connect/connections",
                headers={"Authorization": f"Bearer {token}"},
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

    async def test_web_chat_reads_project_through_llm_tools(self) -> None:
        from pydantic import SecretStr

        from backend.services.chat_completion import ChatCompletion

        task, connection_id = await self.start_cli(project_id=str(uuid4()))
        with self.app.state.knowledge.database.connection() as conn:
            conn.execute(
                "UPDATE app_users SET role='teacher' WHERE email='other@example.edu'"
            )
        async with httpx.AsyncClient(
            base_url=self.base,
            cookies={"session": self.other_token},
            headers={
                "Origin": "http://testserver",
            },
        ) as teacher:
            session = await teacher.get("/api/auth/me")
            teacher.headers["X-CSRF-Token"] = session.json()["session"]["csrf_token"]
            subject = await teacher.post("/api/subjects", json={"name": "Programming"})
            self.assertEqual(subject.status_code, 201, subject.text)
            subject_id = subject.json()["id"]
            join_code = subject.json()["join_code"]
        completion: ChatCompletion = self.app.state.project_tutor.completion
        await completion.client.aclose()
        requests = []

        def respond(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            requests.append(payload)
            self.assertNotIn("response_format", payload)
            self.assertEqual(
                payload.get("tool_choice"), "auto" if payload.get("tools") else None
            )
            tools = {tool["function"]["name"] for tool in payload.get("tools", [])}
            context = json.loads(payload["messages"][1]["content"])
            connected = context["project_events"][-1]["status"] == "connected"
            self.assertEqual(
                tools,
                {"list_directory", "read_file", "search_files"} if connected else set(),
            )
            if payload["messages"][-1]["role"] == "user" and context["conversation"][
                -1
            ]["content"] in {"Explain example.py", "Read after reconnect"}:
                message = {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "read_1",
                            "type": "function",
                            "function": {
                                "name": "read_file",
                                "arguments": '{"path":"example.py"}',
                            },
                        }
                    ],
                }
            elif payload["messages"][-1]["role"] == "tool":
                tool_result = payload["messages"][-1]
                self.assertEqual(tool_result["role"], "tool")
                self.assertEqual(tool_result["tool_call_id"], "read_1")
                self.assertIn("print('local context')", tool_result["content"])
                message = {
                    "role": "assistant",
                    "content": "example.py prints local context.",
                }
            else:
                message = {
                    "role": "assistant",
                    "content": json.dumps(
                        {
                            "content": "ok",
                            "questions": [],
                            "teacher_question_ids": [],
                        }
                    ),
                }
            return httpx.Response(
                200, json={"choices": [{"message": message, "finish_reason": "stop"}]}
            )

        completion.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        completion.settings.llm_model = "test-model"
        completion.settings.llm_api_key = SecretStr("test-key")
        async with httpx.AsyncClient(
            base_url=self.base,
            cookies={"session": self.token},
            headers={
                "Origin": "http://testserver",
                "X-CSRF-Token": self.csrf_token,
            },
        ) as browser:
            joined = await browser.post(
                "/api/subjects/join", json={"code": join_code.lower()}
            )
            self.assertEqual(joined.status_code, 201, joined.text)
            self.assertEqual(joined.json()["id"], subject_id)
            projects = await browser.get("/api/remote-connect/projects")
            self.assertEqual([item["id"] for item in projects.json()], [connection_id])
            invalid = await browser.post(
                f"/api/subjects/{subject_id}/chats", json={"connection_id": "missing"}
            )
            self.assertEqual(invalid.status_code, 404)
            created = await browser.post(
                f"/api/subjects/{subject_id}/chats",
                json={"connection_id": connection_id},
            )
            self.assertEqual(created.status_code, 201, created.text)
            self.assertEqual(created.json()["connection_id"], connection_id)
            chat_id = created.json()["id"]
            endpoint = f"/api/chats/{chat_id}/messages"
            body = {"content": "Explain example.py", "client_message_id": "web1"}
            response = await browser.post(endpoint, json=body)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(
                response.json()["assistant_message"]["content"],
                "example.py prints local context.",
            )
            replay = await browser.post(endpoint, json=body)
            self.assertEqual(replay.status_code, 200)
            self.assertEqual(len(requests), 2)
            messages = (await browser.get(endpoint)).json()["items"]
            self.assertEqual(len(messages), 2)
            self.assertNotIn("print('local context')", json.dumps(messages))
            for index in range(2):
                simple = await browser.post(
                    endpoint,
                    json={"content": "say ok", "client_message_id": f"ok{index}"},
                )
                self.assertEqual(simple.status_code, 201, simple.text)
                self.assertEqual(simple.json()["assistant_message"]["content"], "ok")
                events = json.loads(requests[-1]["messages"][1]["content"])[
                    "project_events"
                ]
                self.assertEqual([event["status"] for event in events], ["connected"])
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            for index in range(2):
                offline = await browser.post(
                    endpoint,
                    json={"content": "say ok", "client_message_id": f"offline{index}"},
                )
                self.assertEqual(offline.status_code, 201, offline.text)
                self.assertEqual(offline.json()["assistant_message"]["content"], "ok")
                events = json.loads(requests[-1]["messages"][1]["content"])[
                    "project_events"
                ]
                self.assertEqual(
                    [event["status"] for event in events], ["connected", "disconnected"]
                )
            with self.app.state.knowledge.database.connection() as conn:
                events = conn.execute(
                    "SELECT project_events FROM chats WHERE id=%s", (chat_id,)
                ).fetchone()["project_events"]
                self.assertEqual(
                    [event["status"] for event in events], ["connected", "disconnected"]
                )
            projects = (await browser.get("/api/remote-connect/projects")).json()
            self.assertEqual(projects[0]["id"], connection_id)
            self.assertFalse(projects[0]["connected"])
            task, reconnected_id = await self.start_cli(project_id=connection_id)
            self.assertEqual(reconnected_id, connection_id)
            restored = await browser.post(
                endpoint,
                json={
                    "content": "Read after reconnect",
                    "client_message_id": "restored",
                },
            )
            self.assertEqual(restored.status_code, 201, restored.text)
            self.assertEqual(
                restored.json()["assistant_message"]["content"],
                "example.py prints local context.",
            )
            events = json.loads(requests[-1]["messages"][1]["content"])[
                "project_events"
            ]
            self.assertEqual(
                [event["status"] for event in events],
                ["connected", "disconnected", "connected"],
            )
            self.assertEqual(
                (await browser.get("/api/remote-connect/projects")).json()[0]["id"],
                connection_id,
            )

    async def test_device_token_connects_and_logout_revokes_live_access(self) -> None:
        from cli.connection import RemoteClient

        started = (
            await self.http.post(
                "/api/remote-connect/device/start", json={"name": "Test CLI"}
            )
        ).json()
        async with httpx.AsyncClient(
            base_url=self.base,
            cookies={"session": self.token},
            headers={
                "Origin": "http://testserver",
                "X-CSRF-Token": self.csrf_token,
            },
        ) as browser:
            approved = await browser.post(
                "/api/remote-connect/device/approve",
                json={"user_code": started["user_code"]},
            )
            self.assertEqual(approved.status_code, 204, approved.text)
        result = (
            await self.http.post(
                "/api/remote-connect/device/poll",
                json={"device_code": started["device_code"]},
            )
        ).json()
        token = result["token"]
        project_id = str(uuid4())
        client = RemoteClient(
            self.base,
            token,
            {"id": project_id, "name": "Demo", "directory": str(self.root)},
            "http://testserver",
        )
        task = asyncio.create_task(client.connect())

        async def cleanup() -> None:
            task.cancel()
            with suppress(asyncio.CancelledError, ValueError):
                await task

        self.addAsyncCleanup(cleanup)
        async with asyncio.timeout(5):
            while self.app.state.connections.get_for(project_id, self.user_id) is None:
                if task.done():
                    await task
                await asyncio.sleep(0.01)
        response = await self.http.post(
            "/api/remote-connect/device/logout",
            headers={"Authorization": "Bearer " + token},
        )
        self.assertEqual(response.status_code, 204, response.text)
        self.assertIsNone(self.app.state.connections.get_for(project_id, self.user_id))
        self.assertEqual(
            (
                await self.http.get(
                    "/api/remote-connect/connections",
                    headers={"Authorization": "Bearer " + token},
                )
            ).status_code,
            401,
        )
        with self.assertRaises(ValueError):
            await asyncio.wait_for(task, timeout=5)

    async def test_project_identity_cannot_be_claimed_by_another_account(self) -> None:
        task, project_id = await self.start_cli(project_id=str(uuid4()))
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        async with asyncio.timeout(5):
            while (
                self.app.state.connections.get_for(project_id, self.user_id) is not None
            ):
                await asyncio.sleep(0.01)
        async with connect(
            self.base.replace("http", "ws") + "/api/remote-connect/connect",
            additional_headers={
                "Authorization": "Bearer " + self.other_token,
            },
        ) as websocket:
            await websocket.send(
                json.dumps({"name": "Imposter", "project_id": project_id})
            )
            from websockets.exceptions import ConnectionClosed

            with self.assertRaises(ConnectionClosed):
                await websocket.recv()
        with self.app.state.knowledge.database.connection() as conn:
            owner = conn.execute(
                "SELECT user_id FROM remote_projects WHERE id=%s", (project_id,)
            ).fetchone()["user_id"]
            self.assertEqual(owner, self.user_id)

    async def test_cli_login_uses_existing_account_sessions(self) -> None:
        from cli.auth import login

        token = await login(
            self.base,
            "student@example.edu",
            "correct-password-123",
            "http://testserver",
        )
        response = await self.http.get(
            "/api/remote-connect/connections",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(response.status_code, 200)
        with self.assertRaisesRegex(ValueError, "Login failed"):
            await login(
                self.base, "student@example.edu", "wrong-password", "http://testserver"
            )
        with self.assertRaisesRegex(ValueError, "origin was rejected"):
            await login(
                self.base,
                "student@example.edu",
                "correct-password-123",
                "https://other.example",
            )
