"""Public tutor contracts. Private credentials, answer keys and rubrics stay internal."""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.schemas.llm import Option


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any]


class ErrorResponse(BaseModel):
    error: ErrorBody


class User(BaseModel):
    id: str
    email: str
    display_name: str
    role: Literal["student", "teacher"]


class RegisteredUser(BaseModel):
    user: User


class Session(BaseModel):
    expires_at: datetime
    csrf_token: str


class AuthenticatedUser(RegisteredUser):
    session: Session


class Teacher(BaseModel):
    id: str
    display_name: str


class Subject(BaseModel):
    id: str
    name: str
    teacher: Teacher


class SubjectWithCode(Subject):
    join_code: str


class Page[T](BaseModel):
    items: list[T]
    next_cursor: str | None


class Chat(BaseModel):
    id: str
    subject_id: str
    title: str
    created_at: datetime
    connection_id: str | None = None
    source_document_ids: list[UUID] | None = Field(
        default=None,
        description="Default source IDs for questions without an override; null uses all subject sources, [] uses none.",
    )


class ChatSources(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_document_ids: list[UUID] | None = Field(
        max_length=100,
        description="Replace the conversation's default source IDs. Individual questions may override this. Null uses all subject sources; [] uses none. Changing this default resets LLM context while preserving saved messages.",
    )


class QuestionSource(BaseModel):
    type: Literal["course_material", "ai_generated"]
    material_id: str | None
    title: str | None


class PublicQuestion(BaseModel):
    test_id: str
    question_id: str
    question_version: int
    topic_id: str
    question_text: str
    answer_type: Literal["single_choice", "free_text"]
    options: list[Option]
    source: QuestionSource
    presented_at: datetime
    source_document_ids: list[UUID] | None = None


class Message(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    content: str
    created_at: datetime
    test: PublicQuestion | None
    source_document_ids: list[UUID] | None = Field(
        default=None,
        description="Effective allowed sources for this message; null means all subject sources.",
    )


class TutorResponse(BaseModel):
    user_message: Message
    assistant_message: Message
    response_status: Literal["completed"]
    analytics_status: Literal["pending", "completed", "failed"]


class Attempt(BaseModel):
    attempt_id: str
    test_id: str
    question_id: str
    question_version: int
    attempt_number: int
    submitted_at: datetime
    grading_status: Literal["pending", "completed", "failed"]
    result: Literal["correct", "incorrect", "partially_correct"] | None
    grading_method: Literal["answer_key", "ai"]
    feedback: str | None


class TestDetail(BaseModel):
    test: PublicQuestion
    attempts: list[Attempt]


class PeriodRange(BaseModel):
    from_: datetime = Field(alias="from")
    to: datetime


class Analytics[T](BaseModel):
    subject_id: str
    period: PeriodRange
    updated_at: datetime
    data: T


class TopicCount(BaseModel):
    topic_id: str
    name: str
    prompt_count: int
    unique_students: int


class Topics(BaseModel):
    total_student_prompts: int
    analyzed_student_prompts: int
    pending_student_prompts: int
    failed_student_prompts: int
    unclassified_student_prompts: int
    items: list[TopicCount]


class QuestionCluster(BaseModel):
    cluster_id: str
    topic_id: str
    topic_name: str
    representative_question: str
    question_count: int
    unique_students: int


class FirstAttempt(BaseModel):
    correct_count: int
    incorrect_count: int
    partially_correct_count: int
    ungraded_count: int
    accuracy: float | None


class TestSummary(BaseModel):
    unique_students_tested: int
    presented_count: int
    answered_count: int
    unanswered_count: int
    first_attempt: FirstAttempt


class TopicTests(TestSummary):
    topic_id: str
    topic_name: str


class Tests(BaseModel):
    summary: TestSummary
    by_topic: list[TopicTests]


class FirstAnswer(BaseModel):
    correct_students: int
    incorrect_students: int
    partially_correct_students: int
    ungraded_students: int
    accuracy: float | None


class RetryCounts(BaseModel):
    students_retried: int
    students_correct_after_retry: int


class QuestionStats(BaseModel):
    question_id: str
    question_version: int
    question_text: str
    topic_id: str
    source: QuestionSource
    grading_method: Literal["answer_key", "ai"]
    unique_students_tested: int
    answered_students: int
    unanswered_students: int
    first_attempt: FirstAnswer
    retry: RetryCounts


class ActivityCounts(BaseModel):
    active_students: int
    active_chats: int
    student_prompt_count: int


class ActivityBucket(ActivityCounts):
    date: date


class Activity(BaseModel):
    timezone: str
    bucket: Literal["day", "week"]
    summary: ActivityCounts
    series: list[ActivityBucket]


class Evidence(BaseModel):
    question_cluster_ids: list[str]
    cluster_question_count: int
    cluster_unique_students: int
    graded_first_answers: int
    first_attempt_accuracy: float | None
    unique_students_tested: int


class InsightTopic(BaseModel):
    topic_id: str
    topic_name: str
    observation: str
    suggested_action: str | None = None
    evidence: Evidence


class Insights(BaseModel):
    status: Literal["pending", "ready", "insufficient_data", "failed"]
    generated_at: datetime | None
    evidence_updated_at: datetime | None
    summary: str | None
    topics_needing_attention: list[InsightTopic]
    topics_with_stronger_understanding: list[InsightTopic]
    limitations: list[str]


class Dashboard(BaseModel):
    topics: Topics
    question_clusters: Page[QuestionCluster]
    tests: Tests
    activity: Activity
    insights: Insights
