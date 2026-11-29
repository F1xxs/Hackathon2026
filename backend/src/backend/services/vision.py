import base64
import mimetypes
from pathlib import Path

import httpx

from backend.core.config import Settings
from backend.prompts.vision import IMAGE_TRANSCRIPTION, IMAGE_REQUEST
from backend.services.vision_limits import (
    VISION_CONNECT_TIMEOUT_SECONDS,
    VISION_REQUEST_TIMEOUT_SECONDS,
)


class VisionError(RuntimeError):
    pass


class Vision:
    """OpenAI-compatible chat completions with image input; used only for image uploads."""

    def __init__(self, settings: Settings):
        self.settings = settings
        key = settings.vision_api_key.get_secret_value()
        self.client = httpx.Client(
            base_url=settings.vision_base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            timeout=httpx.Timeout(
                VISION_REQUEST_TIMEOUT_SECONDS,
                connect=VISION_CONNECT_TIMEOUT_SECONDS,
            ),
            follow_redirects=False,
        )

    def close(self) -> None:
        self.client.close()

    def analyze(self, path: Path, *, filename: str | None = None) -> str:
        """Returns a text transcription/description of the image for chunking and embedding."""
        if (
            not self.settings.vision_model
            or not self.settings.vision_api_key.get_secret_value()
        ):
            raise VisionError(
                "Configure VISION_MODEL and VISION_API_KEY to upload images"
            )
        media_type = mimetypes.guess_type(filename or path.name)[0] or "image/jpeg"
        data_url = (
            f"data:{media_type};base64,{base64.b64encode(path.read_bytes()).decode()}"
        )
        try:
            response = self.client.post(
                "chat/completions",
                json={
                    "model": self.settings.vision_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": IMAGE_TRANSCRIPTION,
                        },
                        {
                            "role": "user",
                            "content": [
                                {
                                    "type": "text",
                                    "text": IMAGE_REQUEST,
                                },
                                {"type": "image_url", "image_url": {"url": data_url}},
                            ],
                        },
                    ],
                },
            )
            response.raise_for_status()
            text = response.json()["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip():
                raise ValueError("Empty vision response")
            return text
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise VisionError(
                "Vision provider unavailable or returned an invalid response"
            ) from exc
