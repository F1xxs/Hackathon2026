"""Bounded raster illustrations from saved course materials, without public files."""

import struct
import zlib
import logging
import base64
import re
from html.parser import HTMLParser
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from pypdf.generic import StreamObject
from psycopg import Connection
from psycopg.rows import DictRow

IMAGE_ERRORS = (OSError, ValueError, KeyError, zlib.error, BadZipFile, PdfReadError)
logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 8_000_000
IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@dataclass
class MaterialImage:
    id: str
    data: bytes
    media_type: str
    page: int | None = None
    context: str = ""


class EmbeddedImageParser(HTMLParser):
    """Read only locally embedded raster snapshots; never fetch image URLs."""

    def __init__(self) -> None:
        super().__init__()
        self.images: list[MaterialImage] = []
        self.current: MaterialImage | None = None
        self.in_figure = False
        self.in_caption = False
        self.caption: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "figure":
            self.in_figure = True
            self.current = None
            self.caption = []
        if tag == "figcaption":
            self.in_caption = True
        if tag != "img" or len(self.images) >= 6:
            return
        values = dict(attrs)
        header, separator, encoded = (values.get("src") or "").partition(",")
        media_type = header.removeprefix("data:").removesuffix(";base64")
        if (
            not separator
            or header != f"data:{media_type};base64"
            or media_type not in IMAGE_TYPES.values()
            or len(encoded) > MAX_IMAGE_BYTES * 4 // 3 + 4
        ):
            return
        try:
            data = base64.b64decode(encoded, validate=True)
        except ValueError:
            return
        signatures = {
            "image/png": data.startswith(b"\x89PNG\r\n\x1a\n"),
            "image/jpeg": data.startswith(b"\xff\xd8\xff"),
            "image/webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
        }
        if len(data) > MAX_IMAGE_BYTES or not signatures[media_type]:
            return
        image = MaterialImage(
            f"image-{len(self.images)}",
            data,
            media_type,
            context=values.get("alt") or "",
        )
        self.images.append(image)
        if self.in_figure:
            self.current = image

    def handle_data(self, data: str) -> None:
        if self.in_caption:
            self.caption.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "figcaption":
            self.in_caption = False
        if tag == "figure":
            if self.current:
                self.current.context = "\n".join(
                    filter(None, [self.current.context, "".join(self.caption)])
                )
            self.in_figure = False
            self.current = None


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def pdf_raster(image: StreamObject) -> tuple[bytes, str] | None:
    width, height = int(image.get("/Width", 0)), int(image.get("/Height", 0))
    if width < 64 or height < 64 or width * height > MAX_PIXELS:
        return None
    filters = image.get("/Filter", [])
    if isinstance(filters, str):
        filters = [filters]
    if filters == ["/DCTDecode"]:
        data = image.get_data()
        return (data, "image/jpeg") if len(data) <= MAX_IMAGE_BYTES else None
    if image.get("/BitsPerComponent") != 8 or image.get("/ColorSpace") not in (
        "/DeviceRGB",
        "/DeviceGray",
    ):
        return None
    channels = 3 if image["/ColorSpace"] == "/DeviceRGB" else 1
    data = image.get_data()
    if len(data) != width * height * channels:
        return None
    color_type = 2 if channels == 3 else 0
    mask_reference = image.get("/SMask")
    if mask_reference:
        mask = mask_reference.get_object()
        if (
            mask.get("/Width") != width
            or mask.get("/Height") != height
            or mask.get("/BitsPerComponent") != 8
        ):
            return None
        alpha = mask.get_data()
        if len(alpha) != width * height:
            return None
        combined = bytearray(width * height * (channels + 1))
        for channel in range(channels):
            combined[channel :: channels + 1] = data[channel::channels]
        combined[channels :: channels + 1] = alpha
        data = bytes(combined)
        channels += 1
        color_type = 6 if channels == 4 else 4
    stride = width * channels
    pixels = b"".join(
        b"\x00" + data[offset : offset + stride]
        for offset in range(0, len(data), stride)
    )
    png = b"\x89PNG\r\n\x1a\n" + png_chunk(
        b"IHDR",
        struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0),
    )
    png += png_chunk(b"IDAT", zlib.compress(pixels)) + png_chunk(b"IEND", b"")
    return (png, "image/png") if len(png) <= MAX_IMAGE_BYTES else None


def material_images(
    path: Path, filename: str, pages: set[int] | None = None
) -> list[MaterialImage]:
    """Read at most six supported illustrations; PDF work is limited to four pages."""
    suffix = Path(filename).suffix.lower()
    if suffix in {".html", ".htm"}:
        with path.open(encoding="utf-8") as source:
            markup = source.read(25 * 1024 * 1024 + 1)
        if len(markup) > 25 * 1024 * 1024:
            return []
        parser = EmbeddedImageParser()
        parser.feed(markup)
        return parser.images
    if suffix in IMAGE_TYPES:
        if path.stat().st_size > MAX_IMAGE_BYTES:
            return []
        return [MaterialImage("original", path.read_bytes(), IMAGE_TYPES[suffix])]
    if suffix == ".docx":
        result = []
        with ZipFile(path) as archive:
            for item in archive.infolist():
                image_type = IMAGE_TYPES.get(Path(item.filename).suffix.lower())
                if (
                    not item.filename.startswith("word/media/")
                    or not image_type
                    or item.file_size > MAX_IMAGE_BYTES
                ):
                    continue
                result.append(
                    MaterialImage(
                        f"image-{len(result)}", archive.read(item), image_type
                    )
                )
                if len(result) == 6:
                    break
        return result
    if suffix != ".pdf" or not pages:
        return []
    reader = PdfReader(path)
    if reader.is_encrypted:
        return []
    result = []
    for page_number in sorted(pages)[:4]:
        if not 1 <= page_number <= min(len(reader.pages), 2000):
            continue
        page = reader.pages[page_number - 1]
        resources = page.get("/Resources", {})
        resources = (
            resources.get_object() if hasattr(resources, "get_object") else resources
        )
        objects = resources.get("/XObject", {})
        objects = objects.get_object() if hasattr(objects, "get_object") else objects
        for index, reference in enumerate(list(objects.values())[:32]):
            image = reference.get_object()
            if image.get("/Subtype") != "/Image":
                continue
            raster = pdf_raster(image)
            if raster:
                result.append(
                    MaterialImage(f"page-{page_number}-{index}", *raster, page_number)
                )
                if len(result) == 6:
                    return result
    return result


def source_image_context(
    conn: Connection[DictRow], chat: dict, passages: list[dict], storage_dir: Path
) -> list[dict]:
    """Offer only images from the same documents/pages as the retrieved evidence."""
    result = []
    document_ids = list(dict.fromkeys(p["document_id"] for p in passages))[:4]
    for document_id in document_ids:
        row = conn.execute(
            """SELECT d.filename FROM documents d JOIN subjects s ON s.collection=d.collection
            WHERE d.id=%s AND s.id=%s AND d.status='ready' AND d.kind='file'""",
            (document_id, chat["subject_id"]),
        ).fetchone()
        if not row or not row["filename"]:
            continue
        relevant = [p for p in passages if p["document_id"] == document_id]
        pages = {p["page"] for p in relevant if p.get("page") is not None}
        try:
            images = material_images(storage_dir / document_id, row["filename"], pages)
        except IMAGE_ERRORS:
            logger.warning(
                "Could not read course illustrations document_id=%s", document_id
            )
            continue
        # Website snapshots keep local image context. Prefer illustrations whose
        # context overlaps the passages retrieved for this particular question.
        terms = set(
            re.findall(r"\w{4,}", " ".join(p["text"] for p in relevant).casefold())
        )
        images.sort(
            key=lambda image: len(
                terms.intersection(re.findall(r"\w{4,}", image.context.casefold()))
            ),
            reverse=True,
        )
        for image in images:
            nearby = image.context or next(
                (
                    p["text"]
                    for p in relevant
                    if image.page is None or p.get("page") == image.page
                ),
                "",
            )
            result.append(
                {
                    "url": f"/api/subjects/{chat['subject_id']}/materials/{document_id}/images/{image.id}",
                    "page": image.page,
                    "nearby_text": nearby[:1800],
                    "origin": "source illustration; nearby_text is context, not a visual description",
                }
            )
            if len(result) == 4:
                return result
    return result
