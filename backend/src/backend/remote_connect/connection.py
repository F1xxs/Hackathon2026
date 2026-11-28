from dataclasses import dataclass

from mcp import ClientSession

from backend.remote_connect.models import ConnectionInfo


@dataclass
class RemoteConnection:
    info: ConnectionInfo
    user_id: str
    session: ClientSession
