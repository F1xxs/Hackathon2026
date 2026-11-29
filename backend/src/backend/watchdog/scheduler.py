import asyncio
import contextlib
import logging
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable

from backend.core.settings.watchdog import WatchdogSettings
from backend.schemas.watchdog import CodeCandidate
from backend.watchdog.limits import (
    MAX_CONCURRENT_REVIEWS_PER_FILE,
    MAX_TRACKED_CANDIDATE_PATHS,
)

logger = logging.getLogger(__name__)


class ReviewScheduler:
    def __init__(self, settings: WatchdogSettings) -> None:
        self.settings = settings
        self.queue: asyncio.Queue[tuple[CodeCandidate, str]] = asyncio.Queue(
            maxsize=settings.watchdog_max_pending
        )
        self._review: Callable[[CodeCandidate, str], Awaitable[None]] | None = None
        self._workers: list[asyncio.Task[None]] = []
        self._deferred: dict[tuple[str, str], asyncio.Task[None]] = {}
        self._latest_candidates: OrderedDict[tuple[str, str], CodeCandidate] = (
            OrderedDict()
        )
        self._last_review: dict[tuple[str, str], float] = {}
        self._project_semaphores: dict[str, asyncio.Semaphore] = {}
        self._file_semaphores: dict[tuple[str, str], asyncio.Semaphore] = {}

    async def start(
        self, review: Callable[[CodeCandidate, str], Awaitable[None]]
    ) -> None:
        if self._workers:
            return
        self._review = review
        self._workers = [
            asyncio.create_task(self._worker(), name=f"watchdog-worker-{index}")
            for index in range(self.settings.watchdog_workers)
        ]

    async def stop(self) -> None:
        for task in [*self._workers, *self._deferred.values()]:
            task.cancel()
        for task in [*self._workers, *self._deferred.values()]:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._workers.clear()
        self._deferred.clear()

    async def reset_project(self, project_id: str) -> None:
        for key in [key for key in self._latest_candidates if key[0] == project_id]:
            self._latest_candidates.pop(key, None)
        for key in [key for key in self._last_review if key[0] == project_id]:
            self._last_review.pop(key, None)
        for key, task in list(self._deferred.items()):
            if key[0] != project_id:
                continue
            task.cancel()
            self._deferred.pop(key, None)
            with contextlib.suppress(asyncio.CancelledError):
                await task

    def invalidate_path(self, key: tuple[str, str]) -> None:
        self._latest_candidates.pop(key, None)

    def submit(self, candidate: CodeCandidate, user_id: str) -> bool:
        key = (candidate.project_id, candidate.path)
        self._latest_candidates[key] = candidate
        self._latest_candidates.move_to_end(key)
        while len(self._latest_candidates) > MAX_TRACKED_CANDIDATE_PATHS:
            self._latest_candidates.popitem(last=False)
        return self._enqueue(candidate, user_id)

    def reserve(self, candidate: CodeCandidate, user_id: str, cooldown: float) -> bool:
        key = (candidate.project_id, candidate.path)
        now = time.monotonic()
        last = self._last_review.get(key)
        if last is not None and now - last < cooldown:
            self._defer(candidate, user_id, cooldown - (now - last))
            return False
        self._last_review[key] = now
        return True

    def _enqueue(self, candidate: CodeCandidate, user_id: str) -> bool:
        try:
            self.queue.put_nowait((candidate, user_id))
            return True
        except asyncio.QueueFull:
            logger.warning(
                "Watchdog candidate queue full project=%s", candidate.project_id
            )
            return False

    async def _worker(self) -> None:
        while True:
            candidate, user_id = await self.queue.get()
            try:
                await self._run(candidate, user_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception(
                    "Watchdog review failed project=%s path=%s",
                    candidate.project_id,
                    candidate.path,
                )
            finally:
                self.queue.task_done()

    async def _run(self, candidate: CodeCandidate, user_id: str) -> None:
        project_semaphore = self._project_semaphores.setdefault(
            candidate.project_id,
            asyncio.Semaphore(self.settings.watchdog_max_concurrent_per_project),
        )
        file_semaphore = self._file_semaphores.setdefault(
            (candidate.project_id, candidate.path),
            asyncio.Semaphore(MAX_CONCURRENT_REVIEWS_PER_FILE),
        )
        async with project_semaphore, file_semaphore:
            assert self._review is not None
            await self._review(candidate, user_id)

    def _defer(self, candidate: CodeCandidate, user_id: str, delay: float) -> None:
        key = (candidate.project_id, candidate.path)
        previous = self._deferred.pop(key, None)
        if previous is not None:
            previous.cancel()

        async def retry() -> None:
            try:
                await asyncio.sleep(max(0, delay))
                latest = self._latest_candidates.get(key)
                if latest is None:
                    return
                self._enqueue(latest, user_id)
            finally:
                if self._deferred.get(key) is asyncio.current_task():
                    self._deferred.pop(key, None)

        self._deferred[key] = asyncio.create_task(
            retry(), name=f"watchdog-defer-{key[1]}"
        )
