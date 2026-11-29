from collections import OrderedDict
from typing import Any

import anyio

from backend.core.settings.watchdog import WatchdogSettings
from backend.remote_connect.connection import RemoteConnection
from backend.schemas.watchdog import CodeCandidate, CodeChanged
from backend.watchdog.scheduler import ReviewScheduler
from backend.watchdog.store import WatchdogStore


class WatchdogCoordinator:
    def __init__(
        self,
        store: WatchdogStore,
        scheduler: ReviewScheduler,
        settings: WatchdogSettings,
    ) -> None:
        self.store = store
        self.scheduler = scheduler
        self.settings = settings
        self._latest: OrderedDict[tuple[str, str], tuple[str, int, str]] = OrderedDict()
        self._seen: OrderedDict[str, None] = OrderedDict()

    async def reset_project(self, project_id: str) -> None:
        for key in [key for key in self._latest if key[0] == project_id]:
            self._latest.pop(key, None)
        await self.scheduler.reset_project(project_id)
        await anyio.to_thread.run_sync(self.store.invalidate_project, project_id)

    async def handle_event(
        self, connection: RemoteConnection, user: dict, raw: dict[str, Any]
    ) -> bool:
        if not self.settings.watchdog_enabled:
            return False
        event_type = raw.get("type")
        if event_type == "code_changed":
            changed = CodeChanged.model_validate(raw)
            self._check_binding(connection, changed.project_id, changed.session_id)
            self._latest_for(
                changed.project_id,
                changed.path,
                changed.session_id,
                changed.revision,
                changed.content_hash,
            )
            generation = await anyio.to_thread.run_sync(
                self.store.accept_change, changed, user["id"]
            )
            return generation is not None
        if event_type != "code_candidate":
            raise ValueError("Unsupported bridge event")
        candidate = CodeCandidate.model_validate(raw)
        self._check_binding(connection, candidate.project_id, candidate.session_id)
        self._latest_for(
            candidate.project_id,
            candidate.path,
            candidate.session_id,
            candidate.revision,
            candidate.content_hash,
        )
        generation = await anyio.to_thread.run_sync(
            self.store.accept_change, candidate, user["id"]
        )
        if generation is None or not self.is_current(candidate):
            return False
        if candidate.event_id in self._seen:
            return True
        self._seen[candidate.event_id] = None
        while len(self._seen) > 4096:
            self._seen.popitem(last=False)
        return self.scheduler.submit(candidate, user["id"])

    @staticmethod
    def _check_binding(
        connection: RemoteConnection, project_id: str, session_id: str
    ) -> None:
        if project_id != connection.info.id or session_id != connection.session_id:
            raise ValueError(
                "Bridge event is not bound to this authenticated connection"
            )

    def _latest_for(
        self, project_id: str, path: str, session_id: str, revision: int, digest: str
    ) -> None:
        key = (project_id, path)
        current = self._latest.get(key)
        if current is not None and current[0] == session_id and revision < current[1]:
            return
        self._latest[key] = (session_id, revision, digest)
        self._latest.move_to_end(key)
        while len(self._latest) > self.settings.watchdog_max_paths:
            self._latest.popitem(last=False)
        if current is None or current[0] != session_id or current[2] != digest:
            self.scheduler.invalidate_path(key)

    def is_current(self, candidate: CodeCandidate) -> bool:
        return self._latest.get((candidate.project_id, candidate.path)) == (
            candidate.session_id,
            candidate.revision,
            candidate.content_hash,
        )
