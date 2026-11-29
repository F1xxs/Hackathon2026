from pathlib import Path

import psycopg
import pytest
from pydantic import SecretStr

from backend.core.config import Settings
from backend.db.database import Database
from backend.seeder import SeedData, SeedService
from tests.helpers import AGENT, enroll, login_as


def test_trusted_provisioning_and_restart_persistence(
    client, settings: Settings, monkeypatch, tmp_path: Path
):

    monkeypatch.setenv("TEST_TEACHER_PASSWORD", "teacher-password-123")
    monkeypatch.setenv("TEST_STUDENT_PASSWORD", "student-password-123")
    data = SeedData.model_validate(
        {
            "users": [
                {
                    "id": "t1",
                    "email": "teacher1@example.edu",
                    "display_name": "Teacher",
                    "role": "teacher",
                    "password_env": "TEST_TEACHER_PASSWORD",
                },
                {
                    "id": "s1",
                    "email": "student1@example.edu",
                    "display_name": "Student",
                    "role": "student",
                    "password_env": "TEST_STUDENT_PASSWORD",
                },
            ],
            "subjects": [
                {
                    "id": "sub_seed",
                    "name": "Course",
                    "teacher_id": "t1",
                    "collection": "course",
                    "join_code": "AAAAAA",
                }
            ],
            "memberships": [{"subject_id": "sub_seed", "user_id": "s1"}],
        }
    )
    seeder = SeedService(client.app.state.knowledge.database, settings)
    seeder.apply(data, tmp_path)
    seeder.apply(data, tmp_path)
    with client.app.state.knowledge.database.connection() as conn:
        assert conn.execute(
            "SELECT join_code FROM subjects WHERE id='sub_seed'"
        ).fetchone()["join_code"] == "AAAAAA"
        conn.execute("DELETE FROM memberships WHERE subject_id='sub_seed'")
    login = client.post(
        "/api/auth/login",
        json={"email": "student1@example.edu", "password": "student-password-123"},
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200
    client.headers["X-CSRF-Token"] = login.json()["session"]["csrf_token"]
    client.headers["Origin"] = "http://testserver"
    assert client.post("/api/subjects/join", json={"code": "AAAAAA"}).status_code == 201
    assert client.get("/api/subjects").json()["items"][0]["id"] == "sub_seed"
    reopened = Database(settings)
    reopened.open()
    try:
        with reopened.connection() as conn:
            assert (
                conn.execute("SELECT count(*) AS n FROM memberships").fetchone()["n"]
                == 1
            )
            assert (
                conn.execute("SELECT count(*) AS n FROM app_sessions").fetchone()["n"]
                == 1
            )
    finally:
        reopened.pool.close()


def test_seed_indexes_materials_for_rag(
    client, settings: Settings, tmp_path: Path
) -> None:
    materials = tmp_path / "materials"
    materials.mkdir()
    (materials / "mqtt.md").write_text(
        "MQTT connects IoT devices to a broker and publishes JSON telemetry.",
        encoding="utf-8",
    )
    data = SeedData.model_validate(
        {
            "users": [
                {
                    "id": "teacher",
                    "email": "teacher@example.edu",
                    "display_name": "Teacher",
                    "role": "teacher",
                    "password_env": "SEED_TEACHER_PASSWORD",
                },
                {
                    "id": "student",
                    "email": "student@example.edu",
                    "display_name": "Student",
                    "role": "student",
                    "password_env": "SEED_STUDENT_PASSWORD",
                },
            ],
            "subjects": [
                {
                    "id": "course",
                    "name": "Internet of Things",
                    "teacher_id": "teacher",
                    "collection": "course",
                    "join_code": "AAAAAA",
                }
            ],
            "memberships": [{"subject_id": "course", "user_id": "student"}],
            "materials": [
                {
                    "subject_id": "course",
                    "title": "MQTT Communication",
                    "path": "materials/mqtt.md",
                }
            ],
        }
    )
    seed_settings = settings.model_copy(
        update={
            "seed_teacher_password": SecretStr("teacher-password-123"),
            "seed_student_password": SecretStr("student-password-123"),
        }
    )
    seeder = SeedService(client.app.state.knowledge.database, seed_settings)
    settings.storage_dir.rmdir()
    first = seeder.apply(data, tmp_path, index_timeout_seconds=2)
    second = seeder.apply(data, tmp_path, index_timeout_seconds=2)
    assert first.materials == second.materials == 1
    documents = client.get(
        "/api/knowledge/documents",
        headers=AGENT,
        params={"collection": "course"},
    ).json()["items"]
    assert len(documents) == 1
    assert documents[0]["title"] == "MQTT Communication"
    assert documents[0]["status"] == "ready"
    hits = client.post(
        "/api/knowledge/search",
        headers=AGENT,
        json={"query": "MQTT telemetry", "collection": "course"},
    ).json()["hits"]
    assert hits
    assert hits[0]["title"] == "MQTT Communication"


def test_missing_join_codes_are_backfilled_and_required(client):
    enroll(client, login_as(client))
    database = client.app.state.knowledge.database
    with database.connection() as conn:
        conn.execute("ALTER TABLE subjects ALTER COLUMN join_code DROP NOT NULL")
        conn.execute("UPDATE subjects SET join_code=NULL WHERE id='sub_math'")
    database.initialize()
    with database.connection() as conn:
        code = conn.execute(
            "SELECT join_code FROM subjects WHERE id='sub_math'"
        ).fetchone()["join_code"]
        assert code and len(code) == 6
        with pytest.raises(psycopg.errors.NotNullViolation), conn.transaction():
            conn.execute("UPDATE subjects SET join_code=NULL WHERE id='sub_math'")
    database.initialize()
    with database.connection() as conn:
        assert conn.execute(
            "SELECT join_code FROM subjects WHERE id='sub_math'"
        ).fetchone()["join_code"] == code
