"""Student-owned conversations and durable, idempotent practice attempts."""

import logging
from typing import Annotated, Literal

from anyio import from_thread

from fastapi import APIRouter, Query, Request, Response
from psycopg import Connection
from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import (
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)

from backend.api.accounts import CurrentUser, Input, subject_access
from backend.core.helpers import ApiError, database, generation_lock, paginate, uid
from backend.schemas.knowledge import SearchRequest
from backend.schemas.tutor import (
    Attempt,
    Chat,
    ErrorResponse,
    Message,
    Page,
    PublicQuestion,
    TestDetail,
    TutorResponse,
)
from backend.services.embeddings import EmbeddingError
from backend.services.knowledge import KnowledgeService
from backend.services.llm import LLM
from backend.schemas.llm import GeneratedQuestion, Grade, TutorReply

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api",
    tags=["tutor"],
    responses={
        code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422, 502, 504)
    },
)


class NewChat(Input):
    title: str = Field(default="New chat", min_length=1, max_length=200)
    connection_id: str | None = Field(default=None, min_length=1, max_length=100)


class ReconnectProject(Input):
    connection_id: str = Field(min_length=1, max_length=100)


class NewMessage(Input):
    content: Annotated[
        str, StringConstraints(strip_whitespace=False, min_length=1, max_length=20000)
    ]
    client_message_id: str = Field(min_length=1, max_length=100)

    @field_validator("content")
    @classmethod
    def nonempty_content(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Message must contain text without NUL characters")
        return value


class NewTest(Input):
    client_request_id: str = Field(min_length=1, max_length=100)
    topic_id: str | None = None
    source_preference: Literal["auto", "course_material", "ai_generated"] = "auto"
    # What the student wants practised, e.g. "questions about MQTT QoS".
    request: str | None = Field(default=None, max_length=1000)

    @field_validator("request")
    @classmethod
    def optional_request(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if "\x00" in value:
            raise ValueError("Request must not contain NUL characters")
        return value.strip() or None

    def stored(self) -> dict:
        # Requests without free text keep the payload shape saved before it existed.
        data = self.model_dump()
        if data["request"] is None:
            del data["request"]
        return data


class Answer(Input):
    selected_option_id: str | None = Field(default=None, min_length=1, max_length=100)
    text: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=False, min_length=1, max_length=10000),
        ]
        | None
    ) = None

    @field_validator("text")
    @classmethod
    def nonempty_text(cls, value: str | None) -> str | None:
        if value is not None and (not value.strip() or "\x00" in value):
            raise ValueError("Answer must contain text without NUL characters")
        return value

    @model_validator(mode="after")
    def one_answer(self) -> "Answer":
        if (self.selected_option_id is None) == (self.text is None):
            raise ValueError("Provide exactly one answer field")
        return self


class NewAttempt(Input):
    client_attempt_id: str = Field(min_length=1, max_length=100)
    answer: Answer


def owned_chat(conn: Connection[DictRow], chat_id: str, user: dict) -> dict:
    chat = conn.execute(
        "SELECT * FROM chats WHERE id=%s AND user_id=%s", (chat_id, user["id"])
    ).fetchone()
    if not chat:
        raise ApiError(404, "not_found", "Chat not found.")
    subject_access(conn, chat["subject_id"], user, user["role"])
    return chat


def public_message(row: dict) -> dict:
    return {key: row[key] for key in ("id", "role", "content", "created_at", "test")}


def topic_exists(conn: Connection[DictRow], subject_id: str, topic_id: str) -> None:
    if not conn.execute(
        "SELECT id FROM topics WHERE id=%s AND subject_id=%s", (topic_id, subject_id)
    ).fetchone():
        raise ApiError(404, "not_found", "Topic not found.")


def context(
    conn: Connection[DictRow],
    chat: dict,
    knowledge: KnowledgeService,
    query: str | None = None,
) -> dict:
    """Conversation, subject material and topics for the LLM. Material is
    retrieved for `query` when given, otherwise for the latest student prompt."""
    messages = conn.execute(
        "SELECT role,content FROM chat_messages WHERE chat_id=%s ORDER BY created_at DESC,id DESC LIMIT 30",
        (chat["id"],),
    ).fetchall()
    # Material scope is enforced by the subject's unique collection mapping.
    subject = conn.execute(
        "SELECT name,collection FROM subjects WHERE id=%s", (chat["subject_id"],)
    ).fetchone()
    assert subject is not None
    material = []
    query = query or next(
        (message["content"] for message in messages if message["role"] == "user"),
        chat["title"],
    )
    has_material = conn.execute(
        """SELECT 1 FROM documents d JOIN chunks c ON c.document_id=d.id
        WHERE d.collection=%s AND d.status='ready' LIMIT 1""",
        (subject["collection"],),
    ).fetchone()
    if has_material:
        try:
            bundle = knowledge.retrieve_context(
                SearchRequest(
                    query=query[:4000],
                    collection=subject["collection"],
                    limit=8,
                    max_context_chars=12000,
                    min_score=knowledge.settings.rag_min_score,
                ),
                connection=conn,
            )
            material = [bundle.context] if bundle.context else []
        except EmbeddingError:
            raise ApiError(
                502,
                "llm_unavailable",
                "Subject materials could not be retrieved. Retry this request.",
            ) from None
    # Bound the saved conversation independently of the subject material budget.
    history = []
    remaining = 40000
    for message in messages:
        if remaining <= 0:
            break
        content = message["content"][:remaining]
        history.append({"role": message["role"], "content": content})
        remaining -= len(content)
    topics = conn.execute(
        "SELECT id,name FROM topics WHERE subject_id=%s ORDER BY name",
        (chat["subject_id"],),
    ).fetchall()
    return {
        "subject_name": subject["name"],
        "conversation": list(reversed(history)),
        "materials": material,
        "topics": topics,
    }


def save_question(
    conn: Connection[DictRow], subject_id: str, question: GeneratedQuestion
) -> dict:
    topic_exists(conn, subject_id, question.topic_id)
    public = question.model_dump(exclude={"answer_key", "rubric"})
    public["source"] = {"type": "ai_generated", "material_id": None, "title": None}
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


def present(
    conn: Connection[DictRow],
    chat: dict,
    question: dict,
    request_body: dict,
    client_id: str | None,
) -> dict:
    row = conn.execute(
        """INSERT INTO test_presentations(id,chat_id,question_id,question_version,client_request_id,request)
        VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
        (
            uid("test"),
            chat["id"],
            question["id"],
            question["version"],
            client_id,
            Jsonb(request_body),
        ),
    ).fetchone()
    assert row is not None
    return public_test(row, question)


def public_test(presentation: dict, question: dict) -> dict:
    return {
        **question["public"],
        "test_id": presentation["id"],
        "question_id": question["id"],
        "question_version": question["version"],
        "presented_at": presentation["presented_at"].isoformat(),
    }


def load_test(conn: Connection[DictRow], chat_id: str, test_id: str) -> tuple[dict, dict]:
    presentation = conn.execute(
        "SELECT * FROM test_presentations WHERE id=%s AND chat_id=%s",
        (test_id, chat_id),
    ).fetchone()
    if not presentation:
        raise ApiError(404, "not_found", "Test not found.")
    question = conn.execute(
        "SELECT * FROM practice_questions WHERE id=%s AND version=%s",
        (presentation["question_id"], presentation["question_version"]),
    ).fetchone()
    if not question:
        raise ApiError(404, "not_found", "Test not found.")
    return presentation, question


def attempt_public(row: dict) -> dict:
    return {
        "attempt_id": row["id"],
        **{
            k: row[k]
            for k in (
                "test_id",
                "question_id",
                "question_version",
                "attempt_number",
                "submitted_at",
                "grading_status",
                "result",
                "grading_method",
                "feedback",
            )
        },
    }


def grade_attempt(conn: Connection[DictRow], llm: LLM, question: dict, row: dict) -> dict:
    try:
        if question["public"]["answer_type"] == "single_choice":
            correct = row["answer"]["selected_option_id"] == question["answer_key"]
            grade = Grade(
                result="correct" if correct else "incorrect",
                feedback="Correct. Explain why this answer follows from the rule."
                if correct
                else "Not quite. Revisit the relevant rule and try again.",
            )
        else:
            grade = Grade.model_validate(
                llm.complete(
                    "grade",
                    {
                        "question": question["public"],
                        "rubric": question["rubric"],
                        "answer": row["answer"],
                    },
                )
            )
        graded = conn.execute(
            "UPDATE test_attempts SET grading_status='completed',result=%s,feedback=%s WHERE id=%s RETURNING *",
            (grade.result, grade.feedback, row["id"]),
        ).fetchone()
        assert graded is not None
        return graded
    except (ApiError, ValidationError):
        failed = conn.execute(
            "UPDATE test_attempts SET grading_status='failed' WHERE id=%s RETURNING *",
            (row["id"],),
        ).fetchone()
        assert failed is not None
        return failed


def answer_description(question: dict, answer: dict) -> str:
    if question["public"]["answer_type"] == "single_choice":
        selected_id = answer.get("selected_option_id")
        option = next(
            (o for o in question["public"]["options"] if o["id"] == selected_id),
            None,
        )
        return option["text"] if option else str(selected_id)
    return answer.get("text", "")


def react_to_attempt(
    conn: Connection[DictRow],
    chat: dict,
    llm: LLM,
    knowledge: KnowledgeService,
    question: dict,
    attempt: dict,
) -> None:
    """Lets the tutor (in its configured persona) respond in the chat to the
    student's own answer and whether it was correct — not just the bare
    grading record. Best-effort: a failure here never fails the attempt
    submission itself, since grading already succeeded."""
    try:
        payload = context(conn, chat, knowledge)
        payload["answer_check"] = {
            "question_text": question["public"]["question_text"],
            "student_answer": answer_description(question, attempt["answer"]),
            "result": attempt["result"],
            "feedback": attempt["feedback"],
        }
        reply = TutorReply.model_validate(llm.complete("tutor", payload))
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content,analytics_status) VALUES (%s,%s,'assistant',%s,'completed')",
            (uid("msg"), chat["id"], reply.content),
        )
        conn.execute(
            "UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s", (chat["id"],)
        )
    except (ApiError, ValidationError, EmbeddingError):
        pass


@router.post("/subjects/{subject_id}/chats", status_code=201, response_model=Chat)
def create_chat(
    subject_id: str, body: NewChat, request: Request, user: CurrentUser
) -> dict:
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, user["role"])
        if body.connection_id and not conn.execute(
            "SELECT 1 FROM remote_projects WHERE id=%s AND user_id=%s", (body.connection_id, user["id"])
        ).fetchone():
            raise ApiError(404, "not_found", "Project not found.")
        row = conn.execute(
            "INSERT INTO chats(id,subject_id,user_id,title,connection_id) VALUES (%s,%s,%s,%s,%s) RETURNING id,subject_id,title,created_at,connection_id",
            (uid("chat"), subject_id, user["id"], body.title, body.connection_id),
        ).fetchone()
        assert row is not None
        request.app.state.project_context.update(conn, row, user["id"])
        return row


@router.patch("/chats/{chat_id}/project", response_model=Chat)
def reconnect_project(chat_id: str, body: ReconnectProject, request: Request, user: CurrentUser) -> dict:
    db = database(request)
    with generation_lock(db, "chat:" + chat_id) as conn:
        chat = owned_chat(conn, chat_id, user)
        if not body.connection_id or not conn.execute(
            "SELECT 1 FROM remote_projects WHERE id=%s AND user_id=%s", (body.connection_id, user["id"])
        ).fetchone():
            raise ApiError(404, "not_found", "Project not found.")
        conn.execute("UPDATE chats SET connection_id=%s WHERE id=%s", (body.connection_id, chat_id))
        chat["connection_id"] = body.connection_id
        request.app.state.project_context.update(conn, chat, user["id"])
        conn.commit()
        return chat


@router.get("/subjects/{subject_id}/chats", response_model=Page[Chat])
def list_chats(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, user["role"])
        rows = conn.execute(
            "SELECT id,subject_id,title,created_at,connection_id FROM chats WHERE subject_id=%s AND user_id=%s ORDER BY updated_at DESC,id",
            (subject_id, user["id"]),
        ).fetchall()
    return paginate(rows, limit, cursor, "chats:" + subject_id + ":" + user["id"])


@router.get("/chats/{chat_id}/messages", response_model=Page[Message])
def messages(
    chat_id: str,
    request: Request,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: str | None = None,
) -> dict:
    with database(request).connection() as conn:
        owned_chat(conn, chat_id, user)
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE chat_id=%s ORDER BY created_at,id",
            (chat_id,),
        ).fetchall()
    return paginate(
        [public_message(r) for r in rows], limit, cursor, "messages:" + chat_id
    )


@router.post(
    "/chats/{chat_id}/messages",
    status_code=201,
    response_model=TutorResponse,
    responses={
        200: {
            "model": TutorResponse,
            "description": "Previously completed prompt replay",
        }
    },
)
def send_message(
    chat_id: str,
    body: NewMessage,
    request: Request,
    response: Response,
    user: CurrentUser,
) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn, chat_id, user)
    with generation_lock(db, "chat:" + chat_id) as conn:
        chat = owned_chat(conn, chat_id, user)
        msg = conn.execute(
            "SELECT * FROM chat_messages WHERE chat_id=%s AND client_message_id=%s",
            (chat_id, body.client_message_id),
        ).fetchone()
        if msg and msg["content"] != body.content:
            raise ApiError(
                409,
                "idempotency_conflict",
                "This message ID already has different content.",
            )
        reply = (
            conn.execute(
                "SELECT * FROM chat_messages WHERE reply_to=%s", (msg["id"],)
            ).fetchone()
            if msg
            else None
        )
        if reply:
            response.status_code = 200
        else:
            if not msg:
                msg = conn.execute(
                    "INSERT INTO chat_messages(id,chat_id,role,content,client_message_id,analytics_status) VALUES (%s,%s,'user',%s,%s,%s) RETURNING *",
                    (uid("msg"), chat_id, body.content, body.client_message_id, "pending" if user["role"] == "student" else "completed"),
                ).fetchone()
                conn.execute(
                    "UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s",
                    (chat_id,),
                )
            assert msg is not None
            conn.commit()
            try:
                payload = context(conn, chat, request.app.state.knowledge)
                if chat["connection_id"]:
                    payload["project_events"] = request.app.state.project_context.update(conn, chat, user["id"])
                    conn.commit()
                    result = from_thread.run(
                        request.app.state.project_tutor.reply,
                        chat["connection_id"], user["id"], payload,
                    )
                else:
                    result = request.app.state.llm.complete("tutor", payload)
                generated = TutorReply.model_validate(result)
                request.app.state.project_context.update(conn, chat, user["id"])
                test = None
                if generated.question:
                    question = save_question(
                        conn, chat["subject_id"], generated.question
                    )
                    test = present(conn, chat, question, {}, None)
                reply = conn.execute(
                    "INSERT INTO chat_messages(id,chat_id,role,content,reply_to,test,analytics_status) VALUES (%s,%s,'assistant',%s,%s,%s,'completed') RETURNING *",
                    (uid("msg"), chat_id, generated.content, msg["id"], Jsonb(test)),
                ).fetchone()
                assert reply is not None
                conn.execute(
                    "UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s",
                    (chat_id,),
                )
                conn.commit()
            except (ApiError, ValidationError) as exc:
                logger.warning(
                    "Tutor message failed request_id=%s chat_id=%s project_attached=%s error=%s",
                    getattr(request.state, "request_id", "unknown"), chat_id,
                    bool(chat["connection_id"]),
                    exc.code if isinstance(exc, ApiError) else "response_schema_invalid",
                )
                if isinstance(exc, ValidationError):
                    logger.warning(
                        "Tutor response schema validation failed error_types=%s",
                        [error["type"] for error in exc.errors(include_input=False, include_context=False)],
                    )
                if isinstance(exc, ApiError) and exc.code.startswith("project_"):
                    raise
                status = (
                    exc.status
                    if isinstance(exc, ApiError) and exc.status in (502, 504)
                    else 502
                )
                raise ApiError(
                    status,
                    "llm_timeout" if status == 504 else "llm_unavailable",
                    "The tutor could not respond. Retry this request.",
                    user_message_id=msg["id"],
                ) from None
    assert msg is not None
    assert reply is not None
    return {
        "user_message": public_message(msg),
        "assistant_message": public_message(reply),
        "response_status": "completed",
        "analytics_status": msg["analytics_status"],
    }


@router.post(
    "/chats/{chat_id}/tests",
    status_code=201,
    response_model=PublicQuestion,
    responses={
        200: {
            "model": PublicQuestion,
            "description": "Previously saved presentation replay",
        }
    },
)
def new_test(
    chat_id: str, body: NewTest, request: Request, response: Response, user: CurrentUser
) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn, chat_id, user)
    with generation_lock(db, "chat:" + chat_id) as conn:
        chat = owned_chat(conn, chat_id, user)
        old = conn.execute(
            "SELECT * FROM test_presentations WHERE chat_id=%s AND client_request_id=%s",
            (chat_id, body.client_request_id),
        ).fetchone()
        if old:
            if old["request"] != body.stored():
                raise ApiError(
                    409,
                    "idempotency_conflict",
                    "This request ID already has a different payload.",
                )
            _, old_question = load_test(conn, chat_id, old["id"])
            response.status_code = 200
            return public_test(old, old_question)
        if body.topic_id:
            topic_exists(conn, chat["subject_id"], body.topic_id)
        selected_topic = body.topic_id
        # A free-text request chooses its own subject matter, not the chat's last topic.
        if not selected_topic and not body.request:
            latest = conn.execute(
                "SELECT topic_id FROM chat_messages WHERE chat_id=%s AND topic_id IS NOT NULL ORDER BY created_at DESC LIMIT 1",
                (chat_id,),
            ).fetchone()
            selected_topic = latest["topic_id"] if latest else None
        question: dict | None = None
        if body.source_preference == "course_material" or (
            body.source_preference == "auto" and not body.request
        ):
            question = conn.execute(
                """SELECT q.* FROM practice_questions q
                JOIN subjects s ON s.id=q.subject_id
                JOIN documents d ON d.id::text=q.public->'source'->>'material_id'
                    AND d.collection=s.collection AND d.status='ready'
                WHERE q.subject_id=%s AND q.public->'source'->>'type'='course_material'
                    AND (%s::text IS NULL OR q.topic_id=%s)
                    AND q.rubric<>''
                    AND ((q.public->>'answer_type'='free_text' AND q.public->'options'='[]'::jsonb)
                        OR (q.public->>'answer_type'='single_choice' AND EXISTS (
                            SELECT 1 FROM jsonb_array_elements(q.public->'options') option
                            WHERE option->>'id'=q.answer_key)))
                ORDER BY q.id,q.version DESC LIMIT 1""",
                (chat["subject_id"], selected_topic, selected_topic),
            ).fetchone()
        if not question and body.source_preference == "course_material":
            raise ApiError(
                404,
                "question_unavailable",
                "No suitable material question is available.",
            )
        if not question:
            knowledge = request.app.state.knowledge
            payload = context(conn, chat, knowledge, body.request)
            # A first practice request may precede asynchronous topic discovery.
            if not payload["topics"]:
                conn.execute(
                    "INSERT INTO topics(id,subject_id,name) VALUES (%s,%s,%s) ON CONFLICT(subject_id,name) DO NOTHING",
                    (uid("topic"), chat["subject_id"], "General practice"),
                )
                payload = context(conn, chat, knowledge, body.request)
            payload["requested_topic_id"] = selected_topic
            if body.request:
                payload["student_request"] = body.request
            try:
                generated = GeneratedQuestion.model_validate(
                    request.app.state.llm.complete("question", payload)
                )
                if selected_topic and generated.topic_id != selected_topic:
                    raise ValueError("Wrong topic")
                question = save_question(conn, chat["subject_id"], generated)
            except (ValidationError, ValueError):
                raise ApiError(
                    502,
                    "llm_unavailable",
                    "The tutor returned an invalid practice question.",
                ) from None
            except ApiError as exc:
                if exc.status in (502, 504):
                    raise
                raise ApiError(
                    502,
                    "llm_unavailable",
                    "The tutor returned an invalid practice question.",
                ) from None
        result = present(conn, chat, question, body.stored(), body.client_request_id)
        conn.execute(
            "INSERT INTO chat_messages(id,chat_id,role,content,test,analytics_status) VALUES (%s,%s,'assistant',%s,%s,'completed')",
            (uid("msg"), chat_id, result["question_text"], Jsonb(result)),
        )
        conn.execute(
            "UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s", (chat_id,)
        )
        conn.commit()
        return result


@router.get("/chats/{chat_id}/tests/{test_id}", response_model=TestDetail)
def test_detail(
    chat_id: str, test_id: str, request: Request, user: CurrentUser
) -> dict:
    with database(request).connection() as conn:
        owned_chat(conn, chat_id, user)
        presentation, question = load_test(conn, chat_id, test_id)
        attempts = conn.execute(
            "SELECT * FROM test_attempts WHERE test_id=%s ORDER BY submitted_at,id",
            (test_id,),
        ).fetchall()
    return {
        "test": public_test(presentation, question),
        "attempts": [attempt_public(a) for a in attempts],
    }


@router.post(
    "/chats/{chat_id}/tests/{test_id}/attempts",
    status_code=201,
    response_model=Attempt,
    responses={
        200: {"model": Attempt, "description": "Previously saved attempt replay"},
        202: {
            "model": Attempt,
            "description": "Saved attempt with unfinished or failed grading",
        },
    },
)
def submit_attempt(
    chat_id: str,
    test_id: str,
    body: NewAttempt,
    request: Request,
    response: Response,
    user: CurrentUser,
) -> dict:
    db = database(request)
    with db.connection() as conn:
        owned_chat(conn, chat_id, user)
        _presentation, question = load_test(conn, chat_id, test_id)
    with generation_lock(
        db,
        "attempt:" + user["id"] + ":" + question["id"] + ":" + str(question["version"]),
    ) as conn:
        chat = owned_chat(conn, chat_id, user)
        row = conn.execute(
            "SELECT * FROM test_attempts WHERE test_id=%s AND client_attempt_id=%s",
            (test_id, body.client_attempt_id),
        ).fetchone()
        answer = body.answer.model_dump(exclude_none=True)
        if row:
            if row["answer"] != answer:
                raise ApiError(
                    409,
                    "idempotency_conflict",
                    "This attempt ID already has a different answer.",
                )
            response.status_code = 200
            return attempt_public(row)
        single = question["public"]["answer_type"] == "single_choice"
        if (
            single
            and (
                body.answer.selected_option_id
                not in [o["id"] for o in question["public"]["options"]]
            )
            or not single
            and body.answer.text is None
        ):
            raise ApiError(
                422,
                "invalid_answer",
                "Answer does not match the question type or options.",
            )
        number_row = conn.execute(
            "SELECT coalesce(max(attempt_number),0)+1 AS n FROM test_attempts WHERE user_id=%s AND question_id=%s AND question_version=%s",
            (user["id"], question["id"], question["version"]),
        ).fetchone()
        assert number_row is not None
        number = number_row["n"]
        row = conn.execute(
            """INSERT INTO test_attempts(id,test_id,user_id,question_id,question_version,client_attempt_id,answer,attempt_number,grading_method)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (
                uid("attempt"),
                test_id,
                user["id"],
                question["id"],
                question["version"],
                body.client_attempt_id,
                Jsonb(answer),
                number,
                "answer_key" if single else "ai",
            ),
        ).fetchone()
        assert row is not None
        conn.execute(
            "UPDATE chats SET updated_at=clock_timestamp() WHERE id=%s", (chat_id,)
        )
        conn.commit()
        row = grade_attempt(conn, request.app.state.llm, question, row)
        conn.commit()
        if row["grading_status"] == "completed":
            react_to_attempt(
                conn,
                chat,
                request.app.state.llm,
                request.app.state.knowledge,
                question,
                row,
            )
            conn.commit()
        else:
            response.status_code = 202
        return attempt_public(row)
