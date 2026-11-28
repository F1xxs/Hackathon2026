from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from uuid import UUID
from zipfile import ZipFile

from docx import Document as DocxDocument
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from backend.core.config import Settings

SUPPORTED_SUFFIXES = {".txt", ".md", ".csv", ".json", ".html", ".htm", ".pdf", ".docx"}
SUPPORTED_SUFFIXES |= {".png", ".jpg", ".jpeg", ".webp", ".pptx"}


@dataclass(frozen=True)
class TextChunk:
    text: str
    page: int | None = None
    analysis_id: UUID | None = None
    slide: int | None = None


class TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {"p", "div", "br", "li", "h1", "h2", "h3", "tr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            self.parts.append(data)


def extract_pages(path: Path, filename: str, max_chars: int) -> Iterator[TextChunk]:
    """Yield bounded text sections; reject excessive content rather than truncate it."""
    suffix = Path(filename).suffix.lower()
    total = 0

    def checked(text: str, page: int | None = None) -> TextChunk:
        nonlocal total
        text = text.replace("\x00", "").strip()
        total += len(text)
        if total > max_chars:
            raise ValueError("Extracted text exceeds the configured character limit")
        return TextChunk(text, page)

    if suffix == ".pdf":
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported")
        if len(reader.pages) > 2000:
            raise ValueError("PDF exceeds the 2000-page limit")
        for index, page in enumerate(reader.pages, start=1):
            yield checked(page.extract_text() or "", index)
    elif suffix == ".docx":
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 100 * 1024 * 1024:
                raise ValueError("DOCX expanded content exceeds 100 MiB")
        document = DocxDocument(path)
        parts: list[str] = []
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                parts.append(checked(block.text).text)
            else:
                for row in block.rows:
                    parts.append(
                        checked(" | ".join(cell.text for cell in row.cells)).text
                    )
        # Pack short paragraphs together, retaining source order and bounding vector count.
        text = "\n".join(parts)
        if len(text) > max_chars:
            raise ValueError("Extracted text exceeds the configured character limit")
        yield TextChunk(text)
    elif suffix in SUPPORTED_SUFFIXES:
        # Limit reads independently of the upload cap (UTF-8 can be up to 4 bytes/char).
        with path.open("r", encoding="utf-8-sig") as source:
            text = source.read(max_chars + 1)
        if len(text) > max_chars:
            raise ValueError("Text file exceeds the configured character limit")
        if suffix in {".html", ".htm"}:
            parser = TextHTMLParser()
            parser.feed(text)
            text = "".join(parser.parts)
        yield checked(text)
    else:
        raise ValueError("Unsupported file type")


def split_chunks(
    pages: Iterator[TextChunk], size: int, overlap: int
) -> Iterator[TextChunk]:
    if size <= 0 or not 0 <= overlap < size:
        raise ValueError("Invalid chunk size/overlap")
    for section in pages:
        text = section.text.strip()
        start = 0
        while start < len(text):
            end = min(start + size, len(text))
            if end < len(text):
                boundary = text.rfind(" ", start + size // 2, end)
                if boundary > start:
                    end = boundary
            chunk = text[start:end].strip()
            if chunk:
                yield TextChunk(chunk, section.page, section.analysis_id, section.slide)
            if end >= len(text):
                break
            start = max(start + 1, end - overlap)


def document_chunks(document: dict, settings: Settings) -> Iterator[TextChunk]:
    if document["kind"] == "link":
        # URLs are bookmarks, never fetched by the backend. Descriptions are searchable.
        pages = iter(
            [
                TextChunk(
                    f"{document['title']}\n{document['url']}\n{document['description']}"
                )
            ]
        )
    else:
        pages = extract_pages(
            settings.storage_dir / str(document["id"]),
            document["filename"],
            settings.max_text_chars,
        )
    return split_chunks(pages, settings.chunk_size, settings.chunk_overlap)
