import os
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from pydantic import SecretStr
from psycopg.types.json import Jsonb

from backend.api.accounts import Register, password_hash
from backend.core.config import Settings
from backend.db.database import Database
from backend.seeder.models import SeedData, SeedMaterial, SeedQuestion
from backend.services.embeddings import Embeddings
from backend.services.knowledge import KnowledgeService
from backend.services.vision import Vision
from backend.workers.indexer import IndexWorker


@dataclass(frozen=True)
class SeedResult:
    users: int
    subjects: int
    memberships: int
    materials: int
    questions: int


class SeedService:
    def __init__(self, database: Database, settings: Settings):
        self.database = database
        self.settings = settings

    def apply(
        self,
        data: SeedData,
        assets_dir: Path,
        *,
        index_timeout_seconds: float = 120,
    ) -> SeedResult:
        self._provision_records(data)
        if data.materials:
            self.settings.storage_dir.mkdir(parents=True, exist_ok=True)
            embeddings = Embeddings(self.settings)
            vision = Vision(self.settings)
            try:
                knowledge = KnowledgeService(
                    self.database,
                    embeddings,
                    self.settings,
                )
                material_ids = self._provision_materials(
                    data.materials,
                    assets_dir,
                    knowledge,
                )
                worker = IndexWorker(
                    self.database,
                    embeddings,
                    self.settings,
                    vision,
                )
                worker.index_documents(
                    material_ids,
                    timeout_seconds=index_timeout_seconds,
                )
            finally:
                embeddings.close()
                vision.close()
        self._provision_questions(data.questions)
        return SeedResult(
            users=len(data.users),
            subjects=len(data.subjects),
            memberships=len(data.memberships),
            materials=len(data.materials),
            questions=len(data.questions),
        )

    def _provision_records(self, data: SeedData) -> None:
        with self.database.connection() as conn:
            for user in data.users:
                password = os.environ.get(user.password_env)
                configured = getattr(
                    self.settings,
                    user.password_env.casefold(),
                    None,
                )
                if not password and isinstance(configured, SecretStr):
                    password = configured.get_secret_value()
                if not password:
                    raise ValueError(
                        f"Set password environment variable {user.password_env}"
                    )
                validated = Register(
                    email=user.email,
                    password=password,
                    display_name=user.display_name,
                )
                conn.execute(
                    """INSERT INTO app_users VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT(id) DO UPDATE SET email=EXCLUDED.email,
                    display_name=EXCLUDED.display_name,role=EXCLUDED.role,
                    password_hash=EXCLUDED.password_hash""",
                    (
                        user.id,
                        validated.email,
                        password_hash(validated.password),
                        validated.display_name,
                        user.role,
                    ),
                )
                conn.execute("DELETE FROM app_sessions WHERE user_id=%s", (user.id,))
            for subject in data.subjects:
                if not conn.execute(
                    "SELECT id FROM app_users WHERE id=%s AND role='teacher'",
                    (subject.teacher_id,),
                ).fetchone():
                    raise ValueError("Subject owner must be a teacher")
                conn.execute(
                    """INSERT INTO subjects(id,name,teacher_id,collection,join_code)
                    VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT(id) DO UPDATE SET name=EXCLUDED.name,
                    teacher_id=EXCLUDED.teacher_id,collection=EXCLUDED.collection,
                    join_code=EXCLUDED.join_code""",
                    (
                        subject.id,
                        subject.name,
                        subject.teacher_id,
                        subject.collection,
                        subject.join_code,
                    ),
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
                    """INSERT INTO topics VALUES (%s,%s,%s) ON CONFLICT(id)
                    DO UPDATE SET name=EXCLUDED.name""",
                    (topic.id, topic.subject_id, topic.name),
                )

    def _provision_materials(
        self,
        materials: list[SeedMaterial],
        assets_dir: Path,
        knowledge: KnowledgeService,
    ) -> list[UUID]:
        prepared = self._prepare_materials(materials, assets_dir)
        document_ids = []
        for collection, material, path in prepared:
            result = knowledge.upload_path(
                path,
                collection,
                title=material.title,
            )
            if result.error or result.document is None:
                raise ValueError(
                    f"Could not seed material {material.title}: "
                    f"{result.error or 'unknown ingestion error'}"
                )
            if result.document.status == "failed":
                result.document = knowledge.retry(result.document.id)
            document_ids.append(result.document.id)
        return document_ids

    def _prepare_materials(
        self, materials: list[SeedMaterial], assets_dir: Path
    ) -> list[tuple[str, SeedMaterial, Path]]:
        root = assets_dir.resolve()
        prepared = []
        with self.database.connection() as conn:
            for material in materials:
                row = conn.execute(
                    "SELECT collection FROM subjects WHERE id=%s",
                    (material.subject_id,),
                ).fetchone()
                if row is None:
                    raise ValueError(
                        f"Material subject does not exist: {material.subject_id}"
                    )
                path = (root / material.path).resolve()
                if not path.is_relative_to(root):
                    raise ValueError(
                        "Material path resolves outside the seed directory"
                    )
                if not path.is_file():
                    raise ValueError(f"Material file does not exist: {material.path}")
                prepared.append((row["collection"], material, path))
        return prepared

    def _provision_questions(self, questions: list[SeedQuestion]) -> None:
        with self.database.connection() as conn:
            for question in questions:
                if conn.execute(
                    "SELECT 1 FROM practice_questions WHERE id=%s AND subject_id<>%s",
                    (question.id, question.subject_id),
                ).fetchone():
                    raise ValueError(
                        "Question versions must remain in the same subject"
                    )
                if not conn.execute(
                    "SELECT id FROM topics WHERE id=%s AND subject_id=%s",
                    (question.topic_id, question.subject_id),
                ).fetchone():
                    raise ValueError("Question topic must belong to its subject")
                if not conn.execute(
                    """SELECT d.id FROM documents d
                    JOIN subjects s ON s.collection=d.collection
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
                            "Question version already exists with different content; "
                            "increment version"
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
