import asyncio
import threading
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.core.settings.watchdog import WatchdogSettings
from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo
from backend.remote_connect.registry import ConnectionRegistry
from backend.schemas.watchdog import Verification, WatchdogProjectSettings
from backend.watchdog.coordinator import WatchdogCoordinator
from backend.watchdog.hub import HintEventHub
from backend.watchdog.pipeline import ReviewPipeline
from backend.watchdog.publisher import HintPublisher
from backend.watchdog.scheduler import ReviewScheduler
from tests.fake_watchdog_store import FakeStore
from tests.watchdog_helpers import HASH_A, candidate

pytestmark = pytest.mark.anyio


@pytest.fixture
async def review(anyio_backend):
    store = FakeStore()
    reviewer = SimpleNamespace(
        triage=AsyncMock(return_value="Possible bug"),
        verify=AsyncMock(
            return_value=Verification(status="bug", message="A concrete bug")
        ),
    )
    connection = RemoteConnection(
        info=ConnectionInfo(id="project", name="Demo", connected_at=datetime.now(UTC)),
        user_id="owner",
        session=SimpleNamespace(),
        session_id="session",
    )
    hub = HintEventHub()
    settings = WatchdogSettings(watchdog_recheck_cooldown_seconds=0)
    scheduler = ReviewScheduler(settings)
    coordinator = WatchdogCoordinator(store, scheduler, settings)
    registry = ConnectionRegistry()
    connection.send_event = AsyncMock()
    registry.add(connection)
    pipeline = ReviewPipeline(
        store,
        store,
        reviewer,
        HintPublisher(hub, registry),
        scheduler,
        settings,
        coordinator.is_current,
    )

    async def send(item, *, changed=False):
        raw = item.model_dump(mode="json")
        if changed:
            raw = {
                key: value
                for key, value in raw.items()
                if key not in {"diff", "base_hash", "trigger"}
            }
            raw["type"] = "code_changed"
        return await coordinator.handle_event(connection, {"id": "owner"}, raw)

    async def drain():
        await asyncio.wait_for(scheduler.queue.join(), timeout=2)

    await scheduler.start(pipeline.run)
    try:
        yield SimpleNamespace(
            store=store,
            reviewer=reviewer,
            connection=connection,
            hub=hub,
            coordinator=coordinator,
            scheduler=scheduler,
            pipeline=pipeline,
            send=send,
            drain=drain,
        )
    finally:
        await scheduler.stop()


def pause_review(review, stage):
    started, release = asyncio.Event(), asyncio.Event()
    result = getattr(review.reviewer, stage).return_value

    async def wait(*args):
        started.set()
        await release.wait()
        return result

    getattr(review.reviewer, stage).side_effect = wait
    return started, release


@pytest.mark.parametrize(
    "status,event_type", [("bug", "tutor_hint"), ("resolved", "clear_hint")]
)
async def test_review_publishes_a_finding_or_resolution(review, status, event_type):
    if status == "resolved":
        review.store.existing = [{"id": "hint", "message": "Existing finding"}]
    review.reviewer.verify.return_value = Verification(
        status=status, message="Verified result"
    )
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await review.drain()
        event = events.get_nowait()
        assert event["type"] == event_type
        review.connection.send_event.assert_awaited_once_with(event)
        assert event["verification"] == ("verified" if status == "bug" else "resolved")
    assert len(review.store.upserts if status == "bug" else review.store.clears) == 1


@pytest.mark.parametrize("stage", ["triage", "verify"])
async def test_new_save_suppresses_an_inflight_review(review, stage):
    started, release = pause_review(review, stage)
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await asyncio.wait_for(started.wait(), timeout=1)
        try:
            assert await review.send(candidate(revision=3, digest=HASH_A), changed=True)
        finally:
            release.set()
        await review.drain()
        assert review.store.upserts == []
        assert events.empty()
    if stage == "triage":
        review.reviewer.verify.assert_not_awaited()


async def test_dismissal_during_verification_does_not_recreate_a_hint(review):
    review.store.existing = [{"id": "hint", "message": "Existing finding"}]
    started, release = pause_review(review, "verify")
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await asyncio.wait_for(started.wait(), timeout=1)
        review.store.generation += 1
        review.store.suppressed = True
        review.store.existing.clear()
        release.set()
        await review.drain()
        assert review.store.upserts == []
        assert review.store.clears == []
        assert events.empty()


async def test_new_save_during_persistence_publishes_nothing(review, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    original = review.store.upsert_hint

    def persist(*args):
        entered.set()
        assert release.wait(timeout=5)
        return original(*args)

    monkeypatch.setattr(review.store, "upsert_hint", persist)
    async with review.hub.subscribe("project", "owner") as events:
        try:
            assert await review.send(candidate())
            assert await asyncio.to_thread(entered.wait, 2)
            assert await review.send(candidate(revision=3, digest=HASH_A), changed=True)
        finally:
            release.set()
        await review.drain()
        assert review.store.upserts == []
        assert events.empty()


async def test_reconnect_allows_a_lower_revision_without_waiting_for_cooldown(
    review, monkeypatch
):
    monkeypatch.setattr(
        review.store,
        "settings",
        lambda *args: WatchdogProjectSettings(enabled=True, cooldown_seconds=600),
    )
    assert await review.send(candidate(revision=8))
    await review.drain()
    assert len(review.store.upserts) == 1
    await review.coordinator.reset_project("project")
    review.connection.session_id = "new-session"
    new = candidate(revision=1, digest=HASH_A).model_copy(
        update={"session_id": "new-session"}
    )
    assert await review.send(new)
    await review.drain()
    assert len(review.store.upserts) == 2


async def test_reconnect_suppresses_old_verification_with_matching_revision_and_hash(
    review,
):
    started, release = pause_review(review, "verify")
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await asyncio.wait_for(started.wait(), timeout=1)
        try:
            await review.coordinator.reset_project("project")
            review.connection.session_id = "new-session"
            new = candidate().model_copy(
                update={"session_id": "new-session", "event_id": "new-event"}
            )
            assert await review.send(new, changed=True)
        finally:
            release.set()
        await review.drain()
        assert review.store.upserts == []
        assert events.empty()
        assert await review.send(new)
        await review.drain()
        assert len(review.store.upserts) == 1
        assert events.get_nowait()["session_id"] == "new-session"


async def test_queued_candidate_from_previous_session_is_not_reviewed(review):
    await review.scheduler.stop()
    assert await review.send(candidate())
    await review.coordinator.reset_project("project")
    review.connection.session_id = "new-session"
    new = candidate().model_copy(update={"session_id": "new-session"})
    assert await review.send(new, changed=True)
    await review.scheduler.start(review.pipeline.run)
    await review.drain()
    review.reviewer.triage.assert_not_awaited()


@pytest.mark.parametrize("changed", [False, True])
@pytest.mark.parametrize(
    "binding",
    [
        {"project_id": "other"},
        {"session_id": "previous-session"},
        {"session_id": "project"},
    ],
)
async def test_events_must_match_the_authenticated_connection(review, binding, changed):
    with pytest.raises(ValueError):
        await review.send(candidate().model_copy(update=binding), changed=changed)
    await review.drain()
    review.reviewer.triage.assert_not_awaited()
    assert review.store.code is None


async def test_cli_delivery_failure_keeps_the_persisted_hint_and_browser_event(review):
    review.connection.send_event.side_effect = ConnectionError("Disconnected")
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await review.drain()
        assert len(review.store.upserts) == 1
        assert events.get_nowait()["type"] == "tutor_hint"


async def test_skip_without_an_active_hint_does_not_verify_or_publish(review):
    review.reviewer.triage.return_value = None
    async with review.hub.subscribe("project", "owner") as events:
        assert await review.send(candidate())
        await review.drain()
        review.reviewer.verify.assert_not_awaited()
        assert review.store.upserts == []
        assert events.empty()
