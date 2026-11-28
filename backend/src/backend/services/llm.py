"""Server-side JSON chat-completion adapter. No fake answers when unconfigured."""

import logging
import json

import httpx

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.prompts import INSTRUCTIONS, LLMTask
from backend.prompts.tutoring import tutor_instructions


logger = logging.getLogger(__name__)


class LLM:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = httpx.Client(
            timeout=settings.llm_timeout_seconds, follow_redirects=False
        )

    def close(self) -> None:
        self.client.close()

    def complete(self, task: LLMTask, payload: dict) -> dict:
        if (
            not self.settings.llm_model
            or not self.settings.llm_api_key.get_secret_value()
        ):
            raise ApiError(
                502,
                "llm_unavailable",
                "Configure the LLM model and API key before using the tutor.",
            )
        stage = "provider_request"
        try:
            response = self.client.post(
                self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                headers={
                    "Authorization": "Bearer "
                    + self.settings.llm_api_key.get_secret_value()
                },
                json={
                    "model": self.settings.llm_model,
                    "messages": [
                        {"role": "system", "content": tutor_instructions(self.settings.tutor_persona) if task == "tutor" else INSTRUCTIONS[task]},
                        {"role": "user", "content": json.dumps(payload, default=str)},
                    ],
                    "response_format": {"type": "json_object"},
                },
            )
            response.raise_for_status()
            stage = "response_parsing"
            result = json.loads(response.json()["choices"][0]["message"]["content"])
            if not isinstance(result, dict):
                raise TypeError("Object required")
            return result
        except httpx.TimeoutException:
            logger.warning("Tutor provider timed out stage=%s", stage)
            raise ApiError(
                504, "llm_timeout", "The tutor timed out. Retry this request."
            ) from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            logger.warning(
                "Tutor completion failed stage=%s exception=%s provider_status=%s",
                stage, type(exc).__name__, status,
            )
            raise ApiError(
                502,
                "llm_unavailable",
                "The tutor is temporarily unavailable. Retry this request.",
            ) from None
