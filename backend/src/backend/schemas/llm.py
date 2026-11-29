from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Option(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=2000)


class GeneratedQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    topic_id: str
    question_text: str = Field(min_length=1, max_length=5000)
    answer_type: Literal["single_choice", "free_text"]
    options: list[Option] = Field(default_factory=list, max_length=10)
    answer_key: str | None = None
    rubric: str = Field(min_length=1, max_length=5000)
    image_urls: list[str] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def valid_answer(self) -> "GeneratedQuestion":
        ids = [o.id for o in self.options]
        if self.answer_type == "single_choice" and (
            len(ids) < 2 or len(ids) != len(set(ids)) or self.answer_key not in ids
        ):
            raise ValueError("Invalid answer key or options")
        if self.answer_type == "free_text" and self.options:
            raise ValueError("Free text questions cannot have options")
        return self


class TutorReply(BaseModel):
    teacher_question_ids: list[str] = Field(default_factory=list)
    content: str = Field(min_length=1, max_length=20000)
    questions: list[GeneratedQuestion] = Field(default_factory=list)


class Grade(BaseModel):
    result: Literal["correct", "incorrect", "partially_correct"]
    feedback: str = Field(min_length=1, max_length=5000)


class Classification(BaseModel):
    topic_name: str | None = Field(default=None, max_length=150)
    representative_question: str | None = Field(default=None, max_length=500)


class InsightItem(BaseModel):
    topic_id: str
    observation: str = Field(min_length=1, max_length=2000)
    suggested_action: str | None = Field(default=None, max_length=2000)


class InsightText(BaseModel):
    summary: str = Field(min_length=1, max_length=5000)
    topics_needing_attention: list[InsightItem] = Field(
        default_factory=list, max_length=20
    )
    topics_with_stronger_understanding: list[InsightItem] = Field(
        default_factory=list, max_length=20
    )
