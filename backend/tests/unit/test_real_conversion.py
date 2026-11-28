"""Real conversion smoke checks; no AI calls. Run in the backend Docker image."""

import json
import shutil
import sys
from pathlib import Path

import pymupdf
import pytest

from backend.core.config import Settings
from backend.services.rendering import LIMIT_FIELDS, isolated, render
from tests.visual_helpers import image_bytes, mixed_pdf, pptx_bytes

pytestmark = pytest.mark.skipif(
    sys.platform != "linux", reason="Linux conversion sandbox required"
)


@pytest.mark.parametrize("extension", ["png", "jpeg", "webp", "pdf"])
def test_real_isolated_image_and_mixed_pdf(tmp_path: Path, extension: str):
    source = tmp_path / ("input." + extension)
    source.write_bytes(
        mixed_pdf() if extension == "pdf" else image_bytes(extension.upper())
    )
    units = render(source, source.name, tmp_path / "output", Settings(_env_file=None))
    assert len(units) == (3 if extension == "pdf" else 1)
    assert all((tmp_path / "output" / unit["image_name"]).is_file() for unit in units)
    if extension == "pdf":
        assert [unit["needs_vision"] for unit in units] == [False, True, True]


@pytest.mark.skipif(
    not shutil.which("libreoffice"), reason="LibreOffice Impress required"
)
def test_real_isolated_presentation_omits_notes_from_render(tmp_path: Path):
    settings = Settings(_env_file=None)
    (tmp_path / "input.pptx").write_bytes(pptx_bytes())
    config = {name: getattr(settings, name) for name in LIMIT_FIELDS}
    (tmp_path / "config.json").write_text(
        json.dumps({**config, "input_name": "input.pptx"})
    )
    isolated(tmp_path, settings)
    units = json.loads((tmp_path / "result.json").read_text())
    assert len(units) == 1
    assert "Visible slide text" in units[0]["source_text"]
    assert "PRIVATE_SPEAKER_NOTES" in units[0]["teacher_notes"]
    assert units[0]["embedded_images"]
    with pymupdf.open(tmp_path / "input.pdf") as document:
        rendered_text = "".join(page.get_text() for page in document)
    assert "Visible slide text" in rendered_text
    assert "PRIVATE_SPEAKER_NOTES" not in rendered_text
