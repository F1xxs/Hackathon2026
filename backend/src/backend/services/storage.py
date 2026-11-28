"""Content validation and deterministic, private original/derived file storage."""

import shutil
import time
import warnings
from itertools import batched
from pathlib import Path, PurePosixPath
from uuid import UUID
from zipfile import ZipFile

from defusedxml.ElementTree import iterparse
from PIL import Image
from pypdf import PdfReader

from backend.core.config import Settings

IMAGE_TYPES = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}


def validate_image(path: Path, settings: Settings, expected: str | None = None) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(path) as image:
                width, height = image.size
                if expected and image.format != expected:
                    raise ValueError("Image contents do not match the file extension")
                if (
                    max(width, height) > settings.max_image_dimension
                    or width * height > settings.max_image_pixels
                ):
                    raise ValueError("Image dimensions exceed the configured limit")
                if getattr(image, "n_frames", 1) != 1:
                    raise ValueError("Animated images are not supported")
                image.verify()
        except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
            raise ValueError("Image decompression limit exceeded") from exc


def validate_archive(path: Path, suffix: str, settings: Settings) -> None:
    with ZipFile(path) as archive:
        entries = archive.infolist()
        if (
            len(entries) > 10000
            or sum(item.file_size for item in entries) > settings.max_expanded_bytes
        ):
            raise ValueError("Expanded document exceeds the configured limit")
        names = {item.filename for item in entries}
        required = "ppt/presentation.xml" if suffix == ".pptx" else "word/document.xml"
        if required not in names or "[Content_Types].xml" not in names:
            raise ValueError("Document contents do not match the extension")
        for item in entries:
            name = item.filename
            if (
                PurePosixPath(name).is_absolute()
                or ".." in PurePosixPath(name).parts
                or "\\" in name
                or item.flag_bits & 1
            ):
                raise ValueError("Unsafe or encrypted document archive")
            if "vbaproject" in name.lower() or "/embeddings/" in name.lower():
                raise ValueError(
                    "Macros and embedded executable documents are not supported"
                )
            if name.endswith((".xml", ".rels", ".svg")):
                with archive.open(name) as xml:
                    count = 0
                    for event, node in iterparse(xml, events=("start", "end")):
                        if event == "end":
                            node.clear()
                            continue
                        count += 1
                        if count > 200000:
                            raise ValueError("Document XML complexity limit exceeded")
                        if node.attrib.get("TargetMode") == "External":
                            raise ValueError(
                                "External document resources are not allowed"
                            )
                        if any(
                            any(
                                marker in value.lower()
                                for marker in (
                                    "vbaproject",
                                    "macroenabled",
                                    "/activex",
                                    "/oleobject",
                                )
                            )
                            for value in node.attrib.values()
                        ):
                            raise ValueError("Active document content is not supported")
                        if name.endswith(".svg") and any(
                            key.endswith("href")
                            and not value.startswith(("#", "data:"))
                            for key, value in node.attrib.items()
                        ):
                            raise ValueError("External SVG resources are not allowed")


def validate_content(path: Path, filename: str, settings: Settings) -> None:
    suffix = Path(filename).suffix.lower()
    try:
        if suffix in IMAGE_TYPES:
            validate_image(path, settings, IMAGE_TYPES[suffix])
        elif suffix in {".pptx", ".docx"}:
            validate_archive(path, suffix, settings)
        elif suffix == ".pdf":
            with path.open("rb") as stream:
                if stream.read(5) != b"%PDF-":
                    raise ValueError("File is not a PDF")
                reader = PdfReader(stream)
                if reader.is_encrypted:
                    raise ValueError("Encrypted PDFs are not supported")
                if len(reader.pages) > settings.max_document_pages:
                    raise ValueError("PDF exceeds the configured page limit")
        else:
            with path.open("rb") as stream:
                sample = stream.read(8192)
            if b"\x00" in sample or sample.startswith(
                (b"%PDF-", b"PK\x03\x04", b"\x89PNG", b"\xff\xd8")
            ):
                raise ValueError("Binary content does not match the text extension")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("Invalid or unsafe document content") from exc


def image_path(settings: Settings, material_id: UUID | str, name: str) -> Path:
    material_id = UUID(str(material_id))
    if Path(name).name != name or name in {".", ".."}:
        raise ValueError("Invalid derived image name")
    return settings.derived_dir / str(material_id) / name


def remove_material_files(settings: Settings, material_id: UUID | str) -> None:
    material_id = UUID(str(material_id))
    (settings.storage_dir / str(material_id)).unlink(missing_ok=True)
    derived = settings.derived_dir / str(material_id)
    if derived.exists():
        shutil.rmtree(derived)


def cleanup_orphans(database, settings: Settings) -> None:
    """Reconcile crash-interrupted saves; never touch recent or recorded originals."""
    cutoff = time.time() - 3600
    for base in (settings.storage_dir, settings.derived_dir):
        if not base.exists():
            continue

        def candidates(directory: Path):
            for entry in directory.iterdir():
                try:
                    identifier = UUID(entry.name)
                    if entry.stat().st_mtime < cutoff:
                        yield identifier
                except (ValueError, FileNotFoundError):
                    continue

        for identifiers in batched(candidates(base), 100):
            with database.connection() as conn:
                recorded = {
                    row["id"]
                    for row in conn.execute(
                        "SELECT id FROM documents WHERE id=ANY(%s::uuid[])",
                        (list(identifiers),),
                    ).fetchall()
                }
            for identifier in identifiers:
                if identifier not in recorded:
                    remove_material_files(settings, identifier)
