import logging
from collections.abc import Callable
from typing import Any

import anyio

from backend.core.settings.watchdog import WatchdogSettings
from backend.schemas.watchdog import CodeCandidate
from backend.watchdog.events import clear_hint_event, tutor_hint_event
from backend.watchdog.publisher import HintPublisher
from backend.watchdog.reviewer import WatchdogReviewer
from backend.watchdog.scheduler import ReviewScheduler
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore

logger = logging.getLogger(__name__)


class ReviewPipeline:
    def __init__(
        self,
        store: WatchdogStore,
        project_settings: WatchdogSettingsStore,
        reviewer: WatchdogReviewer,
        publisher: HintPublisher,
        scheduler: ReviewScheduler,
        settings: WatchdogSettings,
        is_current: Callable[[CodeCandidate], bool],
    ) -> None:
        self.store = store
        self.project_settings = project_settings
        self.reviewer = reviewer
        self.publisher = publisher
        self.scheduler = scheduler
        self.settings = settings
        self.is_current = is_current

    async def run(self, candidate: CodeCandidate, user_id: str) -> None:
        project = await anyio.to_thread.run_sync(
            self.project_settings.settings, candidate.project_id, user_id
        )
        if not project.enabled or not self.is_current(candidate):
            return
        generation = await anyio.to_thread.run_sync(
            self.store.review_generation, candidate, user_id, True
        )
        if generation is None:
            return
        existing = await anyio.to_thread.run_sync(
            self.store.active_hints_for_path, candidate.project_id, candidate.path
        )
        cooldown = (
            project.cooldown_seconds
            if not existing
            else self.settings.watchdog_recheck_cooldown_seconds
        )
        if not self.scheduler.reserve(candidate, user_id, cooldown):
            return

        try:
            with anyio.fail_after(self.settings.watchdog_timeout_seconds):
                suspicion = await self.reviewer.triage(candidate, project)
        except Exception:
            logger.warning(
                "Watchdog triage unavailable project=%s path=%s",
                candidate.project_id,
                candidate.path,
            )
            return
        if not self.is_current(candidate):
            return
        current_generation = await anyio.to_thread.run_sync(
            self.store.review_generation, candidate, user_id, True
        )
        if current_generation != generation:
            return

        existing = await anyio.to_thread.run_sync(
            self.store.active_hints_for_path, candidate.project_id, candidate.path
        )
        finding = existing[0] if existing else None
        if suspicion is None and finding is None:
            return
        try:
            with anyio.fail_after(self.settings.watchdog_timeout_seconds):
                verification = await self.reviewer.verify(
                    candidate, user_id, finding, suspicion
                )
        except Exception:
            logger.warning(
                "Watchdog verification unavailable project=%s path=%s",
                candidate.project_id,
                candidate.path,
            )
            return
        if not self.is_current(candidate):
            return
        if verification.status == "bug" and verification.message:
            hint = await anyio.to_thread.run_sync(
                self.store.upsert_hint,
                candidate,
                user_id,
                verification.message,
                generation,
            )
            if hint is not None:
                await self._publish(
                    candidate, user_id, tutor_hint_event(candidate.project_id, hint)
                )
            return
        if verification.status == "resolved" and finding is not None:
            cleared = await anyio.to_thread.run_sync(
                self.store.clear_hint, candidate, user_id, generation
            )
            if cleared is not None:
                await self._publish(
                    candidate, user_id, clear_hint_event(candidate.project_id, cleared)
                )

    async def _publish(
        self, candidate: CodeCandidate, user_id: str, event: dict[str, Any]
    ) -> None:
        project = await anyio.to_thread.run_sync(
            self.project_settings.settings, candidate.project_id, user_id
        )
        if not project.enabled or not self.is_current(candidate):
            return
        await self.publisher.publish(candidate.project_id, user_id, event)
