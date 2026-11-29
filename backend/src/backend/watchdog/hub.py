import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any


logger = logging.getLogger(__name__)


class HintEventHub:
    def __init__(self, queue_size: int = 64) -> None:
        self.queue_size = queue_size
        self._subscribers: dict[tuple[str, str], set[asyncio.Queue[dict[str, Any]]]] = {}

    @asynccontextmanager
    async def subscribe(self, project_id: str, user_id: str) -> AsyncGenerator[asyncio.Queue[dict[str, Any]], None]:
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self.queue_size)
        key = (project_id, user_id)
        self._subscribers.setdefault(key, set()).add(queue)
        try:
            yield queue
        finally:
            subscribers = self._subscribers.get(key)
            if subscribers is not None:
                subscribers.discard(queue)
                if not subscribers:
                    self._subscribers.pop(key, None)

    def publish(self, project_id: str, user_id: str, event: dict[str, Any]) -> None:
        subscribers = tuple(self._subscribers.get((project_id, user_id), ()))
        logger.info(
            "Hint event published project=%s user=%s type=%s event_id=%s subscribers=%d",
            project_id,
            user_id,
            event.get("type"),
            event.get("event_id"),
            len(subscribers),
        )
        for queue in subscribers:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(event)
