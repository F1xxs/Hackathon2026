import ipaddress
import logging
import re
import socket
from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from zipfile import ZipFile

import httpx
from docx import Document as DocxDocument
from docx.text.paragraph import Paragraph
from pypdf import PdfReader

from backend.core.config import Settings
from backend.services.ingestion_limits import MAX_EXTRACTED_TEXT_CHARS
from backend.services.vision import Vision

logger = logging.getLogger(__name__)

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
SUPPORTED_SUFFIXES = {
    ".txt",
    ".md",
    ".csv",
    ".json",
    ".html",
    ".htm",
    ".pdf",
    ".docx",
} | IMAGE_SUFFIXES


@dataclass(frozen=True)
class TextChunk:
    text: str
    page: int | None = None


class TextHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.hidden = 0
        self.in_title = False
        self.title_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self.in_title = True
        if tag in {"script", "style"}:
            self.hidden += 1
        if tag in {
            "p",
            "div",
            "br",
            "li",
            "h1",
            "h2",
            "h3",
            "tr",
            "pre",
            "figure",
            "figcaption",
        }:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag in {"script", "style"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        elif not self.hidden:
            self.parts.append(data)


MAX_LINK_BYTES = 5 * 1024 * 1024


class LinkFetchError(RuntimeError):
    pass


def _reject_private_targets(hostname: str) -> None:
    """Block SSRF against internal/cloud-metadata services. Checks every address
    the hostname currently resolves to; does not pin the connection to that
    address, so a DNS answer that changes between this check and the actual
    request (DNS rebinding) is not fully closed off."""
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise LinkFetchError("Could not resolve this host") from exc
    for info in infos:
        raw = str(info[4][0]).split("%")[0]
        if not ipaddress.ip_address(raw).is_global:
            raise LinkFetchError("This host resolves to a non-public address")


def fetch_link_markup(url: str) -> tuple[str, str]:
    """Fetch bounded HTML/text with the shared public-host and redirect checks."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise LinkFetchError("Only http/https URLs can be fetched")
    if parsed.username is not None or parsed.password is not None:
        raise LinkFetchError("URLs must not contain credentials")
    _reject_private_targets(parsed.hostname)
    try:
        with httpx.stream(
            "GET",
            url,
            follow_redirects=False,
            timeout=httpx.Timeout(20, connect=10),
            headers={"User-Agent": "Mozilla/5.0 (compatible; KnowledgeBot/1.0)"},
        ) as response:
            if response.status_code >= 300:
                raise LinkFetchError(f"Request returned HTTP {response.status_code}")
            content_type = response.headers.get("content-type", "").lower()
            if "html" not in content_type and "text" not in content_type:
                raise LinkFetchError("Only HTML/text pages can be fetched")
            body = b""
            for block in response.iter_bytes():
                body += block
                if len(body) > MAX_LINK_BYTES:
                    raise LinkFetchError("Page exceeds the configured size limit")
            text = body.decode(response.encoding or "utf-8", errors="replace")
    except httpx.HTTPError as exc:
        raise LinkFetchError("Unable to fetch this URL") from exc
    return text, content_type


def fetch_link_page(url: str) -> tuple[str, str]:
    """Fetch an http(s) page and return its title and visible text."""
    text, content_type = fetch_link_markup(url)
    if "html" not in content_type.lower():
        return "", _clean_website_spacing(text)
    parser = TextHTMLParser()
    parser.feed(text)
    return (
        " ".join("".join(parser.title_parts).split())[:500],
        _clean_website_spacing("".join(parser.parts)),
    )


def _clean_website_spacing(text: str) -> str:
    lines = "\n".join(line.rstrip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", lines).strip()


def fetch_link_text(url: str) -> str:
    return fetch_link_page(url)[1]


def extract_pages(
    path: Path, filename: str, max_chars: int, vision: Vision | None = None
) -> Iterator[TextChunk]:
    """Yield bounded text sections; reject excessive content rather than truncate it."""
    suffix = Path(filename).suffix.lower()
    total = 0

    def checked(text: str, page: int | None = None) -> TextChunk:
        nonlocal total
        text = text.replace("\x00", "").strip()
        total += len(text)
        if total > max_chars:
            raise ValueError("Extracted text exceeds the maximum character limit")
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
        document = DocxDocument(str(path))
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
            raise ValueError("Extracted text exceeds the maximum character limit")
        yield TextChunk(text)
    elif suffix in IMAGE_SUFFIXES:
        if vision is None:
            raise ValueError(
                "Configure VISION_MODEL and VISION_API_KEY to upload images"
            )
        yield checked(vision.analyze(path, filename=filename))
    elif suffix in SUPPORTED_SUFFIXES:
        # Limit reads independently of the upload cap (UTF-8 can be up to 4 bytes/char).
        with path.open("r", encoding="utf-8-sig") as source:
            text = source.read(max_chars + 1)
        if len(text) > max_chars:
            raise ValueError("Text file exceeds the maximum character limit")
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
                yield TextChunk(chunk, section.page)
            if end >= len(text):
                break
            start = max(start + 1, end - overlap)


def document_chunks(
    document: dict, settings: Settings, vision: Vision | None = None
) -> Iterator[TextChunk]:
    if document["kind"] == "link":
        bookmark = f"{document['title']}\n{document['url']}\n{document['description']}"
        try:
            page_text = fetch_link_text(document["url"]).strip()
            if not page_text or len(page_text) > MAX_EXTRACTED_TEXT_CHARS:
                raise LinkFetchError("Fetched page was empty or too large")
            text = f"{document['title']}\n{document['url']}\n\n{page_text}"
        except LinkFetchError as exc:
            logger.info(
                "Falling back to bookmark text for %s: %s", document["url"], exc
            )
            text = bookmark
        pages = iter([TextChunk(text)])
    else:
        pages = extract_pages(
            settings.storage_dir / str(document["id"]),
            document["filename"],
            MAX_EXTRACTED_TEXT_CHARS,
            vision,
        )

    def corrected_pages() -> Iterator[TextChunk]:
        total = 0
        corrections = document.get("corrections", [])
        matched = [False] * len(corrections)
        for page in pages:
            text = page.text
            for index, correction in enumerate(corrections):
                if correction["quote"] in text:
                    matched[index] = True
                text = text.replace(correction["quote"], correction["replacement"])
            total += len(text)
            if total > MAX_EXTRACTED_TEXT_CHARS:
                raise ValueError("Corrected text exceeds the maximum character limit")
            yield TextChunk(text, page.page)
        if not all(matched):
            raise ValueError(
                "A saved correction no longer matches the extracted source text"
            )

    return split_chunks(corrected_pages(), settings.chunk_size, settings.chunk_overlap)
