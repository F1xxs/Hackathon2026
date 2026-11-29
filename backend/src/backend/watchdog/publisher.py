import logging
from typing import Any

from backend.remote_connect.registry import ConnectionRegistry
from backend.watchdog.hub import HintEventHub

logger = logging.getLogger(__name__)


class HintPublisher:
    def __init__(self, hub: HintEventHub, registry: ConnectionRegistry) -> None:
        self.hub = hub
        self.registry = registry

    async def publish(
        self, project_id: str, user_id: str, event: dict[str, Any]
    ) -> None:
        self.hub.publish(project_id, user_id, event)
        connection = self.registry.get_for(project_id, user_id)
        if connection is None or connection.send_event is None:
            return
        try:
            await connection.send_event(event)
        except Exception:
            logger.warning("Watchdog event delivery failed project=%s", project_id)
