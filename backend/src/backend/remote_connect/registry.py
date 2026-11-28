from datetime import UTC, datetime

from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo


class ConnectionRegistry:
    def __init__(self) -> None:
        self._connections: dict[str, RemoteConnection] = {}
        self._connecting: set[str] = set()

    def reserve(self, connection_id: str) -> bool:
        if connection_id in self._connecting or connection_id in self._connections:
            return False
        self._connecting.add(connection_id)
        return True

    def release(self, connection_id: str) -> None:
        self._connecting.discard(connection_id)

    def add(self, connection: RemoteConnection) -> None:
        self._connections[connection.info.id] = connection

    def remove(self, connection_id: str, expected: RemoteConnection | None = None) -> None:
        if expected is not None and self._connections.get(connection_id) is not expected:
            return
        self._connections.pop(connection_id, None)

    def connections_for_device(self, device_id: str) -> list[RemoteConnection]:
        return [connection for connection in self._connections.values() if connection.device_id == device_id]

    def list_for(self, user_id: str) -> list[ConnectionInfo]:
        return [connection.info for connection in self._connections.values() if self.get_for(connection.info.id, user_id) is not None]

    def get_for(self, connection_id: str, user_id: str) -> RemoteConnection | None:
        connection = self._connections.get(connection_id)
        if connection is None or connection.user_id != user_id:
            return None
        if connection.expires_at is not None and connection.expires_at <= datetime.now(UTC):
            return None
        return connection
