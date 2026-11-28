from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo


class ConnectionRegistry:
    def __init__(self) -> None:
        self._connections: dict[str, RemoteConnection] = {}

    def add(self, connection: RemoteConnection) -> None:
        self._connections[connection.info.id] = connection

    def remove(self, connection_id: str) -> None:
        self._connections.pop(connection_id, None)

    def list_for(self, user_id: str) -> list[ConnectionInfo]:
        return [connection.info for connection in self._connections.values() if connection.user_id == user_id]

    def get_for(self, connection_id: str, user_id: str) -> RemoteConnection | None:
        connection = self._connections.get(connection_id)
        if connection is None or connection.user_id != user_id:
            return None
        return connection
