import logging
import httpx

from backend.core.config import Settings
from backend.core.helpers import ApiError


logger = logging.getLogger(__name__)

class ChatCompletion:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = httpx.AsyncClient(timeout=settings.llm_timeout_seconds, follow_redirects=False)

    async def close(self) -> None:
        await self.client.aclose()

    async def complete(self, messages: list[dict], tools: list[dict], *, allow_tools: bool = True, model: str | None = None, max_tokens: int = 4096) -> dict:
        if not (model or self.settings.llm_model) or not self.settings.llm_api_key.get_secret_value():
            logger.warning("Project tutor configuration missing model_or_api_key")
            raise ApiError(502, "llm_unavailable", "Configure the LLM model and API key before using the tutor.")
        payload: dict = {"model": model or self.settings.llm_model, "messages": messages, "max_tokens": max_tokens}
        if tools:
            payload.update(tools=tools, tool_choice="auto" if allow_tools else "none")
        stage = "provider_request"
        try:
            response = await self.client.post(
                self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + self.settings.llm_api_key.get_secret_value()},
                json=payload,
            )
            response.raise_for_status()
            stage = "response_parsing"
            choice = response.json()["choices"][0]
            message = choice["message"]
            if not isinstance(message, dict) or message.get("role") != "assistant":
                raise ValueError("Invalid assistant message")
            if choice.get("finish_reason") == "length":
                logger.warning("Tutor completion was truncated finish_reason=length")
                raise ValueError("Incomplete model response")
            return message
        except httpx.TimeoutException:
            logger.warning("Tutor provider timed out stage=%s", stage)
            raise ApiError(504, "llm_timeout", "The tutor timed out. Retry this request.") from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
            logger.warning(
                "Tutor completion failed stage=%s exception=%s provider_status=%s",
                stage, type(exc).__name__, status,
            )
            raise ApiError(502, "llm_unavailable", "The project tutor could not obtain a valid tool-enabled response.") from None
