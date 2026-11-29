import argparse
import asyncio
import os
import sys

import httpx
from websockets.exceptions import WebSocketException

from cli.connection import RemoteClient, run, websocket_url
from cli.device_login import DeviceLogin
from cli.state import LocalState


def positive_seconds(value: str) -> float:
    seconds = float(value)
    if seconds <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return seconds


async def execute(arguments: argparse.Namespace) -> None:
    backend = arguments.backend.rstrip("/")
    websocket_url(backend)
    state = LocalState()
    login = DeviceLogin(backend, state)
    if arguments.command == "logout":
        await login.logout()
        return
    token = os.environ.get("REMOTE_CONNECT_TOKEN")
    if token:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get(
                backend + "/api/remote-connect/device/me",
                headers={"Authorization": "Bearer " + token},
            )
            response.raise_for_status()
            credentials = {"token": token, "user_id": response.json()["user"]["id"]}
    else:
        credentials = await login.authenticate()
    if arguments.command == "projects":
        projects = state.projects(backend, credentials["user_id"])
        for project in projects:
            print(f"{project['name']}  {project['directory']}")
        if not projects:
            print("No saved projects. Run remote-connect /path/to/project first.")
        return
    project = state.project(
        backend, credentials["user_id"], arguments.directory, arguments.name
    )
    await RemoteClient(
        backend,
        credentials["token"],
        project,
        arguments.web_url,
        debounce_seconds=arguments.debounce_seconds,
        idle_seconds=arguments.idle_seconds,
    ).connect()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Connect a remembered local project as a read-only MCP filesystem"
    )
    commands = parser.add_subparsers(dest="command", required=True)
    connect = commands.add_parser(
        "connect", help="Connect a directory or saved project name"
    )
    connect.add_argument("directory", nargs="?", default=".")
    connect.add_argument("--name", help="Remember this project with a friendly name")
    connect.add_argument(
        "--web-url",
        default="http://localhost:5173",
        help="Website URL printed after connecting",
    )
    connect.add_argument(
        "--debounce-seconds",
        type=positive_seconds,
        default=3,
        help="Trailing file-event debounce (default: 3)",
    )
    connect.add_argument(
        "--idle-seconds",
        type=positive_seconds,
        default=25,
        help="Quiet period before review (default: 25)",
    )
    logout = commands.add_parser(
        "logout", help="Revoke this backend's saved CLI sign-in"
    )
    projects = commands.add_parser(
        "projects", help="List this account's remembered projects"
    )
    for command in (connect, logout, projects):
        command.add_argument("--backend", default="http://127.0.0.1:8000")
    arguments = sys.argv[1:]
    if not arguments or arguments[0] not in {
        "connect",
        "logout",
        "projects",
        "-h",
        "--help",
    }:
        arguments = ["connect", *arguments]
    try:
        asyncio.run(execute(parser.parse_args(arguments)))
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
