from zipfile import ZipFile

import pytest

from pypdf import PdfWriter
from pypdf.generic import (
    DictionaryObject,
    NameObject,
    NumberObject,
    DecodedStreamObject,
)

from backend.services.material_images import material_images


@pytest.mark.parametrize("transparent", [False, True])
def test_pdf_illustrations_are_extracted_only_from_requested_pages(
    tmp_path, transparent
):
    path = tmp_path / "lesson.pdf"
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    image = DecodedStreamObject()
    image.set_data(b"\xff\x00\x00" * 80 * 80)
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(80),
            NameObject("/Height"): NumberObject(80),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
        }
    )
    if transparent:
        mask = DecodedStreamObject()
        mask.set_data(b"\x80" * 80 * 80)
        mask.update(
            {
                NameObject("/Width"): NumberObject(80),
                NameObject("/Height"): NumberObject(80),
                NameObject("/BitsPerComponent"): NumberObject(8),
            }
        )
        image[NameObject("/SMask")] = mask
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/XObject"): DictionaryObject({NameObject("/Picture"): image})}
    )
    writer.add_blank_page(width=200, height=200)
    with path.open("wb") as output:
        writer.write(output)

    images = material_images(path, path.name, {1})

    assert len(images) == 1
    assert images[0].data[25] == (6 if transparent else 2)
    assert images[0].page == 1
    assert images[0].media_type == "image/png"
    assert images[0].data.startswith(b"\x89PNG\r\n\x1a\n")
    assert material_images(path, path.name, {2}) == []
    assert material_images(path, path.name, {0, 100}) == []


def test_docx_exposes_only_supported_embedded_rasters_and_caps_count(tmp_path):
    path = tmp_path / "lesson.docx"
    with ZipFile(path, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
        archive.writestr("word/media/unsafe.svg", "<svg/>")
        for index in range(9):
            archive.writestr(f"word/media/image{index}.png", b"\x89PNG\r\n\x1a\n")

    images = material_images(path, path.name)

    assert len(images) == 6
    assert len({image.id for image in images}) == 6
    assert all(image.media_type == "image/png" for image in images)
