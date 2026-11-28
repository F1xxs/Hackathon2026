import itertools
from pathlib import Path

import pytest
from docx import Document
from pypdf import PdfWriter

from backend.services.extraction import TextChunk, extract_pages, split_chunks


def test_chunks_preserve_content_overlap_and_pages() -> None:
    text = "abcdefghijklmnopqrstuvwxyz" * 30
    chunks = list(split_chunks(iter([TextChunk(text, 3)]), size=100, overlap=20))
    assert all(len(chunk.text) <= 100 and chunk.page == 3 for chunk in chunks)
    assert all(
        left.text[-20:] == right.text[:20] for left, right in itertools.pairwise(chunks)
    )
    assert chunks[0].text + "".join(chunk.text[20:] for chunk in chunks[1:]) == text
    assert list(split_chunks(iter([TextChunk("  ")]), 100, 20)) == []
    with pytest.raises(ValueError):
        list(split_chunks(iter([]), 100, 100))


def test_text_html_and_limits(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_text("\ufeffcafé\x00 is text", encoding="utf-8")
    assert next(iter(extract_pages(path, "notes.txt", 100))).text == "café is text"
    path.write_text(
        "<h1>Guide</h1><script>secret()</script><style>hidden</style><p>Cats &amp; dogs</p>"
    )
    text = next(iter(extract_pages(path, "guide.html", 500))).text
    assert "Cats & dogs" in text
    assert "secret" not in text and "hidden" not in text
    with pytest.raises(ValueError, match="limit"):
        list(extract_pages(path, "guide.txt", 5))
    with pytest.raises(ValueError, match="Unsupported"):
        list(extract_pages(path, "file.exe", 500))


def test_docx_paragraphs_and_tables(tmp_path: Path) -> None:
    document = Document()
    document.add_paragraph("Overview of the handbook")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Name"
    table.cell(0, 1).text = "Value"
    path = tmp_path / "file"
    document.save(path)
    text = "\n".join(
        section.text for section in extract_pages(path, "handbook.docx", 1000)
    )
    assert "Overview of the handbook" in text
    assert "Name | Value" in text


def test_pdf_pages_and_encryption(tmp_path: Path) -> None:
    path = tmp_path / "file"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(path)
    sections = list(extract_pages(path, "blank.pdf", 1000))
    assert sections == [TextChunk("", page=1)]
    writer.encrypt("secret")
    writer.write(path)
    with pytest.raises(ValueError, match="Encrypted"):
        list(extract_pages(path, "secret.pdf", 1000))
