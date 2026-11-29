from dataclasses import dataclass

from pydantic import BaseModel

from backend.prompts import LLMTask
from backend.schemas.llm import (
    Classification,
    ExtractedQuestions,
    GeneratedQuestion,
    Grade,
    InsightText,
    TutorReply,
)


MAX_LLM_VALIDATION_REPAIRS = 1
TUTOR_MAX_TOKENS = 8_192
QUESTION_MAX_TOKENS = 4_096
GRADE_MAX_TOKENS = 1_024
CLASSIFICATION_MAX_TOKENS = 1_024
INSIGHTS_MAX_TOKENS = 2_048
EXTRACTION_MAX_TOKENS = 8_192


@dataclass(frozen=True)
class LLMTaskContract:
    output_model: type[BaseModel]
    max_tokens: int


TASK_CONTRACTS: dict[LLMTask, LLMTaskContract] = {
    "tutor": LLMTaskContract(TutorReply, TUTOR_MAX_TOKENS),
    "question": LLMTaskContract(GeneratedQuestion, QUESTION_MAX_TOKENS),
    "grade": LLMTaskContract(Grade, GRADE_MAX_TOKENS),
    "classify": LLMTaskContract(Classification, CLASSIFICATION_MAX_TOKENS),
    "insights": LLMTaskContract(InsightText, INSIGHTS_MAX_TOKENS),
    "extract_questions": LLMTaskContract(ExtractedQuestions, EXTRACTION_MAX_TOKENS),
}
