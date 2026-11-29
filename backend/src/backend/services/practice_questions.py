"""Select verified teacher exercises before generating new practice."""

import hashlib
import re
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ValidationError

from backend.core.helpers import ApiError, uid
from backend.schemas.llm import GeneratedQuestion, TutorReply
from backend.services.llm import LLM


def topic_exists(conn: Connection[DictRow], subject_id: str, topic_id: str) -> None:
    if not conn.execute(
        "SELECT 1 FROM topics WHERE id=%s AND subject_id=%s", (topic_id, subject_id)
    ).fetchone():
        raise ApiError(404, "not_found", "Topic not found.")


def save_question(
    conn: Connection[DictRow],
    subject_id: str,
    question: GeneratedQuestion,
) -> dict:
    topic_exists(conn, subject_id, question.topic_id)
    public = question.model_dump(exclude={"answer_key", "rubric"})
    public["source"] = {
        "type": "ai_generated",
        "material_id": None,
        "title": None,
    }
    row = conn.execute(
        """INSERT INTO practice_questions(id,version,subject_id,topic_id,public,answer_key,rubric)
        VALUES (%s,1,%s,%s,%s,%s,%s) RETURNING *""",
        (
            uid("question"),
            subject_id,
            question.topic_id,
            Jsonb(public),
            question.answer_key,
            question.rubric,
        ),
    ).fetchone()
    assert row is not None
    return row


class ExtractedQuestion(GeneratedQuestion):
    source_chunk_id: str


class ExtractedQuestions(BaseModel):
    questions: list[ExtractedQuestion]


def normalized(text: str) -> str:
    return " ".join(text.split())


def question_key(text: str) -> str:
    return normalized(text).casefold().rstrip(".?!")


def usable_question(text: str) -> bool:
    # Template variables require context that an answer card cannot supply.
    return not re.search(r"<[A-Za-z]+_[\w]+>|\{\{[^}]+\}\}", text)


def previous_questions(conn: Connection[DictRow], chat: dict) -> list[str]:
    rows = conn.execute(
        """SELECT q.public->>'question_text' AS text FROM test_presentations p
        JOIN chats c ON c.id=p.chat_id
        JOIN practice_questions q ON q.id=p.question_id AND q.version=p.question_version
        WHERE c.user_id=%s AND c.subject_id=%s ORDER BY p.presented_at DESC LIMIT 50""",
        (chat["user_id"], chat["subject_id"]),
    ).fetchall()
    result = []
    remaining = 12000
    for row in rows:
        if len(row["text"]) <= remaining:
            result.append(row["text"])
            remaining -= len(row["text"])
    return result


def teacher_questions(
    conn: Connection[DictRow],
    chat: dict,
    payload: dict,
    llm: LLM,
    topic_id: str | None = None,
) -> list[dict]:
    passages = {p["chunk_id"]: p for p in payload.get("passages", [])}
    rows = conn.execute(
        """SELECT q.* FROM practice_questions q
        JOIN subjects s ON s.id=q.subject_id
        JOIN documents d ON d.id::text=q.public->'source'->>'material_id'
            AND d.collection=s.collection AND d.status='ready'
        WHERE q.subject_id=%s AND q.public->'source'->>'type'='course_material'
            AND (%s::text IS NULL OR q.topic_id=%s) AND q.rubric<>''
            AND NOT EXISTS (SELECT 1 FROM test_presentations p WHERE p.chat_id=%s AND p.question_id=q.id)
            AND ((%s::text[] IS NULL AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.document_id=d.id)) OR d.id::text=ANY(%s::text[]))
        ORDER BY q.id,q.version DESC""",
        (
            chat["subject_id"],
            topic_id,
            topic_id,
            chat["id"],
            [p["document_id"] for p in passages.values()] or None,
            [p["document_id"] for p in passages.values()] or None,
        ),
    ).fetchall()
    valid = []
    seen = set()
    previous = {question_key(text) for text in payload.get("previous_questions", [])}
    for row in rows:
        if (
            not usable_question(row["public"]["question_text"])
            or question_key(row["public"]["question_text"]) in previous
        ):
            continue
        if passages and not any(
            p["document_id"] == row["public"]["source"]["material_id"]
            and normalized(row["public"]["question_text"]) in normalized(p["text"])
            for p in passages.values()
        ):
            continue
        try:
            GeneratedQuestion.model_validate(
                {k: v for k, v in row["public"].items() if k != "source"}
                | {"answer_key": row["answer_key"], "rubric": row["rubric"]}
            )
        except ValidationError:
            continue
        if row["id"] not in seen:
            valid.append(row)
            seen.add(row["id"])
    if not passages:
        return valid
    if not payload["topics"]:
        conn.execute(
            "INSERT INTO topics(id,subject_id,name) VALUES (%s,%s,'General practice') ON CONFLICT(subject_id,name) DO NOTHING",
            (uid("topic"), chat["subject_id"]),
        )
        payload["topics"] = conn.execute(
            "SELECT id,name FROM topics WHERE subject_id=%s ORDER BY name",
            (chat["subject_id"],),
        ).fetchall()
    try:
        extracted = ExtractedQuestions.model_validate(
            llm.complete(
                "extract_questions",
                {
                    "subject_name": payload["subject_name"],
                    "conversation": payload["conversation"],
                    "topics": payload["topics"],
                    "requested_topic_id": topic_id,
                    "passages": list(passages.values()),
                    "previous_questions": payload.get("previous_questions", []),
                    "source_images": payload.get("source_images", []),
                },
            )
        )
    except ValidationError:
        raise ApiError(
            502,
            "llm_unavailable",
            "The tutor returned invalid material questions. Retry this request.",
        ) from None
    topic_ids = {t["id"] for t in payload["topics"]}
    seen_text = {normalized(q["public"]["question_text"]) for q in valid}
    seen_text.update(
        normalized(row["text"])
        for row in conn.execute(
            """SELECT q.public->>'question_text' AS text FROM test_presentations p
        JOIN practice_questions q ON q.id=p.question_id AND q.version=p.question_version
        WHERE p.chat_id=%s""",
            (chat["id"],),
        ).fetchall()
    )
    for item in extracted.questions:
        passage = passages.get(item.source_chunk_id)
        if (
            not passage
            or not usable_question(item.question_text)
            or question_key(item.question_text) in previous
            or item.topic_id not in topic_ids
            or (topic_id and item.topic_id != topic_id)
        ):
            continue
        if normalized(item.question_text) in seen_text:
            continue
        text = normalized(passage["text"])
        if (
            not normalized(item.question_text)
            or normalized(item.question_text) not in text
        ):
            continue
        if any(normalized(option.text) not in text for option in item.options):
            continue
        # Deterministic identity prevents repeated extraction from reintroducing an exercise.
        identity = hashlib.sha256(
            (
                chat["subject_id"]
                + passage["document_id"]
                + normalized(item.question_text)
            ).encode()
        ).hexdigest()
        question_id = "material_" + identity
        if question_id in seen:
            continue
        seen.add(question_id)
        seen_text.add(normalized(item.question_text))
        if conn.execute(
            "SELECT 1 FROM test_presentations WHERE chat_id=%s AND question_id=%s",
            (chat["id"], question_id),
        ).fetchone():
            continue
        public = item.model_dump(exclude={"source_chunk_id", "answer_key", "rubric"})
        allowed_images = {image["url"] for image in payload.get("source_images", []) if f"/materials/{passage['document_id']}/" in image["url"]}
        public["image_urls"] = [url for url in item.image_urls if url in allowed_images]
        public["source"] = {
            "type": "course_material",
            "material_id": passage["document_id"],
            "title": passage["title"],
        }
        conn.execute(
            """INSERT INTO practice_questions(id,version,subject_id,topic_id,public,answer_key,rubric)
            VALUES (%s,1,%s,%s,%s,%s,%s) ON CONFLICT(id,version) DO NOTHING""",
            (
                question_id,
                chat["subject_id"],
                item.topic_id,
                Jsonb(public),
                item.answer_key,
                item.rubric,
            ),
        )
        row = conn.execute(
            "SELECT * FROM practice_questions WHERE id=%s AND version=1", (question_id,)
        ).fetchone()
        assert row is not None
        valid.append(row)
    return valid


def chat_questions(
    conn: Connection[DictRow],
    chat: dict,
    reply: TutorReply,
    candidates: list[dict],
    previous: list[str] | None = None,
    image_urls: set[str] | None = None,
) -> list[dict]:
    available = {q["id"]: q for q in candidates}
    selected = []
    seen_text = {question_key(text) for text in previous or []}
    for question_id in reply.teacher_question_ids:
        if question_id not in available:
            raise ApiError(
                502,
                "llm_unavailable",
                "The tutor selected an unavailable question. Retry this request.",
            )
        candidate = available.pop(question_id)
        text = candidate["public"]["question_text"]
        if usable_question(text) and question_key(text) not in seen_text:
            selected.append(candidate)
            seen_text.add(question_key(text))
    for generated in reply.questions:
        generated = generated.model_copy(update={"image_urls": [url for url in generated.image_urls if url in (image_urls or set())]})
        key = question_key(generated.question_text)
        if not usable_question(generated.question_text) or key in seen_text:
            continue
        # A shared topic alone does not make a teacher exercise relevant to this request.
        candidate = next(
            (
                q
                for q in available.values()
                if question_key(q["public"]["question_text"]) == key
            ),
            None,
        )
        if candidate:
            selected.append(available.pop(candidate["id"]))
        else:
            selected.append(save_question(conn, chat["subject_id"], generated))
        seen_text.add(key)
    return selected
