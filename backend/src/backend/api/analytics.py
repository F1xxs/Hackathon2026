"""Subject-scoped dashboard aggregates derived from persisted student events."""

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Query, Request, Response
from psycopg import Connection
from psycopg.rows import DictRow
from pydantic import AwareDatetime, BaseModel, BeforeValidator, Field, field_validator

from backend.api.accounts import CurrentUser, subject_access
from backend.core.helpers import ApiError, database, now, paginate
from backend.schemas.tutor import (
    Activity,
    Analytics,
    Dashboard,
    ErrorResponse,
    Insights,
    Page,
    QuestionCluster,
    QuestionStats,
    Tests,
    Topics,
)

router = APIRouter(
    prefix="/api/subjects/{subject_id}",
    tags=["analytics"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 422)},
)


class Period:
    def __init__(self, start: datetime, end: datetime):
        if end <= start:
            raise ApiError(422, "invalid_period", "to must be later than from.")
        self.start, self.end = start, end


def iso_timestamp(value: str) -> str:
    if not isinstance(value, str) or "t" not in value.lower():
        raise ValueError("Use an ISO 8601 timestamp with an explicit UTC offset")
    return value


def period(
    from_: Annotated[
        AwareDatetime, BeforeValidator(iso_timestamp), Query(alias="from")
    ],
    to: Annotated[AwareDatetime, BeforeValidator(iso_timestamp), Query()],
) -> Period:
    return Period(from_, to)


PeriodDep = Annotated[Period, Depends(period)]


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise ApiError(422, "invalid_timezone", "Unknown IANA timezone.") from None


def ratio(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


class Snapshot:
    def __init__(self, conn: Connection[DictRow], subject_id: str, period: Period):
        self.subject_id, self.period, self.updated_at = subject_id, period, now()
        self.topics = {
            r["id"]: r["name"]
            for r in conn.execute(
                "SELECT id,name FROM topics WHERE subject_id=%s", (subject_id,)
            ).fetchall()
        }
        self.messages = conn.execute(
            """SELECT m.*,c.user_id FROM chat_messages m JOIN chats c ON c.id=m.chat_id
            JOIN subjects s ON s.id=c.subject_id
            JOIN app_users u ON u.id=c.user_id AND u.role='student' WHERE c.subject_id=%s AND m.role='user' AND m.created_at>=COALESCE(s.analytics_cleared_before,'-infinity'::timestamptz) AND m.created_at>=%s AND m.created_at<%s""",
            (subject_id, period.start, period.end),
        ).fetchall()
        self.clusters = {
            r["id"]: r
            for r in conn.execute(
                "SELECT q.* FROM question_clusters q JOIN topics t ON t.id=q.topic_id WHERE t.subject_id=%s",
                (subject_id,),
            ).fetchall()
        }
        self.presentations = conn.execute(
            """SELECT p.*,c.user_id FROM test_presentations p JOIN chats c ON c.id=p.chat_id
            JOIN subjects s ON s.id=c.subject_id
            JOIN app_users u ON u.id=c.user_id AND u.role='student' WHERE c.subject_id=%s AND p.presented_at>=COALESCE(s.analytics_cleared_before,'-infinity'::timestamptz) AND p.presented_at<%s ORDER BY p.presented_at,p.id""",
            (subject_id, period.end),
        ).fetchall()
        self.attempts = conn.execute(
            """SELECT a.*,p.chat_id FROM test_attempts a JOIN test_presentations p ON p.id=a.test_id
            JOIN chats c ON c.id=p.chat_id JOIN subjects s ON s.id=c.subject_id
            JOIN app_users u ON u.id=c.user_id AND u.role='student' WHERE c.subject_id=%s AND p.presented_at>=COALESCE(s.analytics_cleared_before,'-infinity'::timestamptz) AND a.submitted_at>=COALESCE(s.analytics_cleared_before,'-infinity'::timestamptz) AND a.submitted_at<%s ORDER BY a.submitted_at,a.id""",
            (subject_id, period.end),
        ).fetchall()
        self.questions = {
            (q["id"], q["version"]): q
            for q in conn.execute(
                "SELECT * FROM practice_questions WHERE subject_id=%s", (subject_id,)
            ).fetchall()
        }
        self.pairs: dict[tuple, dict] = {}
        for p in self.presentations:
            self.pairs.setdefault(
                (p["user_id"], p["question_id"], p["question_version"]), p
            )
        self.pairs = {
            k: p for k, p in self.pairs.items() if p["presented_at"] >= period.start
        }
        self.pair_attempts = defaultdict(list)
        for a in self.attempts:
            self.pair_attempts[
                (a["user_id"], a["question_id"], a["question_version"])
            ].append(a)

    def wrap(self, data: dict) -> dict:
        return {
            "subject_id": self.subject_id,
            "period": {"from": self.period.start, "to": self.period.end},
            "updated_at": self.updated_at,
            "data": data,
        }

    def topic_data(self) -> dict:
        items = []
        for topic_id, name in self.topics.items():
            messages = [
                m
                for m in self.messages
                if m["topic_id"] == topic_id and m["analytics_status"] == "completed"
            ]
            items.append(
                {
                    "topic_id": topic_id,
                    "name": name,
                    "prompt_count": len(messages),
                    "unique_students": len({m["user_id"] for m in messages}),
                }
            )
        return {
            "total_student_prompts": len(self.messages),
            "analyzed_student_prompts": sum(
                m["analytics_status"] == "completed" for m in self.messages
            ),
            "pending_student_prompts": sum(
                m["analytics_status"] == "pending" for m in self.messages
            ),
            "failed_student_prompts": sum(
                m["analytics_status"] == "failed" for m in self.messages
            ),
            "unclassified_student_prompts": sum(
                m["analytics_status"] == "completed" and m["topic_id"] is None
                for m in self.messages
            ),
            "items": sorted(items, key=lambda r: (-r["prompt_count"], r["topic_id"])),
        }

    def cluster_data(self, topic_id: str | None = None) -> list[dict]:
        groups = defaultdict(list)
        for m in self.messages:
            if (
                m["cluster_id"]
                and m["analytics_status"] == "completed"
                and (not topic_id or m["topic_id"] == topic_id)
            ):
                groups[m["cluster_id"]].append(m)
        items = []
        for cluster_id, messages in groups.items():
            c = self.clusters[cluster_id]
            items.append(
                {
                    "cluster_id": cluster_id,
                    "topic_id": c["topic_id"],
                    "topic_name": self.topics[c["topic_id"]],
                    "representative_question": c["representative_question"],
                    "question_count": len(messages),
                    "unique_students": len({m["user_id"] for m in messages}),
                }
            )
        return sorted(items, key=lambda r: (-r["question_count"], r["cluster_id"]))

    def test_stats(self, pairs: dict) -> dict:
        first = [self.pair_attempts[k][0] for k in pairs if self.pair_attempts[k]]
        counts = {
            r: sum(
                a["result"] == r and a["grading_status"] == "completed" for a in first
            )
            for r in ("correct", "incorrect", "partially_correct")
        }
        graded = sum(counts.values())
        return {
            "unique_students_tested": len({k[0] for k in pairs}),
            "presented_count": len(pairs),
            "answered_count": len(first),
            "unanswered_count": len(pairs) - len(first),
            "first_attempt": {
                **{k + "_count": v for k, v in counts.items()},
                "ungraded_count": len(first) - graded,
                "accuracy": ratio(counts["correct"], graded),
            },
        }

    def test_data(self, topic_id: str | None = None) -> dict:
        selected = {
            k: p
            for k, p in self.pairs.items()
            if not topic_id or self.questions[k[1:]]["topic_id"] == topic_id
        }
        by_topic = []
        for tid, name in self.topics.items():
            pairs = {
                k: p
                for k, p in selected.items()
                if self.questions[k[1:]]["topic_id"] == tid
            }
            if pairs:
                by_topic.append(
                    {"topic_id": tid, "topic_name": name, **self.test_stats(pairs)}
                )
        return {
            "summary": self.test_stats(selected),
            "by_topic": sorted(by_topic, key=lambda r: r["topic_id"]),
        }

    def question_data(self, topic_id: str | None = None) -> list[dict]:
        rows = []
        for (qid, version), q in self.questions.items():
            if topic_id and q["topic_id"] != topic_id:
                continue
            pairs = {k: p for k, p in self.pairs.items() if k[1:] == (qid, version)}
            if not pairs:
                continue
            stats = self.test_stats(pairs)
            retried = [k for k in pairs if len(self.pair_attempts[k]) > 1]
            improved = [
                k
                for k in retried
                if self.pair_attempts[k][0]["result"]
                in ("incorrect", "partially_correct")
                and any(
                    a["result"] == "correct" and a["grading_status"] == "completed"
                    for a in self.pair_attempts[k][1:]
                )
            ]
            rows.append(
                {
                    "question_id": qid,
                    "question_version": version,
                    "question_text": q["public"]["question_text"],
                    "topic_id": q["topic_id"],
                    "source": q["public"]["source"],
                    "grading_method": "answer_key"
                    if q["public"]["answer_type"] == "single_choice"
                    else "ai",
                    "unique_students_tested": stats["unique_students_tested"],
                    "answered_students": stats["answered_count"],
                    "unanswered_students": stats["unanswered_count"],
                    "first_attempt": {
                        k.replace("_count", "_students"): v
                        for k, v in stats["first_attempt"].items()
                    },
                    "retry": {
                        "students_retried": len(retried),
                        "students_correct_after_retry": len(improved),
                    },
                }
            )
        return sorted(rows, key=lambda r: (r["question_id"], r["question_version"]))

    def activity(self, bucket: str, tz: str) -> dict:
        z = zone(tz)
        events = [
            (m["created_at"], m["user_id"], m["chat_id"], True) for m in self.messages
        ]
        events += [
            (a["submitted_at"], a["user_id"], a["chat_id"], False)
            for a in self.attempts
            if a["submitted_at"] >= self.period.start
        ]

        def stats(rows):
            return {
                "active_students": len({r[1] for r in rows}),
                "active_chats": len({r[2] for r in rows}),
                "student_prompt_count": sum(r[3] for r in rows),
            }

        def day(dt):
            d = dt.astimezone(z).date()
            return d - timedelta(days=d.weekday()) if bucket == "week" else d

        groups = defaultdict(list)
        for event in events:
            groups[day(event[0])].append(event)
        start = day(self.period.start)
        end = day(self.period.end - timedelta(microseconds=1))
        series = []
        while start <= end:
            series.append({"date": start.isoformat(), **stats(groups[start])})
            start += timedelta(days=7 if bucket == "week" else 1)
        return {
            "timezone": tz,
            "bucket": bucket,
            "summary": stats(events),
            "series": series,
        }


def snapshot(request: Request, user: dict, subject_id: str, p: Period) -> Snapshot:
    with database(request).connection() as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        subject_access(conn, subject_id, user, "teacher")
        return Snapshot(conn, subject_id, p)


def check_topic(s: Snapshot, topic_id: str | None) -> None:
    if topic_id and topic_id not in s.topics:
        raise ApiError(404, "not_found", "Topic not found.")


def insights_data(conn: Connection[DictRow], subject_id: str, p: Period) -> dict:
    conn.execute(
        """INSERT INTO teaching_insights(subject_id,period_from,period_to) VALUES (%s,%s,%s)
        ON CONFLICT DO NOTHING""",
        (subject_id, p.start, p.end),
    )
    row: DictRow | None = conn.execute(
        "SELECT * FROM teaching_insights WHERE subject_id=%s AND period_from=%s AND period_to=%s",
        (subject_id, p.start, p.end),
    ).fetchone()
    assert row is not None
    # Refresh requested summaries after five minutes; errors do not loop on each read.
    if (
        row["status"] != "pending"
        and row["evidence_updated_at"]
        and row["evidence_updated_at"] < now() - timedelta(minutes=5)
    ):
        conn.execute(
            "UPDATE teaching_insights SET status='pending',data=NULL,generated_at=NULL WHERE subject_id=%s AND period_from=%s AND period_to=%s",
            (subject_id, p.start, p.end),
        )
        row = {**row, "status": "pending", "data": None, "generated_at": None}
    return {
        "status": row["status"],
        "generated_at": row["generated_at"],
        "evidence_updated_at": row["evidence_updated_at"],
        **(
            row["data"]
            or {
                "summary": None,
                "topics_needing_attention": [],
                "topics_with_stronger_understanding": [],
                "limitations": [],
            }
        ),
    }


def scope(s: Snapshot, name: str, topic_id: str | None = None) -> str:
    return f"{name}:{s.subject_id}:{s.period.start.isoformat()}:{s.period.end.isoformat()}:{topic_id}"


@router.delete("/analytics", status_code=204)
def clear_analytics(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    before: Annotated[AwareDatetime, BeforeValidator(iso_timestamp), Query()],
) -> Response:
    with database(request).connection() as conn:
        subject_access(conn, subject_id, user, "teacher")
        if before > now():
            raise ApiError(422, "invalid_cutoff", "The cutoff cannot be in the future.")
        # A monotonic cutoff keeps old evidence excluded, including late analysis
        # and answers to tests presented before the cutoff. Chats remain usable.
        conn.execute(
            "UPDATE subjects SET analytics_cleared_before=GREATEST(analytics_cleared_before,%s) WHERE id=%s",
            (before, subject_id),
        )
        # Deleting waits for any summary worker holding these rows, so its
        # result cannot restore a cached summary based on cleared evidence.
        conn.execute("DELETE FROM teaching_insights WHERE subject_id=%s", (subject_id,))
    return Response(status_code=204)


@router.get("/analytics/topics", response_model=Analytics[Topics])
def topics(subject_id: str, request: Request, user: CurrentUser, p: PeriodDep) -> dict:
    s = snapshot(request, user, subject_id, p)
    return s.wrap(s.topic_data())


@router.get(
    "/analytics/question-clusters", response_model=Analytics[Page[QuestionCluster]]
)
def clusters(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
    topic_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    s = snapshot(request, user, subject_id, p)
    check_topic(s, topic_id)
    return s.wrap(
        paginate(
            s.cluster_data(topic_id), limit, cursor, scope(s, "clusters", topic_id)
        )
    )


@router.get("/analytics/tests", response_model=Analytics[Tests])
def tests(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
    topic_id: str | None = None,
) -> dict:
    s = snapshot(request, user, subject_id, p)
    check_topic(s, topic_id)
    return s.wrap(s.test_data(topic_id))


@router.get("/analytics/tests/questions", response_model=Analytics[Page[QuestionStats]])
def test_questions(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
    topic_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> dict:
    s = snapshot(request, user, subject_id, p)
    check_topic(s, topic_id)
    return s.wrap(
        paginate(
            s.question_data(topic_id), limit, cursor, scope(s, "questions", topic_id)
        )
    )


@router.get("/analytics/activity", response_model=Analytics[Activity])
def activity(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
    bucket: Literal["day", "week"] = "day",
    timezone: str = "UTC",
) -> dict:
    s = snapshot(request, user, subject_id, p)
    return s.wrap(s.activity(bucket, timezone))


@router.get("/analytics/insights", response_model=Analytics[Insights])
def insights(
    subject_id: str, request: Request, user: CurrentUser, p: PeriodDep
) -> dict:
    s = snapshot(request, user, subject_id, p)
    with database(request).connection() as conn:
        result = insights_data(conn, subject_id, p)
    return s.wrap(result)


@router.post("/analytics/insights/refresh", response_model=Analytics[Insights])
def refresh_insights(
    subject_id: str, request: Request, user: CurrentUser, p: PeriodDep
) -> dict:
    """Lets a teacher ask for a fresh summary right away instead of waiting
    out the normal stale-retry cooldown, e.g. after a prior attempt failed."""
    s = snapshot(request, user, subject_id, p)
    with database(request).connection() as conn:
        conn.execute(
            """INSERT INTO teaching_insights(subject_id,period_from,period_to,status,data,generated_at)
            VALUES (%s,%s,%s,'pending',NULL,NULL)
            ON CONFLICT (subject_id,period_from,period_to)
            DO UPDATE SET status='pending',data=NULL,generated_at=NULL""",
            (subject_id, p.start, p.end),
        )
        result = insights_data(conn, subject_id, p)
    return s.wrap(result)


@router.get("/dashboard", response_model=Analytics[Dashboard])
def dashboard(
    subject_id: str,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
    bucket: Literal["day", "week"] = "day",
    timezone: str = "UTC",
) -> dict:
    s = snapshot(request, user, subject_id, p)
    activity = s.activity(bucket, timezone)
    with database(request).connection() as conn:
        insights = insights_data(conn, subject_id, p)
    return s.wrap(
        {
            "topics": s.topic_data(),
            "question_clusters": paginate(
                s.cluster_data(), 20, None, scope(s, "clusters")
            ),
            "tests": s.test_data(),
            "activity": activity,
            "insights": insights,
        }
    )


class AssistantTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class AssistantChat(BaseModel):
    """The conversation so far; the client keeps it, the last turn is the question."""

    messages: list[AssistantTurn] = Field(min_length=1, max_length=20)
    timezone: str = "UTC"

    @field_validator("messages")
    @classmethod
    def ends_with_question(cls, value: list[AssistantTurn]) -> list[AssistantTurn]:
        if value[-1].role != "user" or not value[-1].content.strip():
            raise ValueError("The last message must be the teacher's question")
        return value


class AssistantReply(BaseModel):
    content: str


@router.post("/analytics/assistant", response_model=AssistantReply)
def analytics_assistant(
    subject_id: str,
    body: AssistantChat,
    request: Request,
    user: CurrentUser,
    p: PeriodDep,
) -> dict:
    """Teacher-only chat about this subject's aggregated statistics for the period.

    The model sees the same aggregates as the dashboard, never student identities
    or raw conversations. Nothing is stored; the client sends the history.
    """
    zone(body.timezone)
    s = snapshot(request, user, subject_id, p)
    with database(request).connection() as conn:
        subject = conn.execute(
            "SELECT name FROM subjects WHERE id=%s", (subject_id,)
        ).fetchone()
        insights = insights_data(conn, subject_id, p)
    statistics = {
        "topics": s.topic_data(),
        "frequent_questions": s.cluster_data()[:30],
        "tests": s.test_data(),
        "test_questions": s.question_data()[:30],
        "weekly_activity": s.activity("week", body.timezone),
        "ai_summary": insights if insights["status"] == "ready" else None,
    }
    reply = request.app.state.llm.complete(
        "analytics_chat",
        {
            "subject_name": subject["name"] if subject else subject_id,
            "period": {"from": p.start, "to": p.end},
            "statistics": statistics,
            "conversation": [turn.model_dump() for turn in body.messages],
        },
    )
    return {"content": reply.content}
