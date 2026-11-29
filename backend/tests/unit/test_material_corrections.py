from uuid import uuid4

import pytest

from backend.core.config import Settings
from backend.services.extraction import document_chunks


def test_saved_corrections_are_applied_in_order_without_changing_original(tmp_path):
    document_id = uuid4()
    path = tmp_path / str(document_id)
    path.write_text("The Earth is flat. The Earth is flat.")
    settings = Settings(_env_file=None, storage_dir=tmp_path)
    document = {
        "id": document_id,
        "kind": "file",
        "filename": "notes.txt",
        "corrections": [
            {"quote": "The Earth is flat.", "replacement": "Earth is round."},
            {
                "quote": "Earth is round.",
                "replacement": "Earth is approximately an oblate spheroid.",
            },
        ],
    }
    chunks = list(document_chunks(document, settings))
    assert (
        " ".join(chunk.text for chunk in chunks)
        == "Earth is approximately an oblate spheroid. Earth is approximately an oblate spheroid."
    )
    assert path.read_text() == "The Earth is flat. The Earth is flat."


def test_changed_extraction_cannot_silently_drop_a_saved_correction(tmp_path):
    document_id = uuid4()
    (tmp_path / str(document_id)).write_text("Changed extracted content.")
    document = {
        "id": document_id,
        "kind": "file",
        "filename": "notes.txt",
        "corrections": [
            {"quote": "Original quoted text", "replacement": "Correction"},
        ],
    }
    with pytest.raises(ValueError, match="no longer matches"):
        list(document_chunks(document, Settings(_env_file=None, storage_dir=tmp_path)))


def test_review_evidence_matches_whitespace_but_never_invented_spelling():
    from backend.workers.material_review import source_quote

    assert (
        source_quote("Water boils at 100 C.", "Water boils\nat 100 C.")
        == "Water boils\nat 100 C."
    )
    assert source_quote("najmĕ vtedy", "najmä vtedy") is None
    assert source_quote("   ", "A valid passage.") is None
