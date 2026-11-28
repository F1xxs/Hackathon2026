"""Runs ONLY inside the isolated conversion process; never receives AI credentials."""

import json
import sys
from io import BytesIO
from pathlib import Path

import pymupdf
from PIL import Image, ImageOps
from pptx import Presentation

from backend.services.office import convert_to_pdf


def save_image(image: Image.Image, path: Path, config: dict) -> None:
    if (
        image.width * image.height > config["max_image_pixels"]
        or max(image.size) > config["max_image_dimension"]
    ):
        raise ValueError("Image dimensions exceed the configured limit")
    image = ImageOps.exif_transpose(image).convert("RGB")
    image.thumbnail((config["preview_dimension"], config["preview_dimension"]))
    image.save(path, "JPEG", quality=88)


def pdf_units(path: Path, output: Path, config: dict) -> list[dict]:
    units = []
    with pymupdf.open(path) as document:
        if document.needs_pass or len(document) > config["max_document_pages"]:
            raise ValueError("Encrypted PDF or configured page limit exceeded")
        for index, page in enumerate(document, 1):
            text = page.get_text(sort=True).replace("\x00", "").strip()
            needs_vision = len(text) < 40 or bool(
                page.get_images() or page.get_drawings()
            )
            dimension = config["preview_dimension"]
            scale = min(dimension / max(page.rect.width, page.rect.height), 2.0)
            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(scale, scale), alpha=False, annots=False
            )
            name = f"page-{index}.jpg"
            pixmap.save(output / name, jpg_quality=88)
            units.append(
                {
                    "kind": "page",
                    "position": index,
                    "source_text": text,
                    "teacher_notes": "",
                    "needs_vision": needs_vision,
                    "image_name": name,
                    "embedded_images": [],
                }
            )
    return units


def shapes_content(
    shapes, output: Path, config: dict, prefix: str
) -> tuple[list[str], list[str], bool]:
    texts, images = [], []
    visual = False
    for index, shape in enumerate(shapes, 1):
        name = f"{prefix}-{index}"
        if shape.has_text_frame:
            texts.append(shape.text_frame.text)
        if shape.has_table:
            texts.extend(
                " | ".join(cell.text for cell in row.cells) for row in shape.table.rows
            )
            visual = True
        if hasattr(shape, "image"):
            extension = shape.image.ext.lower()
            if not extension.isalnum() or len(extension) > 8:
                extension = "bin"
            image_name = name + "." + extension
            blob = shape.image.blob
            (output / image_name).write_bytes(blob)
            if extension in ("png", "jpg", "jpeg", "webp"):
                with Image.open(BytesIO(blob)) as image:
                    if (
                        image.width * image.height > config["max_image_pixels"]
                        or max(image.size) > config["max_image_dimension"]
                    ):
                        raise ValueError(
                            "Embedded image dimensions exceed the configured limit"
                        )
            images.append(image_name)
            visual = True
        if hasattr(shape, "shapes"):
            nested_text, nested_images, _ = shapes_content(
                shape.shapes, output, config, name
            )
            texts.extend(nested_text)
            images.extend(nested_images)
            visual = True
        if getattr(shape, "has_chart", False) or not shape.has_text_frame:
            visual = True
    return texts, images, visual


def presentation_units(path: Path, output: Path, config: dict) -> list[dict]:
    presentation = Presentation(path)
    if len(presentation.slides) > config["max_presentation_slides"]:
        raise ValueError("Presentation exceeds the configured slide limit")
    profile = output / "profile"
    profile.mkdir()
    (profile / "user").mkdir()
    (profile / "user/registrymodifications.xcu").write_text(
        """<?xml version="1.0"?><oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>"""
    )
    convert_to_pdf(path, output / (path.stem + ".pdf"), profile)
    rendered = pdf_units(
        output / (path.stem + ".pdf"),
        output,
        {**config, "max_document_pages": config["max_presentation_slides"]},
    )
    if len(rendered) != len(presentation.slides):
        raise ValueError(
            "Rendered slide count does not match presentation; refusing incorrect slide references"
        )
    for index, slide in enumerate(presentation.slides):
        texts, images, _visual = shapes_content(
            slide.shapes, output, config, f"slide-{index + 1}-image"
        )
        notes = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
        rendered[index].update(
            kind="slide",
            source_text="\n".join(texts),
            teacher_notes=notes.text if notes else "",
            needs_vision=True,
            embedded_images=images,
        )
    return rendered


def run(path: Path, output: Path, config: dict) -> list[dict]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        units = pdf_units(path, output, config)
    elif suffix == ".pptx":
        units = presentation_units(path, output, config)
    else:
        with Image.open(path) as image:
            save_image(image, output / "image-1.jpg", config)
        units = [
            {
                "kind": "image",
                "position": 1,
                "source_text": "",
                "teacher_notes": "",
                "needs_vision": True,
                "image_name": "image-1.jpg",
                "embedded_images": [],
            }
        ]
    if (
        sum(len(unit["source_text"]) + len(unit["teacher_notes"]) for unit in units)
        > config["max_text_chars"]
    ):
        raise ValueError("Extracted text exceeds the configured limit")
    if (
        sum(
            (output / name).stat().st_size
            for name in {
                name
                for unit in units
                for name in [unit["image_name"], *unit["embedded_images"]]
            }
        )
        > config["max_derived_bytes"]
    ):
        raise ValueError("Derived images exceed the configured storage limit")
    (output / "result.json").write_text(json.dumps(units))
    return units


if __name__ == "__main__":
    work = Path(sys.argv[1])
    config = json.loads((work / "config.json").read_text())
    try:
        run(work / config["input_name"], work, config)
    except Exception as exc:  # noqa: BLE001 - serialize bounded converter failures across the process boundary
        (work / "error.txt").write_text(type(exc).__name__ + ": " + str(exc)[:500])
        raise SystemExit(1) from None
