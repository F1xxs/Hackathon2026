"""Generated, non-sensitive documents and an explicitly mocked slide converter."""

import json
from io import BytesIO
from pathlib import Path

import httpx
import pymupdf
import pytest
from PIL import Image
from pptx import Presentation
from pptx.util import Inches
from pydantic import SecretStr

from backend.services import render_worker, rendering
from backend.services.vision import Vision


def image_bytes(format: str = "PNG", color: str = "red") -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (100, 60), color).save(buffer, format=format)
    return buffer.getvalue()


def mixed_pdf() -> bytes:
    document = pymupdf.open()
    document.new_page().insert_text(
        (40, 50), "Native text: the fundamental theorem is useful in calculus. " * 2
    )
    document.new_page().insert_image(
        pymupdf.Rect(40, 40, 240, 180), stream=image_bytes()
    )
    page = document.new_page()
    page.insert_text(
        (40, 50), "This page has both readable text and a diagram describing a process."
    )
    page.draw_rect(pymupdf.Rect(40, 80, 200, 160), color=(1, 0, 0))
    result = document.tobytes()
    document.close()
    return result


def pptx_bytes(tag: str = "") -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1)).text = (
        "Visible slide text " + tag
    )
    slide.shapes.add_picture(
        BytesIO(image_bytes()), Inches(1), Inches(2), width=Inches(2)
    )
    slide.notes_slide.notes_text_frame.text = (
        "PRIVATE_SPEAKER_NOTES: teacher answer key"
    )
    buffer = BytesIO()
    presentation.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def visual_runtime(client, settings, monkeypatch):
    settings.vision_api_key = SecretStr("mock-key")
    settings.vision_model = "mock-vision"
    settings.max_file_bytes = 1024 * 1024
    settings.max_request_bytes = 5 * 1024 * 1024
    state = {"calls": 0, "fail_at": None, "probe": 0}

    def response(request):
        payload = json.loads(request.content)
        prompt = payload["messages"][1]["content"][0]["text"]
        if "capability check" in prompt:
            state["probe"] += 1
            value = {"predominant_color": "red"}
        else:
            state["calls"] += 1
            if state["fail_at"] is not None and state["calls"] >= state["fail_at"]:
                return httpx.Response(503)
            value = {
                "extracted_text": "Cat diagram source equation x².",
                "visual_description": "A red chart with uncertain labels.",
                "uncertainty": "Small handwriting is unreadable.",
            }
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(value)}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    original = Vision.__init__

    def init(vision, config, database=None):
        original(vision, config, database)
        vision.client.close()
        vision.client = httpx.Client(transport=httpx.MockTransport(response))

    monkeypatch.setattr(Vision, "__init__", init)

    def slides(path: Path, output: Path, config: dict):
        # LibreOffice is tested separately. This fixture mocks only slide layout rendering.
        presentation = Presentation(path)
        if len(presentation.slides) > config["max_presentation_slides"]:
            raise ValueError("Slide limit exceeded")
        result = []
        for position, slide in enumerate(presentation.slides, 1):
            texts, images, visual = render_worker.shapes_content(
                slide.shapes, output, config, f"slide-{position}"
            )
            Image.new("RGB", (640, 480), "white").save(output / f"page-{position}.jpg")
            result.append(
                {
                    "kind": "slide",
                    "position": position,
                    "source_text": "\n".join(texts),
                    "teacher_notes": slide.notes_slide.notes_text_frame.text,
                    "needs_vision": visual,
                    "image_name": f"page-{position}.jpg",
                    "embedded_images": images,
                }
            )
        return result

    monkeypatch.setattr(render_worker, "presentation_units", slides)

    def trusted_test_process(work, config):
        values = json.loads((work / "config.json").read_text())
        render_worker.run(work / values["input_name"], work, values)

    # Generated fixtures run the real raster/PDF extraction; no unsafe converter fallback exists in production.
    monkeypatch.setattr(rendering, "isolated", trusted_test_process)
    return state
