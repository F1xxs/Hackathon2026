import asyncio
from types import SimpleNamespace

import pytest

from backend.core.settings.watchdog import WatchdogSettings
from backend.watchdog import scheduler as scheduler_module
from backend.watchdog.scheduler import ReviewScheduler
from tests.watchdog_helpers import candidate

pytestmark = pytest.mark.anyio


async def test_queue_is_bounded():
    scheduler = ReviewScheduler(WatchdogSettings(watchdog_max_pending=1))
    assert scheduler.submit(candidate(), "owner")
    assert not scheduler.submit(candidate(revision=3), "owner")


@pytest.mark.parametrize("limit", ["project", "file"])
async def test_workers_respect_concurrency_limits(limit):
    settings = WatchdogSettings(
        watchdog_workers=3,
        watchdog_max_concurrent_per_project=1 if limit == "project" else 3,
        watchdog_max_concurrent_per_file=1,
    )
    scheduler = ReviewScheduler(settings)
    started, release = asyncio.Event(), asyncio.Event()
    active = 0
    maximum = 0
    reviewed = []

    async def review(item, user_id):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        started.set()
        try:
            await release.wait()
            reviewed.append(item)
        finally:
            active -= 1

    await scheduler.start(review)
    try:
        for revision in range(1, 4):
            item = candidate(revision=revision)
            if limit == "project":
                item = item.model_copy(update={"path": f"file{revision}.py"})
            assert scheduler.submit(item, "owner")
        await asyncio.wait_for(started.wait(), timeout=1)
        release.set()
        await asyncio.wait_for(scheduler.queue.join(), timeout=1)
        assert maximum == 1
        assert len(reviewed) == 3
    finally:
        await scheduler.stop()


@pytest.mark.parametrize("invalidate", [False, True])
async def test_cooldown_retries_latest_candidate_unless_invalidated(
    monkeypatch, invalidate
):
    scheduler = ReviewScheduler(WatchdogSettings())
    clock = SimpleNamespace(now=100.0)
    monkeypatch.setattr(
        scheduler_module, "time", SimpleNamespace(monotonic=lambda: clock.now)
    )
    sleeping, wake = asyncio.Event(), asyncio.Event()
    delays = []

    async def sleep(delay):
        delays.append(delay)
        sleeping.set()
        await wake.wait()

    monkeypatch.setattr(
        scheduler_module,
        "asyncio",
        SimpleNamespace(**{**vars(asyncio), "sleep": sleep}),
    )
    first = candidate()
    assert scheduler.submit(first, "owner")
    scheduler.queue.get_nowait()
    scheduler.queue.task_done()
    assert scheduler.reserve(first, "owner", 30)
    clock.now = 110
    assert not scheduler.reserve(first, "owner", 30)
    await asyncio.wait_for(sleeping.wait(), timeout=1)
    latest = candidate(revision=3)
    assert scheduler.submit(latest, "owner")
    scheduler.queue.get_nowait()
    scheduler.queue.task_done()
    if invalidate:
        scheduler.invalidate_path((latest.project_id, latest.path))
    clock.now = 130
    wake.set()
    reviewed = []

    async def review(item, user_id):
        reviewed.append(item)
        assert scheduler.reserve(item, user_id, 30)

    await scheduler.start(review)
    try:
        # Let the released timer enqueue before joining the worker queue.
        await asyncio.sleep(0)
        await asyncio.wait_for(scheduler.queue.join(), timeout=1)
        assert delays == [20]
        assert reviewed == ([] if invalidate else [latest])
    finally:
        await scheduler.stop()
