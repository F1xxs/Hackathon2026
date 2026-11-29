import json
import logging
from time import monotonic
from typing import Literal, overload

from pydantic import BaseModel, ValidationError

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.prompts import LLMTask, instructions_for
from backend.schemas.material_review import MaterialReviewReply
from backend.schemas.llm import (
    AnalyticsReply,
    Classification,
    ExtractedQuestions,
    GeneratedQuestion,
    Grade,
    InsightText,
    TutorReply,
)
from backend.services.llm_contracts import (
    MAX_LLM_VALIDATION_REPAIRS,
    TASK_CONTRACTS,
)
from backend.services.llm_transport import LLMTransport
from backend.services.structured_output import StructuredOutput


logger = logging.getLogger(__name__)


class LLM:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: LLMTransport | None = None,
        structured_output: StructuredOutput | None = None,
    ):
        self.settings = settings
        self.transport = transport or LLMTransport(settings)
        self.structured_output = structured_output or StructuredOutput()

    def close(self) -> None:
        self.transport.close()

    @overload
    def complete(
        self, task: Literal["material_review"], payload: dict
    ) -> MaterialReviewReply: ...

    @overload
    def complete(self, task: Literal["tutor"], payload: dict) -> TutorReply: ...

    @overload
    def complete(
        self, task: Literal["question"], payload: dict
    ) -> GeneratedQuestion: ...

    @overload
    def complete(self, task: Literal["grade"], payload: dict) -> Grade: ...

    @overload
    def complete(self, task: Literal["classify"], payload: dict) -> Classification: ...

    @overload
    def complete(self, task: Literal["insights"], payload: dict) -> InsightText: ...

    @overload
    def complete(
        self, task: Literal["extract_questions"], payload: dict
    ) -> ExtractedQuestions: ...

    @overload
    def complete(
        self, task: Literal["analytics_chat"], payload: dict
    ) -> AnalyticsReply: ...

    def complete(self, task: LLMTask, payload: dict) -> BaseModel:
        contract = TASK_CONTRACTS[task]
        persona = self.settings.tutor_persona
        if task == "tutor" and payload.get("tutor_persona") == "yoda":
            persona = "yoda"
        messages = [
            {
                "role": "system",
                "content": instructions_for(task, persona),
            },
            {"role": "user", "content": json.dumps(payload, default=str)},
        ]
        response_format = self.structured_output.response_format(contract.output_model)
        deadline = (
            monotonic() + self.settings.material_review_timeout_seconds
            if task == "material_review"
            else None
        )
        for attempt in range(MAX_LLM_VALIDATION_REPAIRS + 1):
            content = self.transport.complete(
                messages,
                response_format=response_format,
                max_tokens=contract.max_tokens,
                task=task,
                deadline=deadline,
            )
            try:
                return self.structured_output.validate(content, contract.output_model)
            except ValidationError as error:
                fields = [
                    list(item["loc"])
                    for item in error.errors(include_input=False, include_context=False)
                ]
                logger.warning(
                    "LLM structured response invalid task=%s attempt=%s fields=%s",
                    task,
                    attempt + 1,
                    fields,
                )
                if attempt >= MAX_LLM_VALIDATION_REPAIRS:
                    raise ApiError(
                        502,
                        "llm_unavailable",
                        "The tutor is temporarily unavailable. Retry this request.",
                    ) from None
                messages.extend(
                    [
                        {"role": "assistant", "content": content},
                        {
                            "role": "user",
                            "content": self.structured_output.repair_prompt(error),
                        },
                    ]
                )
        raise AssertionError("Unreachable completion retry state")
