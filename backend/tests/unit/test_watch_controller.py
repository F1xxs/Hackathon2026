import asyncio
from contextlib import suppress

import pytest

from cli.watch_controller import ProjectWatchController


@pytest.mark.anyio
async def test_watch_controller_follows_project_setting() -> None:
    starts: asyncio.Queue[int] = asyncio.Queue()
    stops: asyncio.Queue[int] = asyncio.Queue()
    runs = 0

    class FakeWatcher:
        async def run(self) -> None:
            nonlocal runs
            runs += 1
            current_run = runs
            starts.put_nowait(current_run)
            try:
                await asyncio.Event().wait()
            finally:
                stops.put_nowait(current_run)

    controller = ProjectWatchController(FakeWatcher, enabled=False)
    controller_task = asyncio.create_task(controller.run())
    try:
        controller.set_enabled(True)
        assert await asyncio.wait_for(starts.get(), timeout=1) == 1
        controller.set_enabled(False)
        assert await asyncio.wait_for(stops.get(), timeout=1) == 1
        controller.set_enabled(True)
        assert await asyncio.wait_for(starts.get(), timeout=1) == 2
    finally:
        controller_task.cancel()
        with suppress(asyncio.CancelledError):
            await controller_task
