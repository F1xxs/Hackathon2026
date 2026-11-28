"""Shared account, enrollment, and material setup for integration tests."""

ADMIN = {"Authorization": "Bearer " + "a" * 32}

AGENT = {"Authorization": "Bearer " + "b" * 32}


def login_as(client, email="student@example.edu", role="student"):
    from backend.api.accounts import password_hash
    from backend.core.helpers import uid

    db = client.app.state.knowledge.database
    with db.connection() as conn:
        row = conn.execute(
            "INSERT INTO app_users VALUES (%s,%s,%s,%s,%s) ON CONFLICT(email) DO UPDATE SET role=EXCLUDED.role RETURNING id",
            (
                uid("user"),
                email,
                password_hash("correct-password-123"),
                "Test User",
                role,
            ),
        ).fetchone()
    response = client.post(
        "/api/auth/login",
        json={"email": email, "password": "correct-password-123"},
        headers={"Origin": "http://testserver"},
    )
    assert response.status_code == 200, response.text
    client.headers.update(
        {
            "Origin": "http://testserver",
            "X-CSRF-Token": response.json()["session"]["csrf_token"],
        }
    )
    return row["id"]


def enroll(client, user_id):
    from backend.api.accounts import password_hash

    db = client.app.state.knowledge.database
    with db.connection() as conn:
        conn.execute(
            "INSERT INTO app_users VALUES ('teacher_1','teacher@example.edu',%s,'Teacher','teacher') ON CONFLICT DO NOTHING",
            (password_hash("correct-password-123"),),
        )
        conn.execute(
            "INSERT INTO subjects VALUES ('sub_math','Calculus','teacher_1','sub_math') ON CONFLICT DO NOTHING"
        )
        conn.execute(
            "INSERT INTO memberships VALUES ('sub_math',%s) ON CONFLICT DO NOTHING",
            (user_id,),
        )
        conn.execute(
            "INSERT INTO topics VALUES ('topic_derivatives','sub_math','Derivatives') ON CONFLICT DO NOTHING"
        )


def chat(client):
    response = client.post(
        "/api/subjects/sub_math/chats", json={"title": "Calculus help"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def material_question(client, free_text=False):
    from uuid import uuid4

    from psycopg.types.json import Jsonb

    material_id = uuid4()
    q = {
        "topic_id": "topic_derivatives",
        "question_text": "Explain the power rule."
        if free_text
        else "Derivative of x²?",
        "answer_type": "free_text" if free_text else "single_choice",
        "options": []
        if free_text
        else [{"id": "a", "text": "x"}, {"id": "b", "text": "2x"}],
        "source": {
            "type": "course_material",
            "material_id": str(material_id),
            "title": "Exercises",
        },
    }
    with client.app.state.knowledge.database.connection() as conn:
        conn.execute(
            "INSERT INTO documents(id,kind,title,collection,filename,status) VALUES (%s,'file','Exercises','sub_math','exercises.txt','ready')",
            (material_id,),
        )
        conn.execute(
            "INSERT INTO practice_questions VALUES ('q1',1,'sub_math','topic_derivatives',%s,%s,'Apply the power rule.')",
            (Jsonb(q), None if free_text else "b"),
        )


def knowledge_subject(client, collection="default"):
    with client.app.state.knowledge.database.connection() as conn:
        row = conn.execute(
            "SELECT id FROM subjects WHERE collection=%s", (collection,)
        ).fetchone()
        if row:
            return row["id"]
        conn.execute(
            "INSERT INTO app_users VALUES ('material-owner','material-owner@example.edu','unused','Material owner','teacher') ON CONFLICT DO NOTHING"
        )
        subject_id = "test-subject-" + collection
        conn.execute(
            "INSERT INTO subjects VALUES (%s,%s,'material-owner',%s)",
            (subject_id, collection, collection),
        )
        return subject_id
