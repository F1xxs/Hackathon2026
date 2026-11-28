import json
import unittest

import httpx
from pydantic import SecretStr

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.services.chat_completion import ChatCompletion


class ChatCompletionLoggingTests(unittest.IsolatedAsyncioTestCase):
    async def test_provider_error_logs_status_without_sensitive_data(self) -> None:
        settings = Settings(_env_file=None, llm_model="test", llm_api_key=SecretStr("private-key"))
        completion = ChatCompletion(settings)
        await completion.client.aclose()
        completion.client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(400, json={"error": {"message": "private-provider-body private-key"}})
        ))
        try:
            with self.assertLogs("backend.services.chat_completion", level="WARNING") as logs:
                with self.assertRaises(ApiError) as raised:
                    await completion.complete([{"role": "user", "content": "private-project-data"}], [])
            self.assertEqual(raised.exception.status, 502)
            output = "\n".join(logs.output)
            self.assertIn("provider_status=400", output)
            self.assertIn("stage=provider_request", output)
            for secret in ("private-key", "private-provider-body", "private-project-data"):
                self.assertNotIn(secret, output)
        finally:
            await completion.close()

    async def test_invalid_response_logs_parsing_stage_without_response_body(self) -> None:
        settings = Settings(_env_file=None, llm_model="test", llm_api_key=SecretStr("private-key"))
        completion = ChatCompletion(settings)
        await completion.client.aclose()
        completion.client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, text="private-invalid-response")
        ))
        try:
            with self.assertLogs("backend.services.chat_completion", level="WARNING") as logs:
                with self.assertRaises(ApiError):
                    await completion.complete([], [])
            output = "\n".join(logs.output)
            self.assertIn("stage=response_parsing", output)
            self.assertIn("exception=JSONDecodeError", output)
            self.assertNotIn("private-invalid-response", output)
        finally:
            await completion.close()

    async def test_final_round_disables_provider_tool_calls(self) -> None:
        settings = Settings(_env_file=None, llm_model="test", llm_api_key=SecretStr("test-key"))
        completion = ChatCompletion(settings)
        await completion.client.aclose()
        payloads = []

        def respond(request: httpx.Request) -> httpx.Response:
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{
                "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop",
            }]})

        completion.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            await completion.complete([], [{"type": "function", "function": {"name": "read_file"}}], allow_tools=False)
            self.assertEqual(payloads[0]["tool_choice"], "none")
        finally:
            await completion.close()

    async def test_first_round_allows_answering_without_a_tool_call(self) -> None:
        settings = Settings(_env_file=None, llm_model="test", llm_api_key=SecretStr("test-key"))
        completion = ChatCompletion(settings)
        await completion.client.aclose()
        payloads = []

        def respond(request: httpx.Request) -> httpx.Response:
            payloads.append(json.loads(request.content))
            return httpx.Response(200, json={"choices": [{
                "message": {"role": "assistant", "content": "{}"}, "finish_reason": "stop",
            }]})

        completion.client = httpx.AsyncClient(transport=httpx.MockTransport(respond))
        try:
            await completion.complete([], [{"type": "function", "function": {"name": "read_file"}}])
            self.assertEqual(payloads[0]["tool_choice"], "auto")
            await completion.complete([], [])
            self.assertNotIn("tools", payloads[1])
            self.assertNotIn("tool_choice", payloads[1])
        finally:
            await completion.close()
