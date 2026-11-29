"""Database-backed analysis queue; row locks recover automatically after a crash."""

import logging
from threading import Event, Thread
from typing import Any

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from backend.api.analytics import Period, Snapshot
from backend.api.conversations import grade_attempt
from backend.core.helpers import ApiError, now, uid
from backend.db.database import Database
from backend.services.llm import LLM
from backend.schemas.llm import Classification, InsightText

logger = logging.getLogger(__name__)


class TutorWorker:
    def __init__(self, database: Database, llm: LLM):
        self.database, self.llm = database, llm
        self.stop = Event()
        self.thread = Thread(target=self.run, daemon=True, name="tutor-analysis")

    def start(self) -> None:
        self.thread.start()

    def close(self) -> None:
        self.stop.set()
        self.thread.join()

    def run(self) -> None:
        while not self.stop.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("Tutor worker cycle failed")
            self.stop.wait(1)

    def run_once(self) -> None:
        self.classify_one()
        self.grade_one()
        self.summarize_one()

    def classify_one(self) -> None:
        with self.database.connection() as conn:
            row = conn.execute("""SELECT m.*,c.subject_id FROM chat_messages m JOIN chats c ON c.id=m.chat_id
                JOIN app_users u ON u.id=c.user_id AND u.role='student' WHERE m.role='user' AND m.analytics_status='pending' ORDER BY m.created_at
                LIMIT 1 FOR UPDATE OF m SKIP LOCKED""").fetchone()
            if not row:
                return
            topics = conn.execute(
                "SELECT name FROM topics WHERE subject_id=%s", (row["subject_id"],)
            ).fetchall()
            clusters = conn.execute(
                "SELECT q.representative_question,t.name AS topic_name FROM question_clusters q JOIN topics t ON t.id=q.topic_id WHERE t.subject_id=%s LIMIT 200",
                (row["subject_id"],),
            ).fetchall()
            try:
                result = Classification.model_validate(
                    self.llm.complete(
                        "classify",
                        {
                            "prompt": row["content"],
                            "existing_topics": topics,
                            "existing_clusters": clusters,
                        },
                    )
                )
                tid, cid = None, None
                if result.topic_name and result.topic_name.strip():
                    name = result.topic_name.strip()
                    existing = conn.execute(
                        "SELECT id FROM topics WHERE subject_id=%s AND lower(name)=lower(%s)",
                        (row["subject_id"], name),
                    ).fetchone()
                    if existing:
                        tid = existing["id"]
                    else:
                        new_topic = conn.execute(
                            "INSERT INTO topics VALUES (%s,%s,%s) ON CONFLICT(subject_id,name) DO UPDATE SET name=EXCLUDED.name RETURNING id",
                            (uid("topic"), row["subject_id"], name),
                        ).fetchone()
                        assert new_topic is not None
                        tid = new_topic["id"]
                    if (
                        result.representative_question
                        and result.representative_question.strip()
                    ):
                        new_cluster = conn.execute(
                            """INSERT INTO question_clusters VALUES (%s,%s,%s)
                            ON CONFLICT(topic_id,representative_question) DO UPDATE SET representative_question=EXCLUDED.representative_question RETURNING id""",
                            (
                                uid("cluster"),
                                tid,
                                result.representative_question.strip(),
                            ),
                        ).fetchone()
                        assert new_cluster is not None
                        cid = new_cluster["id"]
                conn.execute(
                    "UPDATE chat_messages SET analytics_status='completed',topic_id=%s,cluster_id=%s WHERE id=%s",
                    (tid, cid, row["id"]),
                )
            except (ApiError, ValidationError):
                conn.execute(
                    "UPDATE chat_messages SET analytics_status='failed' WHERE id=%s",
                    (row["id"],),
                )

    def grade_one(self) -> None:
        with self.database.connection() as conn:
            # Pending rows are left behind only if the request process crashed
            # before grading. The same advisory lock prevents racing the request.
            row = conn.execute(
                "SELECT * FROM test_attempts WHERE grading_status='pending' ORDER BY submitted_at LIMIT 1 FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if not row:
                return
            presentation = conn.execute(
                "SELECT chat_id FROM test_presentations WHERE id=%s", (row["test_id"],)
            ).fetchone()
            if not presentation:
                return
            chat_lock = conn.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked",
                ("chat:" + presentation["chat_id"],),
            ).fetchone()
            if not chat_lock or not chat_lock["locked"]:
                return
            key = (
                "attempt:"
                + row["user_id"]
                + ":"
                + row["question_id"]
                + ":"
                + str(row["question_version"])
            )
            lock = conn.execute(
                "SELECT pg_try_advisory_xact_lock(hashtextextended(%s,0)) AS locked",
                (key,),
            ).fetchone()
            assert lock is not None
            if not lock["locked"]:
                return
            question = conn.execute(
                "SELECT * FROM practice_questions WHERE id=%s AND version=%s",
                (row["question_id"], row["question_version"]),
            ).fetchone()
            if not question:
                return
            grade_attempt(conn, self.llm, question, row)

    def summarize_one(self) -> None:
        with self.database.connection() as conn:
            row = conn.execute(
                "SELECT * FROM teaching_insights WHERE status='pending' ORDER BY period_from LIMIT 1 FOR UPDATE SKIP LOCKED"
            ).fetchone()
            if not row:
                return
            s = Snapshot(
                conn, row["subject_id"], Period(row["period_from"], row["period_to"])
            )
            stats = s.test_data()["by_topic"]
            clusters = s.cluster_data()
            evidence = {}
            for tid, name in s.topics.items():
                test = next((x for x in stats if x["topic_id"] == tid), None)
                related = [x for x in clusters if x["topic_id"] == tid]
                relevant_messages = [
                    m for m in s.messages if m["topic_id"] == tid and m["cluster_id"]
                ]
                if not test and not related:
                    continue
                evidence[tid] = {
                    "topic_name": name,
                    "evidence": {
                        "question_cluster_ids": [x["cluster_id"] for x in related],
                        "cluster_question_count": sum(
                            x["question_count"] for x in related
                        ),
                        "cluster_unique_students": len(
                            {m["user_id"] for m in relevant_messages}
                        ),
                        "graded_first_answers": sum(
                            test["first_attempt"][k]
                            for k in (
                                "correct_count",
                                "incorrect_count",
                                "partially_correct_count",
                            )
                        )
                        if test
                        else 0,
                        "first_attempt_accuracy": test["first_attempt"]["accuracy"]
                        if test
                        else None,
                        "unique_students_tested": test["unique_students_tested"]
                        if test
                        else 0,
                    },
                }
            data: dict[str, Any] = {
                "summary": None,
                "topics_needing_attention": [],
                "topics_with_stronger_understanding": [],
                "limitations": [
                    "Results represent participating students.",
                    "Different question difficulty can affect topic comparisons.",
                    "These signals do not directly measure teaching quality.",
                ],
            }
            status = "insufficient_data"
            if evidence:
                try:
                    result = InsightText.model_validate(
                        self.llm.complete("insights", {"topics": evidence})
                    )
                    data["summary"] = result.summary
                    for key in (
                        "topics_needing_attention",
                        "topics_with_stronger_understanding",
                    ):
                        for item in getattr(result, key):
                            if item.topic_id not in evidence:
                                raise ValueError("Unknown topic in insight")
                            data[key].append(
                                {
                                    **item.model_dump(exclude_none=True),
                                    **evidence[item.topic_id],
                                }
                            )
                    status = "ready"
                except (ApiError, ValidationError, ValueError):
                    status = "failed"
                    data.update(
                        summary=None,
                        topics_needing_attention=[],
                        topics_with_stronger_understanding=[],
                    )
            else:
                data["limitations"].append(
                    "No analyzed questions or presented tests in this period."
                )
            conn.execute(
                """UPDATE teaching_insights SET status=%s,data=%s,generated_at=%s,evidence_updated_at=%s
                WHERE subject_id=%s AND period_from=%s AND period_to=%s""",
                (
                    status,
                    Jsonb(data),
                    now() if status == "ready" else None,
                    s.updated_at,
                    row["subject_id"],
                    row["period_from"],
                    row["period_to"],
                ),
            )
