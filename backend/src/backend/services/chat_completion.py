import httpx

from backend.core.config import Settings
from backend.core.helpers import ApiError


class ChatCompletion:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.client = httpx.AsyncClient(timeout=settings.llm_timeout_seconds, follow_redirects=False)

    async def close(self) -> None:
        await self.client.aclose()

    async def complete(self, messages: list[dict], tools: list[dict]) -> dict:
        if not self.settings.llm_model or not self.settings.llm_api_key.get_secret_value():
            raise ApiError(502, "llm_unavailable", "Configure the LLM model and API key before using the tutor.")
        try:
            response = await self.client.post(
                self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                headers={"Authorization": "Bearer " + self.settings.llm_api_key.get_secret_value()},
                json={
                    "model": self.settings.llm_model,
                    "messages": messages,
                    "tools": tools,
                    "tool_choice": "auto" if any(message.get("role") == "tool" for message in messages) else "required",
                    "max_tokens": 4096,
                },
            )
            response.raise_for_status()
            choice = response.json()["choices"][0]
            message = choice["message"]
            if not isinstance(message, dict) or message.get("role") != "assistant":
                raise ValueError("Invalid assistant message")
            if choice.get("finish_reason") == "length":
                raise ValueError("Incomplete model response")
            return message
        except httpx.TimeoutException:
            raise ApiError(504, "llm_timeout", "The tutor timed out. Retry this request.") from None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            raise ApiError(502, "llm_unavailable", "The project tutor could not obtain a valid tool-enabled response.") from None
