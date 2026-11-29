import json

import httpx
import pytest

from backend.core.config import Settings
from backend.core.helpers import ApiError
from backend.schemas.llm import TutorReply
from backend.services.llm import LLM


def tutor_reply(content: str = "A hint") -> str:
    return json.dumps(
        {
            "content": content,
            "questions": [],
            "teacher_question_ids": [],
        }
    )


def completion_response(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {"content": content},
                }
            ]
        },
    )


def test_tutor_completion_uses_strict_schema_and_returns_typed_reply():
    requests = []
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.transport.client.close()

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret"
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["strict"] is True
        schema = body["response_format"]["json_schema"]["schema"]
        assert schema["required"] == [
            "teacher_question_ids",
            "content",
            "questions",
        ]
        assert schema["additionalProperties"] is False
        return completion_response(tutor_reply())

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        reply = llm.complete("tutor", {"conversation": []})
        assert isinstance(reply, TutorReply)
        assert reply.content == "A hint"
        assert len(requests) == 1
    finally:
        llm.close()


def test_invalid_structured_response_gets_one_repair_attempt():
    requests = []
    responses = iter(
        [
            completion_response('{"content":"A hint"}'),
            completion_response(tutor_reply()),
        ]
    )
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.transport.client.close()

    def respond(request):
        requests.append(json.loads(request.content))
        return next(responses)

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        reply = llm.complete("tutor", {})
        assert reply.content == "A hint"
        assert len(requests) == 2
        assert requests[1]["messages"][-2]["role"] == "assistant"
        assert "teacher_question_ids" in requests[1]["messages"][-1]["content"]
    finally:
        llm.close()


def test_provider_schema_rejection_falls_back_and_is_cached():
    response_formats = []
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.transport.client.close()

    def respond(request):
        body = json.loads(request.content)
        response_formats.append(body["response_format"]["type"])
        if len(response_formats) == 1:
            return httpx.Response(400, text="response_format json_schema unsupported")
        return completion_response(tutor_reply())

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert llm.complete("tutor", {}).content == "A hint"
        assert llm.complete("tutor", {}).content == "A hint"
        assert response_formats == ["json_schema", "json_object", "json_object"]
    finally:
        llm.close()


def test_cached_json_object_fallback_error_is_not_retried():
    response_formats = []
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.transport.client.close()

    def respond(request):
        body = json.loads(request.content)
        response_formats.append(body["response_format"]["type"])
        if len(response_formats) == 1:
            return httpx.Response(400, text="response_format json_schema unsupported")
        if len(response_formats) == 2:
            return completion_response(tutor_reply())
        return httpx.Response(400, text="response_format json_object unsupported")

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert llm.complete("tutor", {}).content == "A hint"
        with pytest.raises(ApiError):
            llm.complete("tutor", {})
        assert response_formats == ["json_schema", "json_object", "json_object"]
    finally:
        llm.close()


def test_provider_errors_are_mapped_without_leaking_response_body():
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.transport.client.close()
    llm.transport.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, text="secret provider details")
        )
    )
    with pytest.raises(ApiError) as error:
        llm.complete("tutor", {})
    assert error.value.status == 502
    assert "secret" not in error.value.message
    llm.close()


def test_material_review_uses_portable_json_and_fast_deepseek_mode():
    requests = []
    llm = LLM(
        Settings(_env_file=None, llm_api_key="secret", llm_model="deepseek-v4.1-flash")
    )
    llm.transport.client.close()

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert body["response_format"] == {"type": "json_object"}
        assert body["thinking"] == {"type": "disabled"}
        assert "properties" in body["messages"][0]["content"]
        assert request.extensions["timeout"]["read"] <= 30
        return completion_response(
            json.dumps({"analysis": "Passage checked.", "issues": []})
        )

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert (
            llm.complete("material_review", {"passage": "A short passage."}).issues
            == []
        )
        assert len(requests) == 1
    finally:
        llm.close()


def test_material_review_repairs_share_one_deadline(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.llm.monotonic", lambda: clock[0])
    monkeypatch.setattr("backend.services.llm_transport.monotonic", lambda: clock[0])
    timeouts = []
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="other-model"))
    llm.transport.client.close()

    def respond(request):
        timeouts.append(request.extensions["timeout"]["read"])
        assert "thinking" not in json.loads(request.content)
        clock[0] = 25.0
        if len(timeouts) == 1:
            return completion_response("{}")
        return completion_response(
            json.dumps({"analysis": "Passage checked.", "issues": []})
        )

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert llm.complete("material_review", {}).issues == []
        assert timeouts == [30, 5]
    finally:
        llm.close()


def test_material_review_does_not_send_repair_after_deadline(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("backend.services.llm.monotonic", lambda: clock[0])
    monkeypatch.setattr("backend.services.llm_transport.monotonic", lambda: clock[0])
    requests = []
    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="other-model"))
    llm.transport.client.close()

    def respond(request):
        requests.append(request)
        clock[0] = 31.0
        return completion_response("{}")

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        with pytest.raises(ApiError) as error:
            llm.complete("material_review", {})
        assert error.value.code == "llm_timeout"
        assert len(requests) == 1
    finally:
        llm.close()


def test_review_model_override_does_not_change_tutor_model():
    models = []
    llm = LLM(
        Settings(
            _env_file=None,
            llm_api_key="secret",
            llm_model="deepseek-v4.1-flash",
            material_review_model="gpt-oss-120b",
        )
    )
    llm.transport.client.close()

    def respond(request):
        body = json.loads(request.content)
        models.append(body["model"])
        if body["model"] == "gpt-oss-120b":
            assert body["reasoning_effort"] == "low"
            return completion_response(
                json.dumps({"analysis": "Checked.", "issues": []})
            )
        assert "thinking" not in body
        assert "reasoning_effort" not in body
        return completion_response(tutor_reply())

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        llm.complete("material_review", {})
        llm.complete("tutor", {})
        assert models == ["gpt-oss-120b", "deepseek-v4.1-flash"]
    finally:
        llm.close()
