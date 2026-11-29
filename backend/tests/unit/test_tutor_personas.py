import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest

from backend.core.config import Settings
from backend.remote_connect.registry import ConnectionRegistry
from backend.services.llm import LLM
from backend.services.project_tutor import ProjectTutor


@pytest.mark.parametrize(
    "persona,marker",
    [("encouraging", "encouraging, motivating tutor"), ("sarcastic", "Ramsbottom"), ("yoda", "Master Yoda")],
)
def test_tutor_request_uses_configured_persona(persona, marker):
    llm = LLM(
        Settings(
            _env_file=None,
            llm_model="test-model",
            llm_api_key="test-key",
            tutor_persona=persona,
        )
    )
    llm.transport.client.close()
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"content":"ok","questions":[],"teacher_question_ids":[]}'
                        }
                    }
                ]
            },
        )

    llm.transport.client = httpx.Client(transport=httpx.MockTransport(respond))
    try:
        assert llm.complete("tutor", {}).content == "ok"
        assert marker in requests[0]["messages"][0]["content"]
    finally:
        llm.close()


@pytest.mark.anyio
@pytest.mark.parametrize(
    "persona,marker",
    [("encouraging", "encouraging, motivating tutor"), ("sarcastic", "Ramsbottom")],
)
async def test_project_chat_uses_configured_persona(persona, marker):
    completion = SimpleNamespace(
        complete=AsyncMock(return_value={"role": "assistant", "content": "ok"})
    )
    tutor = ProjectTutor(ConnectionRegistry(), completion, persona=persona)
    assert (await tutor.reply("offline-project", "owner", {})).content == "ok"
    system = completion.complete.call_args.args[0][0]["content"]
    assert marker in system


def test_temporary_yoda_override_does_not_change_the_shared_tutor_persona():
    settings = Settings(_env_file=None, tutor_persona="sarcastic")
    transport = Mock()
    transport.complete.return_value = '{"content":"ok","questions":[],"teacher_question_ids":[]}'
    llm = LLM(settings, transport=transport)

    llm.complete("tutor", {"tutor_persona": "yoda"})
    assert "Master Yoda" in transport.complete.call_args.args[0][0]["content"]
    llm.complete("tutor", {})
    assert "Ramsbottom" in transport.complete.call_args.args[0][0]["content"]
    assert settings.tutor_persona == "sarcastic"


@pytest.mark.anyio
async def test_temporary_yoda_override_does_not_change_the_shared_project_tutor():
    completion = SimpleNamespace(
        complete=AsyncMock(return_value={"role": "assistant", "content": "ok"})
    )
    tutor = ProjectTutor(ConnectionRegistry(), completion, persona="sarcastic")

    await tutor.reply("offline-project", "owner", {"tutor_persona": "yoda"})
    assert "Master Yoda" in completion.complete.call_args.args[0][0]["content"]
    await tutor.reply("offline-project", "owner", {})
    assert "Ramsbottom" in completion.complete.call_args.args[0][0]["content"]
