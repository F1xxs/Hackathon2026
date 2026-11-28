"""Trusted provisioning: uv run python -m backend.cli.seed path/to/seed.json."""

import argparse
import json
import os
from pathlib import Path
from typing import Literal

from psycopg.types.json import Jsonb
from pydantic import Field

from backend.api.accounts import Input, Register, password_hash
from backend.core.config import Settings
from backend.db.database import Database
from backend.services.llm import GeneratedQuestion


class SeedUser(Input):
    id: str = Field(min_length=1)
    email: str
    display_name: str
    role: Literal["student", "teacher"]
    password_env: str


class SeedSubject(Input):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    teacher_id: str
    collection: str = Field(min_length=1, pattern=r"^[a-zA-Z0-9_-]+$")


class Membership(Input):
    subject_id: str
    user_id: str


class SeedTopic(Input):
    id: str
    subject_id: str
    name: str = Field(min_length=1, max_length=150)


class SeedQuestion(GeneratedQuestion):
    id: str
    version: int = Field(default=1, ge=1)
    subject_id: str
    material_id: str
    material_title: str


class SeedData(Input):
    users: list[SeedUser] = Field(default_factory=list)
    subjects: list[SeedSubject] = Field(default_factory=list)
    memberships: list[Membership] = Field(default_factory=list)
    topics: list[SeedTopic] = Field(default_factory=list)
    questions: list[SeedQuestion] = Field(default_factory=list)


def provision(database: Database, data: SeedData) -> None:
    """One transaction; reruns are safe, existing question versions immutable."""
    with database.connection() as conn:
        for user in data.users:
            password = os.environ.get(user.password_env)
            if not password:
                raise ValueError(
                    f"Set password environment variable {user.password_env}"
                )
            validated = Register(
                email=user.email, password=password, display_name=user.display_name
            )
            conn.execute(
                """INSERT INTO app_users VALUES (%s,%s,%s,%s,%s) ON CONFLICT(id)
                DO UPDATE SET email=EXCLUDED.email,display_name=EXCLUDED.display_name,role=EXCLUDED.role,password_hash=EXCLUDED.password_hash""",
                (
                    user.id,
                    validated.email,
                    password_hash(validated.password),
                    validated.display_name,
                    user.role,
                ),
            )
            # Password/role changes invalidate any previous browser sessions.
            conn.execute("DELETE FROM app_sessions WHERE user_id=%s", (user.id,))
        for subject in data.subjects:
            if not conn.execute(
                "SELECT id FROM app_users WHERE id=%s AND role='teacher'",
                (subject.teacher_id,),
            ).fetchone():
                raise ValueError("Subject owner must be a teacher")
            conn.execute(
                """INSERT INTO subjects VALUES (%s,%s,%s,%s) ON CONFLICT(id)
                DO UPDATE SET name=EXCLUDED.name,teacher_id=EXCLUDED.teacher_id,collection=EXCLUDED.collection""",
                (subject.id, subject.name, subject.teacher_id, subject.collection),
            )
        for member in data.memberships:
            if not conn.execute(
                "SELECT id FROM app_users WHERE id=%s AND role='student'",
                (member.user_id,),
            ).fetchone():
                raise ValueError("Only students may be enrolled")
            conn.execute(
                "INSERT INTO memberships VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (member.subject_id, member.user_id),
            )
        for topic in data.topics:
            existing = conn.execute(
                "SELECT * FROM topics WHERE id=%s", (topic.id,)
            ).fetchone()
            if existing and existing["subject_id"] != topic.subject_id:
                raise ValueError("A topic cannot be moved to another subject")
            conn.execute(
                "INSERT INTO topics VALUES (%s,%s,%s) ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name",
                (topic.id, topic.subject_id, topic.name),
            )
        for question in data.questions:
            if conn.execute(
                "SELECT 1 FROM practice_questions WHERE id=%s AND subject_id<>%s",
                (question.id, question.subject_id),
            ).fetchone():
                raise ValueError("Question versions must remain in the same subject")
            if not conn.execute(
                "SELECT id FROM topics WHERE id=%s AND subject_id=%s",
                (question.topic_id, question.subject_id),
            ).fetchone():
                raise ValueError("Question topic must belong to its subject")
            if not conn.execute(
                """SELECT d.id FROM documents d JOIN subjects s ON s.collection=d.collection
                WHERE d.id::text=%s AND s.id=%s""",
                (question.material_id, question.subject_id),
            ).fetchone():
                raise ValueError(
                    "Question material must belong to its subject collection"
                )
            public = question.model_dump(
                include={"topic_id", "question_text", "answer_type", "options"}
            )
            public["source"] = {
                "type": "course_material",
                "material_id": question.material_id,
                "title": question.material_title,
            }
            existing = conn.execute(
                "SELECT * FROM practice_questions WHERE id=%s AND version=%s",
                (question.id, question.version),
            ).fetchone()
            if existing:
                if (
                    existing["public"] != public
                    or existing["answer_key"] != question.answer_key
                    or existing["rubric"] != question.rubric
                    or existing["subject_id"] != question.subject_id
                ):
                    raise ValueError(
                        "Question version already exists with different content; increment version"
                    )
                continue
            conn.execute(
                "INSERT INTO practice_questions VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (
                    question.id,
                    question.version,
                    question.subject_id,
                    question.topic_id,
                    Jsonb(public),
                    question.answer_key,
                    question.rubric,
                ),
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    args = parser.parse_args()
    data = SeedData.model_validate(json.loads(args.file.read_text()))
    db = Database(Settings())
    db.open()
    try:
        provision(db, data)
    finally:
        db.pool.close()
    print("Provisioned accounts, subjects, memberships and questions.")


if __name__ == "__main__":
    main()
