import asyncio
from collections.abc import Callable
from contextlib import suppress

from cli.watcher import ProjectWatcher


class ProjectWatchController:
    def __init__(
        self,
        watcher_factory: Callable[[], ProjectWatcher],
        *,
        enabled: bool,
    ) -> None:
        self._watcher_factory = watcher_factory
        self._enabled = enabled
        self._changed = asyncio.Event()
        self._watcher_task: asyncio.Task[None] | None = None

    def set_enabled(self, enabled: bool) -> None:
        if enabled == self._enabled:
            return
        self._enabled = enabled
        self._changed.set()

    async def run(self) -> None:
        try:
            while True:
                await self._apply_state()
                changed = asyncio.create_task(self._changed.wait())
                tasks = {changed}
                if self._watcher_task is not None:
                    tasks.add(self._watcher_task)
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if changed in done:
                    self._changed.clear()
                if self._watcher_task in done:
                    completed = self._watcher_task
                    self._watcher_task = None
                    await completed
                    raise RuntimeError("Project watcher stopped unexpectedly")
                changed.cancel()
                with suppress(asyncio.CancelledError):
                    await changed
        finally:
            await self._stop_watcher()

    async def _apply_state(self) -> None:
        if self._enabled and self._watcher_task is None:
            print("Watch: enabled by project settings.", flush=True)
            self._watcher_task = asyncio.create_task(self._watcher_factory().run())
            return
        if not self._enabled and self._watcher_task is not None:
            await self._stop_watcher()
            print("Watch: disabled by project settings.", flush=True)

    async def _stop_watcher(self) -> None:
        task = self._watcher_task
        self._watcher_task = None
        if task is None:
            return
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
