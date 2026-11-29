import json
import logging
from time import monotonic

import httpx

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.prompts import LLMTask


logger = logging.getLogger(__name__)
SCHEMA_UNSUPPORTED_MARKERS = (
    "json_schema",
    "json schema",
    "response_format",
    "structured output",
)


class LLMTransport:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = httpx.Client(
            timeout=settings.llm_timeout_seconds, follow_redirects=False
        )
        self._json_schema_supported: bool | None = None

    def close(self) -> None:
        self.client.close()

    def complete(
        self,
        messages: list[dict],
        *,
        response_format: dict,
        max_tokens: int,
        task: LLMTask | None = None,
        deadline: float | None = None,
    ) -> str:
        self._ensure_configured(task)
        request_messages = messages
        request_format = response_format
        strict_schema = response_format.get("type") == "json_schema"
        # Some compatible providers accept json_schema while silently ignoring it.
        # Reviews use portable JSON mode with the schema in the system instructions.
        if strict_schema and (
            task == "material_review" or self._json_schema_supported is False
        ):
            request_messages, request_format = self._json_object_fallback(
                messages, response_format
            )

        stage = "provider_request"
        try:
            response = self._post(
                request_messages,
                request_format,
                max_tokens,
                task=task,
                deadline=deadline,
            )
            if request_format.get(
                "type"
            ) == "json_schema" and self._schema_format_rejected(response):
                logger.info(
                    "LLM provider rejected json_schema; using json_object fallback"
                )
                self._json_schema_supported = False
                request_messages, request_format = self._json_object_fallback(
                    messages, response_format
                )
                response = self._post(
                    request_messages,
                    request_format,
                    max_tokens,
                    task=task,
                    deadline=deadline,
                )
            elif request_format.get("type") == "json_schema" and response.is_success:
                self._json_schema_supported = True

            response.raise_for_status()
            stage = "response_parsing"
            choice = response.json()["choices"][0]
            if choice.get("finish_reason") == "length":
                logger.warning(
                    "LLM response exhausted output allowance task=%s model=%s max_tokens=%s",
                    task,
                    self._model(task),
                    max_tokens,
                )
                raise ApiError(
                    502,
                    "llm_incomplete",
                    "The model exhausted its output allowance before finishing the response.",
                )
            content = choice["message"]["content"]
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty model response")
            return content
        except httpx.TimeoutException:
            logger.warning("LLM provider timed out stage=%s", stage)
            raise ApiError(
                504, "llm_timeout", "The tutor timed out. Retry this request."
            ) from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            status = (
                exc.response.status_code
                if isinstance(exc, httpx.HTTPStatusError)
                else None
            )
            logger.warning(
                "LLM completion failed stage=%s exception=%s provider_status=%s",
                stage,
                type(exc).__name__,
                status,
            )
            raise ApiError(
                502,
                "llm_unavailable",
                "The tutor is temporarily unavailable. Retry this request.",
                provider_status=status,
            ) from None

    def _model(self, task: LLMTask | None) -> str:
        if task == "material_review":
            return self.settings.material_review_model or self.settings.llm_model
        return self.settings.llm_model

    def _ensure_configured(self, task: LLMTask | None = None) -> None:
        if self._model(task) and self.settings.llm_api_key.get_secret_value():
            return
        raise ApiError(
            502,
            "llm_unavailable",
            "Configure the LLM model and API key before using the tutor.",
        )

    def _post(
        self,
        messages: list[dict],
        response_format: dict,
        max_tokens: int,
        *,
        task: LLMTask | None = None,
        deadline: float | None = None,
    ) -> httpx.Response:
        options: dict = {}
        model = self._model(task)
        if task == "material_review" and any(
            name in model.lower()
            for name in ("deepseek-v4", "deepseek-v3.1", "deepseek-v3.2")
        ):
            options["thinking"] = {"type": "disabled"}
            # Gateways may drop provider-specific fields but forward reasoning_effort.
            options["reasoning_effort"] = "low"
        if task == "material_review" and "gpt-oss" in model.lower():
            options["reasoning_effort"] = "low"
        timeout = self.settings.llm_timeout_seconds
        if deadline is not None:
            timeout = min(timeout, deadline - monotonic())
            if timeout <= 0:
                raise httpx.ReadTimeout("Review deadline exceeded")
        return self.client.post(
            self.settings.llm_base_url.rstrip("/") + "/chat/completions",
            headers={
                "Authorization": "Bearer "
                + self.settings.llm_api_key.get_secret_value()
            },
            timeout=httpx.Timeout(timeout, connect=min(10, timeout)),
            json={
                "model": model,
                "messages": messages,
                "response_format": response_format,
                "max_tokens": max_tokens,
                **options,
            },
        )

    def _schema_format_rejected(self, response: httpx.Response) -> bool:
        if response.status_code not in {400, 422}:
            return False
        body = response.text.lower()
        return any(marker in body for marker in SCHEMA_UNSUPPORTED_MARKERS)

    def _json_object_fallback(
        self, messages: list[dict], response_format: dict
    ) -> tuple[list[dict], dict]:
        schema = response_format["json_schema"]["schema"]
        instruction = (
            "Return exactly one JSON object matching this JSON Schema, with no "
            "Markdown or additional text. Include every required property. Schema: "
            + json.dumps(schema, ensure_ascii=True, separators=(",", ":"))
        )
        fallback_messages = list(messages)
        if fallback_messages and fallback_messages[0].get("role") == "system":
            fallback_messages[0] = {
                **fallback_messages[0],
                "content": fallback_messages[0]["content"] + "\n\n" + instruction,
            }
        else:
            fallback_messages.insert(0, {"role": "system", "content": instruction})
        return fallback_messages, {"type": "json_object"}
