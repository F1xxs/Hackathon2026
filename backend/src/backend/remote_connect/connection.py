from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime

from mcp import ClientSession
from mcp.types import Tool

from backend.remote_connect.models import ConnectionInfo


@dataclass
class RemoteConnection:
    info: ConnectionInfo
    user_id: str
    session: ClientSession
    tools: list[Tool] = field(default_factory=list)
    device_id: str | None = None
    expires_at: datetime | None = None
    disconnect: Callable[[], Awaitable[None]] | None = None
