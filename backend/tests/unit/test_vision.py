import base64
import json

import httpx
import pytest

from backend.core.config import Settings
from backend.services.extraction import extract_pages
from backend.services.vision import Vision, VisionError


def test_uuid_stored_image_uses_original_filename_media_type(tmp_path, monkeypatch):
    image = tmp_path / 'stored-uuid-without-extension'
    image.write_bytes(b'sample-image-bytes')
    requests = []

    def respond(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': 'A diagram showing cells.'}}]})

    original_client = httpx.Client
    monkeypatch.setattr('backend.services.vision.httpx.Client', lambda **kwargs: original_client(**kwargs, transport=httpx.MockTransport(respond)))
    vision = Vision(Settings(_env_file=None, vision_model='test-vision', vision_api_key='test-key'))
    try:
        pages = list(extract_pages(image, 'diagram.png', 1000, vision))
        assert pages[0].text == 'A diagram showing cells.'
        data_url = requests[0]['messages'][1]['content'][1]['image_url']['url']
        assert data_url == 'data:image/png;base64,' + base64.b64encode(image.read_bytes()).decode()
    finally:
        vision.close()


def test_image_upload_reports_missing_vision_configuration(tmp_path):
    vision = Vision(Settings(_env_file=None, vision_model='', vision_api_key=''))
    try:
        with pytest.raises(VisionError, match='VISION_MODEL'):
            vision.analyze(tmp_path / 'image.png')
    finally:
        vision.close()
