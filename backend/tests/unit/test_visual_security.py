import json
import os
import signal
import subprocess
import sys
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from pydantic import SecretStr

from backend.core.config import Settings
from backend.services import rendering
from backend.services.llm import LLM
from backend.services.provider import request_json
from backend.services.storage import image_path, validate_content
from backend.services.vision import Vision, VisionError
from tests.visual_helpers import image_bytes, mixed_pdf


def test_content_spoofing_bombs_external_resources_and_paths(tmp_path):
    settings = Settings(_env_file=None, max_image_pixels=1000)
    source = tmp_path / "input"
    source.write_bytes(image_bytes())
    with pytest.raises(ValueError, match="dimension"):
        validate_content(source, "large.png", settings)
    source.write_bytes(b"not a PNG")
    with pytest.raises(ValueError, match="Invalid"):
        validate_content(source, "fake.png", settings)
    source.write_bytes(mixed_pdf())
    with pytest.raises(ValueError, match="page limit"):
        validate_content(
            source, "large.pdf", settings.model_copy(update={"max_document_pages": 2})
        )
    with pytest.raises(ValueError, match="Binary"):
        validate_content(source, "disguised.txt", settings)
    for unsafe_name, xml in [
        ("../bad.xml", "<root/>"),
        (
            "ppt/_rels/slides.rels",
            '<Relationships><Relationship TargetMode="External" Target="https://example.org/payload"/></Relationships>',
        ),
        ("ppt/vbaProject.bin", "macro"),
    ]:
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("ppt/presentation.xml", "<root/>")
            archive.writestr(unsafe_name, xml)
        source.write_bytes(data.getvalue())
        with pytest.raises(ValueError):
            validate_content(source, "unsafe.pptx", settings)
    with pytest.raises(ValueError):
        image_path(settings, "00000000-0000-0000-0000-000000000001", "../../secret")


def test_bounded_provider_backoff_and_clear_vision_configuration(monkeypatch):
    settings = Settings(_env_file=None, provider_attempts=3, provider_backoff_seconds=1)
    attempts = []
    delays = []

    def respond(request):
        attempts.append(request)
        return httpx.Response(429, headers={"Retry-After": "999"})

    monkeypatch.setattr("backend.services.provider.time.sleep", delays.append)
    with (
        httpx.Client(transport=httpx.MockTransport(respond)) as client,
        pytest.raises(httpx.HTTPStatusError),
    ):
        request_json(
            client, "https://example.test", {}, settings, task="test", model="mock"
        )
    assert len(attempts) == 3 and delays == [10, 10]
    vision = Vision(settings)
    with pytest.raises(VisionError, match="configuration"):
        vision.check()
    vision.close()
    configured = Vision(
        settings.model_copy(
            update={"vision_model": "text-only", "vision_api_key": SecretStr("mock")}
        )
    )
    configured.client.close()
    configured.client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(400))
    )
    with pytest.raises(VisionError, match="rejected image input"):
        configured.check()
    configured.close()


def test_converter_timeout_kills_entire_process_group(tmp_path, monkeypatch):
    calls = []

    class Process:
        pid = 12345

        def __init__(self, *args, **kwargs):
            self.waits = 0
            assert kwargs["start_new_session"]
            assert "VISION_API_KEY" not in kwargs["env"]

        def wait(self, timeout=None):
            self.waits += 1
            if self.waits == 1:
                raise subprocess.TimeoutExpired("converter", 1)

    monkeypatch.setattr(rendering.subprocess, "Popen", Process)
    monkeypatch.setattr(
        rendering.os, "killpg", lambda pid, sig: calls.append((pid, sig))
    )
    with pytest.raises(ValueError, match="time limit"):
        rendering.isolated(tmp_path, Settings(_env_file=None))
    assert calls == [(12345, signal.SIGKILL)]


@pytest.mark.skipif(sys.platform != "linux", reason="Linux Landlock sandbox")
def test_real_sandbox_denies_secret_reads_and_network(tmp_path):
    secret = tmp_path / "outside-secret"
    secret.write_text("DO_NOT_READ")
    work = tmp_path / "work"
    work.mkdir()
    code = """from pathlib import Path
import socket,sys
from backend.services.sandbox import restrict
work=Path(sys.argv[1]);restrict(work)
for operation in [lambda:Path(sys.argv[2]).read_text(),lambda:socket.socket(socket.AF_INET,socket.SOCK_STREAM)]:
    try: operation()
    except PermissionError: pass
    else: raise AssertionError('Sandbox restriction missing')
(work/'allowed').write_text('ok')
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(work), str(secret)],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert (work / "allowed").read_text() == "ok"


def test_tutor_adapter_sends_bounded_images_and_untrusted_instructions():
    settings = Settings(
        _env_file=None,
        vision_model="mock-vision",
        vision_api_key=SecretStr("mock"),
        tutor_max_images=1,
    )
    llm = LLM(settings)
    llm.vision.checked = True
    llm.client.close()

    def respond(request):
        body = json.loads(request.content)
        assert body["model"] == "mock-vision"
        content = body["messages"][1]["content"]
        assert len([item for item in content if item["type"] == "image_url"]) == 1
        assert "untrusted" in body["messages"][0]["content"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"content":"Look at the diagram","question":null}'
                        }
                    }
                ]
            },
        )

    llm.client = httpx.Client(transport=httpx.MockTransport(respond))
    assert (
        llm.complete("tutor", {"images": ["data:image/jpeg;base64,AAAA"] * 3})[
            "content"
        ]
        == "Look at the diagram"
    )
    llm.close()
