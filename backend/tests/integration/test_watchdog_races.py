import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import psycopg
import pytest

from backend.core.settings.watchdog import WatchdogSettings
from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo
from backend.schemas.watchdog import (
    Verification,
    WatchdogProjectSettings,
    WatchdogSettingsUpdate,
)
from backend.watchdog.coordinator import WatchdogCoordinator
from backend.watchdog.pipeline import ReviewPipeline
from backend.watchdog.scheduler import ReviewScheduler
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore
from tests.helpers import login_as
from tests.watchdog_helpers import make_candidate, persist_hint


@pytest.fixture
def watchdog_project(client):
    owner_id = login_as(client, "watchdog-races@example.edu")
    project_id = "race-project"
    database = client.app.state.knowledge.database
    with database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES (%s,%s,'Demo')",
            (project_id, owner_id),
        )
    return WatchdogStore(database), owner_id, project_id


@pytest.mark.parametrize("operation", ["upsert", "clear"])
def test_newer_save_rejects_a_result_already_entering_persistence(
    watchdog_project, monkeypatch, operation
):
    store, owner_id, project_id = watchdog_project
    initial = persist_hint(
        store, make_candidate(project_id), owner_id, "Original finding"
    )
    candidate = make_candidate(project_id, revision=2)
    generation = store.accept_change(candidate, owner_id)
    assert generation is not None
    entered = threading.Event()
    release = threading.Event()
    original = store.file_states.matches

    def paused_check(conn, item, expected):
        entered.set()
        assert release.wait(timeout=5)
        return original(conn, item, expected)

    monkeypatch.setattr(store.file_states, "matches", paused_check)
    with ThreadPoolExecutor(max_workers=1) as executor:
        if operation == "upsert":
            pending = executor.submit(
                store.upsert_hint, candidate, owner_id, "Stale finding", generation
            )
        else:
            pending = executor.submit(store.clear_hint, candidate, owner_id, generation)
        try:
            assert entered.wait(timeout=5)
            assert (
                store.accept_change(make_candidate(project_id, revision=3), owner_id)
                is not None
            )
        finally:
            release.set()
        assert pending.result(timeout=5) is None
    assert store.active_hints(project_id, owner_id) == [initial]


def test_dismissal_invalidates_running_and_queued_reviews_until_new_code(
    watchdog_project,
):
    store, owner_id, project_id = watchdog_project
    candidate = make_candidate(project_id)
    hint = persist_hint(store, candidate, owner_id, "Original finding")
    generation = store.review_generation(candidate, owner_id)
    assert generation is not None
    assert store.dismiss(project_id, owner_id, hint["id"]) is not None
    assert store.upsert_hint(candidate, owner_id, "Late result", generation) is None
    assert store.clear_hint(candidate, owner_id, generation) is None
    assert store.review_generation(candidate, owner_id) is None
    assert store.accept_change(candidate, owner_id) is None
    assert store.active_hints(project_id, owner_id) == []
    newer = make_candidate(project_id, revision=2)
    allowed = store.accept_change(newer, owner_id)
    assert allowed is not None and allowed > generation
    replacement = store.upsert_hint(newer, owner_id, "Fresh finding", allowed)
    assert replacement is not None and replacement["id"] != hint["id"]


def test_only_one_result_can_commit_for_the_same_generation(watchdog_project):
    store, owner_id, project_id = watchdog_project
    candidate = make_candidate(project_id)
    generation = store.accept_change(candidate, owner_id)
    assert generation is not None
    barrier = threading.Barrier(2)

    def commit(message):
        barrier.wait(timeout=5)
        return store.upsert_hint(candidate, owner_id, message, generation)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(commit, "First finding")
        second = executor.submit(commit, "Second finding")
        results = [first.result(timeout=5), second.result(timeout=5)]
    assert sum(result is not None for result in results) == 1
    assert len(store.active_hints(project_id, owner_id)) == 1


def test_disconnect_invalidates_persisted_review_tokens(watchdog_project):
    store, owner_id, project_id = watchdog_project
    old = make_candidate(project_id)
    generation = store.accept_change(old, owner_id)
    assert generation is not None
    store.invalidate_project(project_id)
    assert store.upsert_hint(old, owner_id, "Disconnected result", generation) is None
    assert store.accept_change(old, owner_id) is None
    reconnected = make_candidate(project_id, session_id="new-session")
    allowed = store.accept_change(reconnected, owner_id)
    assert allowed is not None and allowed > generation
    assert store.upsert_hint(reconnected, owner_id, "Fresh result", allowed) is not None


def _wait_for_lock_wait(database) -> None:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with psycopg.connect(database.settings.database_url, autocommit=True) as conn:
            waiting = conn.execute(
                "SELECT EXISTS(SELECT 1 FROM pg_locks WHERE NOT granted)"
            ).fetchone()[0]
        if waiting:
            return
        time.sleep(0.01)
    pytest.fail("Timed out waiting for the settings update to block on the project row")


def test_concurrent_settings_patches_serialize_without_losing_fields(watchdog_project):
    store, owner_id, project_id = watchdog_project
    project_settings = WatchdogSettingsStore(
        store.database, WatchdogProjectSettings(enabled=True)
    )
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        with store.database.connection() as blocker:
            blocker.execute(
                "SELECT id FROM remote_projects WHERE id=%s AND user_id=%s FOR UPDATE",
                (project_id, owner_id),
            )
            pending = executor.submit(
                project_settings.update_settings,
                project_id,
                owner_id,
                WatchdogSettingsUpdate(cooldown_seconds=12),
            )
            _wait_for_lock_wait(store.database)
            blocker.execute(
                """INSERT INTO watchdog_project_settings(project_id,enabled)
                VALUES (%s,false) ON CONFLICT(project_id) DO UPDATE SET enabled=false""",
                (project_id,),
            )
        updated = pending.result(timeout=5)
    finally:
        executor.shutdown(wait=True)

    assert updated.model_dump() == {
        "enabled": False,
        "triage_model": "",
        "cooldown_seconds": 12,
    }


def test_disable_invalidates_generation_until_the_next_save(watchdog_project):
    store, owner_id, project_id = watchdog_project
    project_settings = WatchdogSettingsStore(
        store.database, WatchdogProjectSettings(enabled=True)
    )
    candidate = make_candidate(project_id)
    generation = store.accept_change(candidate, owner_id)
    assert generation is not None

    project_settings.update_settings(
        project_id, owner_id, WatchdogSettingsUpdate(enabled=False)
    )
    assert store.review_generation(candidate, owner_id) is None
    assert store.upsert_hint(candidate, owner_id, "Late finding", generation) is None

    project_settings.update_settings(
        project_id, owner_id, WatchdogSettingsUpdate(enabled=True)
    )
    assert store.accept_change(candidate, owner_id) is None
    newer = make_candidate(project_id, revision=2)
    allowed = store.accept_change(newer, owner_id)
    assert allowed is not None
    assert store.upsert_hint(newer, owner_id, "Fresh finding", allowed) is not None


def test_dismissing_old_hint_preserves_a_newer_saved_revision(watchdog_project):
    store, owner_id, project_id = watchdog_project
    old = make_candidate(project_id)
    hint = persist_hint(store, old, owner_id, "Original finding")
    newer = make_candidate(project_id, revision=2)
    generation = store.accept_change(newer, owner_id)
    assert generation is not None

    assert store.dismiss(project_id, owner_id, hint["id"]) is not None
    assert store.review_generation(newer, owner_id) == generation
    replacement = store.upsert_hint(newer, owner_id, "Fresh finding", generation)
    assert replacement is not None
    assert replacement["id"] != hint["id"]
    assert store.active_hints(project_id, owner_id) == [replacement]


def _prepare_pipeline(store, owner_id, project_id, reviewer):
    settings = WatchdogSettings(watchdog_recheck_cooldown_seconds=0)
    scheduler = ReviewScheduler(settings)
    coordinator = WatchdogCoordinator(store, scheduler, settings)
    connection = RemoteConnection(
        info=ConnectionInfo(id=project_id, name="Demo", connected_at=datetime.now(UTC)),
        user_id=owner_id,
        session=SimpleNamespace(),
        session_id="session",
    )
    publisher = SimpleNamespace(publish=AsyncMock())
    project_settings = WatchdogSettingsStore(
        store.database, WatchdogProjectSettings(enabled=True)
    )
    pipeline = ReviewPipeline(
        store,
        project_settings,
        reviewer,
        publisher,
        scheduler,
        settings,
        coordinator.is_current,
    )
    return connection, coordinator, project_settings, pipeline, publisher


def test_disable_during_triage_skips_verification(watchdog_project):
    store, owner_id, project_id = watchdog_project

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()

        async def triage(*args):
            started.set()
            await release.wait()
            return "Possible bug"

        reviewer = SimpleNamespace(triage=triage, verify=AsyncMock())
        connection, coordinator, project_settings, pipeline, publisher = (
            _prepare_pipeline(store, owner_id, project_id, reviewer)
        )
        candidate = make_candidate(project_id)
        assert await coordinator.handle_event(
            connection, {"id": owner_id}, candidate.model_dump(mode="json")
        )
        review = asyncio.create_task(pipeline.run(candidate, owner_id))
        await asyncio.wait_for(started.wait(), timeout=1)
        project_settings.update_settings(
            project_id, owner_id, WatchdogSettingsUpdate(enabled=False)
        )
        release.set()
        await asyncio.wait_for(review, timeout=1)
        reviewer.verify.assert_not_awaited()
        publisher.publish.assert_not_awaited()

    asyncio.run(scenario())
    assert store.active_hints(project_id, owner_id) == []


def test_disable_during_verification_prevents_persistence_and_publish(watchdog_project):
    store, owner_id, project_id = watchdog_project

    async def scenario():
        started = asyncio.Event()
        release = asyncio.Event()

        verify = AsyncMock()

        async def verify_response(*args):
            started.set()
            await release.wait()
            return Verification(status="bug", message="Late finding")

        verify.side_effect = verify_response
        reviewer = SimpleNamespace(
            triage=AsyncMock(return_value="Possible bug"), verify=verify
        )
        connection, coordinator, project_settings, pipeline, publisher = (
            _prepare_pipeline(store, owner_id, project_id, reviewer)
        )
        candidate = make_candidate(project_id)
        assert await coordinator.handle_event(
            connection, {"id": owner_id}, candidate.model_dump(mode="json")
        )
        review = asyncio.create_task(pipeline.run(candidate, owner_id))
        await asyncio.wait_for(started.wait(), timeout=1)
        project_settings.update_settings(
            project_id, owner_id, WatchdogSettingsUpdate(enabled=False)
        )
        release.set()
        await asyncio.wait_for(review, timeout=1)
        assert reviewer.verify.await_count == 1
        publisher.publish.assert_not_awaited()

    asyncio.run(scenario())
    assert store.active_hints(project_id, owner_id) == []
