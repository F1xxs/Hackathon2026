def test_trusted_provisioning_and_restart_persistence(client, settings, monkeypatch):
    from backend.cli.seed import SeedData, provision
    from backend.db.database import Database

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
                }
            ],
            "memberships": [{"subject_id": "sub_seed", "user_id": "s1"}],
        }
    )
    provision(client.app.state.knowledge.database, data)
    provision(client.app.state.knowledge.database, data)
    login = client.post(
        "/api/auth/login",
        json={"email": "student1@example.edu", "password": "student-password-123"},
        headers={"Origin": "http://testserver"},
    )
    assert login.status_code == 200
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
