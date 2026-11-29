def test_llm_transport_validates_response_and_hides_provider_errors():
    import httpx
    import pytest

    from backend.core.config import Settings
    from backend.core.helpers import ApiError
    from backend.services.llm import LLM

    llm = LLM(Settings(_env_file=None, llm_api_key="secret", llm_model="test-model"))
    llm.client.close()

    def respond(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret"
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"content":"A hint","question":null}'}}
                ]
            },
        )

    llm.client = httpx.Client(transport=httpx.MockTransport(respond))
    assert llm.complete("tutor", {"conversation": []})["content"] == "A hint"
    llm.client.close()
    llm.client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(500, text="secret provider details")
        )
    )
    with pytest.raises(ApiError) as exc:
        llm.complete("tutor", {})
    assert exc.value.status == 502 and "secret" not in exc.value.message
    llm.close()
