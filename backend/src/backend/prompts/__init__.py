from typing import Literal

from backend.prompts.analytics import CLASSIFY, INSIGHTS
from backend.prompts.assessment import EXTRACT_QUESTIONS, GRADE, QUESTION
from backend.prompts.tutoring import TUTOR

LLMTask = Literal["tutor", "question", "grade", "classify", "insights", "extract_questions"]

INSTRUCTIONS: dict[LLMTask, str] = {"extract_questions": EXTRACT_QUESTIONS, "tutor": TUTOR, "question": QUESTION, "grade": GRADE, "classify": CLASSIFY, "insights": INSIGHTS}
