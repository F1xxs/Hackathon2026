from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

from backend.remote_connect.connection import RemoteConnection
from backend.remote_connect.models import ConnectionInfo
from backend.schemas.watchdog import WatchdogProjectSettings
from backend.watchdog.settings_store import WatchdogSettingsStore
from backend.watchdog.store import WatchdogStore
from tests.helpers import login_as
from tests.watchdog_helpers import make_candidate, persist_hint, resolve_hint


def test_watchdog_api_persists_owned_hints_and_idempotent_promotion(client):
    owner_id = login_as(client, "watchdog-owner@example.edu")
    project_id = "watchdog-project"
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES (%s,%s,'Demo')",
            (project_id, owner_id),
        )
    settings = client.get(f"/api/remote-connect/projects/{project_id}/watchdog")
    assert settings.status_code == 200, settings.text
    assert settings.json()["enabled"] is False
    updated = client.patch(
        f"/api/remote-connect/projects/{project_id}/watchdog",
        json={"enabled": True, "cooldown_seconds": 12},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["cooldown_seconds"] == 12
    reloaded_settings = WatchdogSettingsStore(
        client.app.state.knowledge.database,
        WatchdogProjectSettings(enabled=False, cooldown_seconds=99),
    ).settings(project_id, owner_id)
    assert reloaded_settings.model_dump() == updated.json()

    store = WatchdogStore(client.app.state.knowledge.database)
    hint = persist_hint(
        store, make_candidate(project_id), owner_id, "The index may be off by one."
    )
    assert store.active_hints(project_id, owner_id)[0]["id"] == hint["id"]
    listed = client.get(f"/api/remote-connect/projects/{project_id}/hints")
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["hint_id"] == hint["id"]
    assert listed.json()[0]["session_id"] == "session"
    assert listed.json()[0]["hint_version"] == 1
    assert listed.json()[0]["range"] == {"start_line": 2, "end_line": 4}

    csrf = client.headers.pop("X-CSRF-Token")
    assert (
        client.patch(
            f"/api/remote-connect/projects/{project_id}/watchdog",
            json={"enabled": False},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/remote-connect/projects/{project_id}/hints/{hint['id']}/promote"
        ).status_code
        == 403
    )
    client.headers["X-CSRF-Token"] = csrf
    promoted = client.post(
        f"/api/remote-connect/projects/{project_id}/hints/{hint['id']}/promote"
    )
    replay = client.post(
        f"/api/remote-connect/projects/{project_id}/hints/{hint['id']}/promote"
    )
    assert promoted.status_code == replay.status_code == 200
    assert promoted.json() == replay.json()
    assert "app.py:2-4" in promoted.json()["chat_context"]

    login_as(client, "watchdog-other@example.edu")
    assert (
        client.patch(
            f"/api/remote-connect/projects/{project_id}/watchdog",
            json={"enabled": False},
        ).status_code
        == 404
    )
    assert (
        client.get(f"/api/remote-connect/projects/{project_id}/watchdog").status_code
        == 404
    )
    assert (
        client.get(f"/api/remote-connect/projects/{project_id}/hints").status_code
        == 404
    )
    assert (
        client.get(
            f"/api/remote-connect/projects/{project_id}/hints/events"
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/remote-connect/projects/{project_id}/hints/{hint['id']}/dismiss"
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/remote-connect/projects/{project_id}/hints/{hint['id']}/promote"
        ).status_code
        == 404
    )

    login_as(client, "watchdog-owner@example.edu")
    cleared = resolve_hint(store, make_candidate(project_id, revision=2), owner_id)
    assert cleared is not None
    assert client.get(f"/api/remote-connect/projects/{project_id}/hints").json() == []
    with client.app.state.knowledge.database.connection() as conn:
        status = conn.execute(
            "SELECT status,verification_status FROM watchdog_hints WHERE id=%s",
            (hint["id"],),
        ).fetchone()
    assert status == {"status": "cleared", "verification_status": "verified"}

    second = persist_hint(
        store,
        make_candidate(project_id, path="worker.py", revision=3),
        owner_id,
        "A second hint.",
    )
    send_event = AsyncMock()
    client.app.state.connections.add(
        RemoteConnection(
            info=ConnectionInfo(
                id=project_id, name="Demo", connected_at=datetime.now(UTC)
            ),
            user_id=owner_id,
            session=SimpleNamespace(),
            session_id="current-session",
            send_event=send_event,
        )
    )
    dismissed = client.post(
        f"/api/remote-connect/projects/{project_id}/hints/{second['id']}/dismiss"
    )
    assert dismissed.status_code == 204
    send_event.assert_awaited_once()
    event = send_event.call_args.args[0]
    assert event["type"] == "clear_hint"
    assert event["verification"] == "dismissed"
    assert event["hint_id"] == second["id"]
    assert event["hint_version"] == second["hint_version"] + 1
    assert event["session_id"] == second["session_id"]
    assert client.get(f"/api/remote-connect/projects/{project_id}/hints").json() == []


def test_hint_versions_increase_across_sessions_and_survive_store_recreation(client):
    owner_id = login_as(client, "watchdog-versions@example.edu")
    project_id = "versioned-project"
    database = client.app.state.knowledge.database
    with database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES (%s,%s,'Demo')",
            (project_id, owner_id),
        )
    store = WatchdogStore(database)
    first = persist_hint(
        store,
        make_candidate(project_id, revision=20, session_id="first-session"),
        owner_id,
        "First finding",
    )
    store = WatchdogStore(database)
    second = persist_hint(
        store,
        make_candidate(project_id, revision=1, session_id="second-session"),
        owner_id,
        "Updated finding",
    )
    assert second["id"] == first["id"]
    assert second["hint_version"] == first["hint_version"] + 1
    listed = client.get(f"/api/remote-connect/projects/{project_id}/hints").json()[0]
    assert listed["session_id"] == "second-session"
    assert listed["revision"] == 1
    assert listed["hint_version"] == second["hint_version"]
    cleared = resolve_hint(
        store,
        make_candidate(project_id, revision=1, session_id="third-session"),
        owner_id,
    )
    assert cleared is not None
    assert cleared["session_id"] == "third-session"
    assert cleared["hint_version"] == second["hint_version"] + 1
    assert store.active_hints(project_id, owner_id) == []

    active = persist_hint(
        store, make_candidate(project_id), owner_id, "Another finding"
    )
    dismissed = store.dismiss(project_id, owner_id, active["id"])
    assert dismissed is not None
    assert dismissed["hint_version"] == active["hint_version"] + 1
    assert dismissed["event_id"] != active["event_id"]
    assert store.dismiss(project_id, owner_id, active["id"]) is None


def test_startup_upgrades_existing_hints_without_losing_them(client):
    owner_id = login_as(client, "watchdog-migration@example.edu")
    project_id = "legacy-project"
    database = client.app.state.knowledge.database
    with database.connection() as conn:
        conn.execute(
            "INSERT INTO remote_projects(id,user_id,name) VALUES (%s,%s,'Demo')",
            (project_id, owner_id),
        )
    store = WatchdogStore(database)
    first = persist_hint(
        store, make_candidate(project_id, revision=20), owner_id, "Existing finding"
    )
    with database.connection() as conn:
        conn.execute(
            "ALTER TABLE watchdog_hints DROP COLUMN session_id, DROP COLUMN hint_version"
        )
    database.initialize()
    database.initialize()
    migrated = store.active_hints(project_id, owner_id)[0]
    assert migrated["id"] == first["id"]
    assert migrated["message"] == "Existing finding"
    assert migrated["session_id"] == "legacy"
    assert migrated["hint_version"] == 1
    updated = persist_hint(
        store,
        make_candidate(project_id, session_id="new-session"),
        owner_id,
        "Updated finding",
    )
    assert updated["hint_version"] == 2
    assert updated["session_id"] == "new-session"
