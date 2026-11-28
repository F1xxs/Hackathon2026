from typing import Literal

from backend.prompts.analytics import CLASSIFY, INSIGHTS
from backend.prompts.assessment import GRADE, QUESTION
from backend.prompts.tutoring import TUTOR

LLMTask = Literal["tutor", "question", "grade", "classify", "insights"]

INSTRUCTIONS: dict[LLMTask, str] = {"tutor": TUTOR, "question": QUESTION, "grade": GRADE, "classify": CLASSIFY, "insights": INSIGHTS}
