from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb

from backend.core.helpers import now
from backend.remote_connect.registry import ConnectionRegistry


class ProjectContext:
    def __init__(self, registry: ConnectionRegistry) -> None:
        self.registry = registry

    def update(self, conn: Connection[DictRow], chat: dict, user_id: str) -> list[dict]:
        connection_id = chat["connection_id"]
        if not connection_id:
            return []
        connection = self.registry.get_for(connection_id, user_id)
        status = "connected" if connection else "disconnected"
        events = list(chat.get("project_events", []))
        if events and events[-1]["status"] == status and events[-1]["connection_id"] == connection_id:
            return events
        event = {
            "status": status,
            "connection_id": connection_id,
            "occurred_at": now().isoformat(),
        }
        if connection:
            event["project_name"] = connection.info.name
        events.append(event)
        conn.execute("UPDATE chats SET project_events=%s WHERE id=%s", (Jsonb(events), chat["id"]))
        chat["project_events"] = events
        return events
